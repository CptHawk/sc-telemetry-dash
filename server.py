"""Star Citizen ship dashboard: reads the game's local telemetry stream and serves a web page.

    python server.py                 -> http://127.0.0.1:8750/
    python server.py --host 0.0.0.0  -> also reachable from other devices on the LAN

Read-only: it only listens to the stream the game itself opens on 127.0.0.1:2942.
"""
import argparse
import importlib
import json
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import grpc
from google.protobuf import descriptor_pb2, descriptor_pool, json_format, message_factory

import passphrase
import starmap
import trade
import re
import secrets
import socket

HERE = Path(__file__).parent
REFUSED = (grpc.StatusCode.UNAUTHENTICATED, grpc.StatusCode.PERMISSION_DENIED)
TURNED_AWAY = ("passphrase", "lockout", "nopassphrase")  # statuses where the game answered but said no
RETRY_MIN, RETRY_MAX = 2, 30  # seconds between tries
# /wide (or /?layout=wide) is the layout for an ultrawide second display
FONTS = ("/fonts/terminess.ttf", "/fonts/departure-mono.otf", "/fonts/3270.ttf")
PAGES = {"/": "index.html", "/index.html": "index.html", "/wide": "wide.html", "/wide.html": "wide.html",
         "/panel": "panel.html", "/panel.html": "panel.html"}
SERVICE = "/sc.game.telemetry.v1.GameTelemetryService/"
# Actions the button panel may never send, whatever the page asks for.
BLOCKED = {"v_self_destruct", "v_eject", "v_emergency_exit", "v_jettison_volatile_cargo"}
METHOD = "/sc.game.telemetry.v1.GameTelemetryService/TelemetryStream"


def load_messages():
    # Newer builds only add fields, so the biggest schema (LIVE vs PTU) decodes both.
    path = max(HERE.glob("schema*.desc"), key=lambda p: p.stat().st_size)
    fds = descriptor_pb2.FileDescriptorSet.FromString(path.read_bytes())
    pool = descriptor_pool.DescriptorPool()
    pending = list(fds.file)
    while pending:  # add in dependency order
        for fd in pending:
            try:
                pool.Add(fd)
                pending.remove(fd)
                break
            except TypeError:
                continue
        else:
            raise RuntimeError("could not resolve schema imports")
    global _POOL
    _POOL = pool
    return message("TelemetryStreamRequest"), message("TelemetryStreamResponse")


_POOL = None


def message(name):
    """A message class of the game's telemetry protocol, by name."""
    if _POOL is None:
        load_messages()
    return message_factory.GetMessageClass(_POOL.FindMessageTypeByName("sc.game.telemetry.v1." + name))


def panel_key():
    """The key the button panel must send with every action. Made once and kept in panel.key."""
    f = HERE / "panel.key"
    if not f.exists():
        f.write_text(secrets.token_urlsafe(9), encoding="ascii")
    return f.read_text(encoding="ascii").strip()


class Wallet:
    """Changes in the player's aUEC balance: the game sends the balance, so each change is one entry.

    Kept for the play session (and across a restart of this program within two hours, in .cache).
    """
    def __init__(self, path):
        self.path = path
        self.player = self.start = self.balance = self.since = None
        self.entries = []
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
            if time.time() - old["seen"] < 2 * 3600:
                self.player, self.start, self.balance, self.since, self.entries = (
                    old["player"], old["start"], old["balance"], old["since"], old["entries"])
        except (OSError, ValueError, KeyError):
            pass

    def see(self, state, now):
        try:
            bal = int(state.get("uec_balance"))
        except (TypeError, ValueError):
            return
        player = state.get("player_name") or ""
        if self.balance is None or player != self.player or (self.balance == 0 and not self.entries):
            # first reading, another character, or the 0 sent before the real figure arrives
            if player != self.player or self.balance is None:
                self.entries, self.since = [], now
            self.player, self.start, self.balance = player, bal, bal
            return
        if bal == self.balance:
            return
        loc = (state.get("location") or {}).get("hierarchy") or []
        where = (loc[-1].get("display_name") or loc[-1].get("id") or "") if loc else ""
        self.entries.append({"t": now, "delta": bal - self.balance, "balance": bal, "where": where})
        del self.entries[:-40]
        self.balance = bal
        try:
            self.path.parent.mkdir(exist_ok=True)
            self.path.write_text(json.dumps({"seen": now, "player": self.player, "start": self.start, "balance": bal,
                                             "since": self.since, "entries": self.entries}), encoding="utf-8")
        except OSError:
            pass

    def view(self):
        if self.balance is None:
            return None
        return {"balance": self.balance, "start": self.start, "since": self.since, "entries": self.entries[-12:]}


class Telemetry:
    def __init__(self, address, sc_root=passphrase.DEFAULT_ROOT):
        self.address = address
        self.sc_root = sc_root
        self.accepted = None   # the passphrase that last worked (5.0); None on 4.x
        self.contract = None   # (revision, details) of the tracked contract, see keep_contract
        self.wallet = Wallet(HERE / ".cache" / "wallet.json")
        self.trade = trade.Trade(HERE / ".cache")
        self.starmap = starmap.StarMap(HERE / ".cache")
        self.ship_file = HERE / ".cache" / "ship.json"   # the ship last flown, so trade still knows the hold on foot
        self.last_ship = None
        self.channel = None    # kept open for button presses, see rpc
        self.lock = threading.Lock()
        self.state = {}        # latest sub-frame per kind (vehicle, weapons, actor, ...)
        self.stamp = {}        # when each kind last arrived
        self.events = []       # recent game events
        self.status = "waiting"
        self.last_frame = 0.0
        self.frames = 0

    def saved(self):
        """The passphrases saved by the game; never sent to another computer."""
        if self.address.startswith(("127.0.0.1:", "localhost:")):
            return passphrase.find(self.sc_root)
        return []

    def run(self):
        Req, Resp = load_messages()
        wait = RETRY_MIN
        while True:
            status, saved = "waiting", self.saved()
            try:
                with grpc.insecure_channel(self.address) as ch:
                    grpc.channel_ready_future(ch).result(timeout=3)
                    call = ch.unary_stream(METHOD, request_serializer=Req.SerializeToString,
                                           response_deserializer=Resp.FromString)
                    status = self.stream(call, Req, saved)
            except (grpc.RpcError, grpc.FutureTimeoutError):
                pass
            self.status = status
            # The game locks every client out for a second after a burst of wrong passphrases,
            # so a refused client asks again less and less often (as CIG's own client does).
            wait = min(wait * 2, RETRY_MAX) if status in TURNED_AWAY else RETRY_MIN
            until = time.time() + wait
            while time.time() < until:
                time.sleep(1 if status in TURNED_AWAY else wait)
                if self.saved() != saved:  # a new passphrase was saved: try it now
                    wait = RETRY_MIN
                    break

    def stream(self, call, Req, saved):
        """Read frames until the stream ends, trying each saved passphrase until one is accepted.

        Returns "waiting" when the stream ended, or why the game turned us away:
        "passphrase" (wrong), "lockout" (too many wrong tries), "nopassphrase" (the game has none yet).
        """
        tries = sorted(saved, key=lambda p: p != self.accepted)  # the last one that worked goes first
        for phrase in tries or [None]:  # 4.x needs none; it ignores one that is sent
            started = False
            try:
                meta = (("authorization", "Bearer " + phrase),) if phrase else None
                frames = call(Req(), metadata=meta)
                if self.status == "waiting":
                    self.status = "connected"
                for msg in frames:
                    started = True
                    self.accepted = phrase
                    self.ingest(msg)
                return "waiting"
            except grpc.RpcError as e:
                code = e.code()
                if started:
                    raise  # the game closed, or the player made a new passphrase: start again
                if code == grpc.StatusCode.RESOURCE_EXHAUSTED:
                    return "lockout"
                if code == grpc.StatusCode.UNAVAILABLE:
                    return "nopassphrase"
                if code not in REFUSED:
                    raise
        return "passphrase"

    def ingest(self, msg):
        now = time.time()
        d = json_format.MessageToDict(msg, preserving_proto_field_name=True,
                                      always_print_fields_with_no_presence=True)
        with self.lock:
            self.last_frame = now
            self.frames += 1
            for kind, _ in msg.ListFields():
                name = kind.name
                if name == "events":
                    for ev in d["events"].get("events", []):
                        self.events.append({"t": now, "type": ev.get("type", "")})
                    del self.events[:-12]
                else:
                    if name == "actor":
                        self.keep_contract(d[name])
                        self.wallet.see(d[name].get("state", {}), now)
                    self.state[name] = d[name]
                    self.stamp[name] = now

    def rpc(self, method, request, reply):
        """One call to the game outside the stream (5.0), with the passphrase the stream is using."""
        if self.channel is None:
            self.channel = grpc.insecure_channel(self.address)
        call = self.channel.unary_unary(SERVICE + method, request_serializer=type(request).SerializeToString,
                                        response_deserializer=message(reply).FromString)
        meta = (("authorization", "Bearer " + self.accepted),) if self.accepted else None
        return call(request, metadata=meta, timeout=3)

    def actions(self):
        """Names of the actions the game accepts right now, or [] when it cannot say."""
        try:
            r = self.rpc("ListTriggerableActions", message("ListTriggerableActionsRequest")(), "ListTriggerableActionsResponse")
            return [{"name": a.action_name, "hold": a.holdable} for a in r.actions]
        except grpc.RpcError:
            return []

    def trigger(self, action, hold_ms=0):
        """Press a game action. Returns the game's answer as a short word: OK, MAP_INACTIVE, RATE_LIMITED..."""
        req = message("TriggerGameActionRequest")(action_name=action)
        if hold_ms:
            req.hold_ms = max(1, min(int(hold_ms), 10000))
        try:
            r = self.rpc("TriggerGameAction", req, "TriggerGameActionResponse")
            return json_format.MessageToDict(r, preserving_proto_field_name=True).get("status", "UNSPECIFIED").replace("TRIGGER_GAME_ACTION_STATUS_", "")
        except grpc.RpcError as e:
            return "NO_GAME" if e.code() == grpc.StatusCode.UNAVAILABLE else e.code().name

    def keep_contract(self, actor):
        """5.0 sends a tracked contract's details once per revision: put the kept copy back in later frames."""
        tc = actor.get("state", {}).get("tracked_contract")
        if tc is None:
            return
        if "details" in tc:
            self.contract = (tc.get("revision"), tc["details"])
        elif self.contract and self.contract[0] == tc.get("revision"):
            tc["details"] = self.contract[1]

    def snapshot(self):
        now = time.time()
        with self.lock:
            live = now - self.last_frame < 2
            status = "live" if live else self.status
            # a sub-frame that stopped arriving (left the seat) is dropped after 2 s
            state = {k: v for k, v in self.state.items() if now - self.stamp[k] < 2}
            # "build" changes when a page file is edited, and open pages then reload themselves
            build = int(max(f.stat().st_mtime for f in HERE.glob("*.html")))
            return {"status": status, "frames": self.frames, "now": now, "build": build,
                    "state": state, "events": list(self.events), "wallet": self.wallet.view()}

    def ship(self):
        """Cargo grid of the ship being flown, or of the one last flown when on foot; None when unknown."""
        with self.lock:
            cls = ((self.state.get("vehicle") or {}).get("state") or {}).get("class_name")
            fresh = cls and time.time() - self.stamp.get("vehicle", 0) < 10
        try:
            if fresh:
                if cls != self.last_ship:
                    self.last_ship = cls
                    self.ship_file.parent.mkdir(exist_ok=True)
                    self.ship_file.write_text(json.dumps(cls), encoding="utf-8")
            elif self.last_ship is None and self.ship_file.exists():
                self.last_ship = json.loads(self.ship_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        cls = self.last_ship
        if not cls:
            return None
        try:
            rec = json.loads((HERE / "ships.json").read_text(encoding="utf-8")).get(str(cls).lower())
        except (OSError, ValueError):
            rec = None
        plain = str(cls).split("_", 1)[-1].replace("_", " ")   # DRAK_Cutter -> Cutter, for ships the table lacks
        found = self.trade.ship([rec[1], rec[2] + " " + rec[1], rec[0]] if rec else [plain])
        if found:
            found.update(shown=rec[0] if rec else found["name"], flying=bool(fresh))
        return found

    def outline(self):
        """A top-down drawing of the ship from the outlines folder, or None: the file named after the ship's class
        (drak_cutter.svg), its model (Cutter.svg) or the start of it (Cutlass.svg for a Cutlass Black). Nose up."""
        folder = HERE / "outlines"
        cls = self.last_ship
        if not cls or not folder.is_dir():
            return None
        try:
            rec = json.loads((HERE / "ships.json").read_text(encoding="utf-8")).get(str(cls).lower())
        except (OSError, ValueError):
            rec = None
        want = [trade.key(n) for n in ([cls] + ([rec[1], rec[0]] if rec else [str(cls).split("_", 1)[-1]]))]
        try:   # an optional table in the folder: {"ships": [{"variant": "Cutlass Black", "outline": "Cutlass"}, ...]}
            table = json.loads((folder / "outlines.json").read_text(encoding="utf-8")).get("ships", [])
        except (OSError, ValueError):
            table = []
        named = {trade.key(r.get("variant")): r.get("outline") for r in table if r.get("variant") and r.get("outline")}
        hit = next((named[w] for w in want if w in named), None) or \
            next((named[v] for w in want[1:] for v in sorted(named, key=len, reverse=True) if len(v) >= 4 and (v in w or w in v)), None)
        for ext in (".svg", ".png"):
            if hit and (folder / (hit + ext)).is_file():
                return folder / (hit + ext)
        best = None
        for f in folder.iterdir():
            if f.suffix.lower() not in (".svg", ".png") or not f.is_file():
                continue
            stem = trade.key(f.stem)
            if stem in want:
                return f
            if len(stem) >= 3 and any(w.startswith(stem) for w in want[1:]) and (best is None or len(stem) > len(trade.key(best.stem))):
                best = f
        return best

    def place(self):
        """Where the player is, widest first, as the game names it."""
        with self.lock:
            loc = self.state.get("actor", {}).get("state", {}).get("location") or {}
            return [h.get("display_name") or h.get("id") for h in loc.get("hierarchy", []) if h.get("display_name") or h.get("id")]


def make_handler(tel):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            path, _, query = self.path.split("#")[0].partition("?")
            if path == "/" and "layout=wide" in query:
                path = "/wide"
            page = PAGES.get(path)
            if path.startswith("/textures/") and (HERE / "textures" / Path(path).name).is_file() and Path(path).suffix in (".jpg", ".png"):
                # artwork for the cockpit panel style: painted metal, nixie tubes, meter bezel, lamps, screws
                body = (HERE / "textures" / Path(path).name).read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/png" if path.endswith(".png") else "image/jpeg")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "max-age=86400")
                self.end_headers()
                self.wfile.write(body)
            elif path in FONTS:  # the CRT styles' terminal fonts
                body = (HERE / "fonts" / path.rsplit("/", 1)[1]).read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "font/otf" if path.endswith(".otf") else "font/ttf")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "max-age=86400")
                self.end_headers()
                self.wfile.write(body)
            elif page:
                body = (HERE / page).read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            elif path == "/ships.json":  # ship display names by class name, from Erkul's catalogue
                body = (HERE / "ships.json").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path == "/ship":  # hold and size of the ship being flown (or last flown), from UEX's ship list
                body = json.dumps(tel.ship()).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path == "/outline":  # your own top-down drawing of the ship, from the outlines folder (see README)
                file = tel.outline()
                if not file:
                    return self.send_error(404)
                body = file.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml" if file.suffix == ".svg" else "image/png")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            elif path == "/daylight.json":  # how each planet and moon turns and where its ground places are, see README credits
                body = (HERE / "daylight.json").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path in ("/brand", "/brand-logo"):  # your own name and badge for the cockpit panel style, from brand.json
                try:
                    brand = json.loads((HERE / "brand.json").read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    brand = {}
                logo = Path(str(brand.get("logo") or "")).name   # a file beside this one, never a path
                kinds = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".svg": "image/svg+xml"}
                kind = kinds.get(Path(logo).suffix.lower())
                has_logo = bool(kind) and (HERE / logo).is_file()
                if path == "/brand":
                    body, kind = json.dumps({"name": str(brand.get("name") or "")[:60], "logo": has_logo}).encode(), "application/json"
                elif has_logo:
                    body = (HERE / logo).read_bytes()
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            elif path == "/map":  # system maps for the NAV page, worked out from UEX's orbit distances
                edited = Path(starmap.__file__).stat().st_mtime
                if edited != getattr(tel.starmap, "edited", edited):   # starmap.py was edited: take it up without a restart
                    importlib.reload(starmap)
                    tel.starmap = starmap.StarMap(HERE / ".cache")
                tel.starmap.edited = edited
                body = json.dumps(tel.starmap.view()).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path == "/trade":  # trade suggestions for where the player is, from UEX's public prices
                body = json.dumps(tel.trade.suggest(tel.place(), ship=tel.ship())).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path == "/actions":
                body = json.dumps(tel.actions()).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path == "/state":
                body = json.dumps(tel.snapshot()).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path == "/events":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    while True:
                        self.wfile.write(b"data: " + json.dumps(tel.snapshot()).encode() + b"\n\n")
                        self.wfile.flush()
                        time.sleep(0.1)
                except (BrokenPipeError, ConnectionError, OSError):
                    pass
            else:
                self.send_error(404)
        def do_POST(self):
            # A button press from the panel page. Every press must carry the panel key, so neither another
            # device on the network nor a web page open in a browser on this PC can press buttons.
            if self.path != "/action":
                return self.send_error(404)
            if not secrets.compare_digest(self.headers.get("X-Panel-Key", ""), KEY):
                return self.send_error(403, "wrong panel key")
            try:
                req = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 1000)))
                action, hold = str(req.get("action", "")), int(req.get("hold_ms") or 0)
            except (ValueError, TypeError, AttributeError):
                return self.send_error(400)
            if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", action) or action in BLOCKED:
                return self.send_error(403, "action not allowed")
            body = json.dumps({"status": tel.trigger(action, hold)}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    KEY = panel_key()
    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", default="127.0.0.1:2942", help="game telemetry address")
    ap.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to allow other devices on your LAN")
    ap.add_argument("--port", type=int, default=8750)
    ap.add_argument("--sc-root", default=str(passphrase.DEFAULT_ROOT),
                    help="folder holding LIVE, PTU...; the 5.0 telemetry passphrase is read from there")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--wide", action="store_true", help="open the wide layout (/wide) instead of the standard page")
    args = ap.parse_args()

    tel = Telemetry(args.game, args.sc_root)
    threading.Thread(target=tel.run, daemon=True).start()
    srv = ThreadingHTTPServer((args.host, args.port), make_handler(tel))
    srv.daemon_threads = True
    url = f"http://127.0.0.1:{args.port}/" + ("wide" if args.wide else "")
    print(f"Dashboard: {url}   (game telemetry: {args.game})   Ctrl+C to stop")
    if args.host != "127.0.0.1":
        try:  # the address other devices on the network reach this PC at
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.connect(("192.0.2.1", 9))
                lan = probe.getsockname()[0]
        except OSError:
            lan = "<this PC's address>"
        print(f"Button panel for a phone or tablet: http://{lan}:{args.port}/panel#{panel_key()}")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
