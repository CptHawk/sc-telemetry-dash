"""Trade suggestions for where the player is, from UEX's public price data (https://uexcorp.space).

Three bulk lists are downloaded (terminals, commodities, all commodity prices) and kept in .cache; nothing
about the player or the game is sent. Prices are refreshed every 30 minutes while the dashboard is in use.
The prices are reported by players, so a route is a suggestion to check, not a promise.
"""
import json
import re
import threading
import time
import urllib.request
from pathlib import Path

API = "https://api.uexcorp.space/2.0/"
LISTS = {"terminals": 24 * 3600, "commodities": 24 * 3600, "commodities_prices_all": 30 * 60}  # name: seconds kept
PLACE_KEYS = ("city_name", "space_station_name", "outpost_name", "displayname", "nickname")
WIDER = (("moon_name", "moon"), ("planet_name", "planet"), ("star_system_name", "system"))


def key(text):
    """'Nyx System' -> 'nyx', "Rod's Fuel 'N Supplies" -> 'rodsfuelnsupplies'."""
    k = re.sub(r"[^a-z0-9]", "", str(text or "").lower())
    return k[:-6] if k.endswith("system") and len(k) > 6 else k


class Trade:
    def __init__(self, folder, fetch=None):
        self.folder = Path(folder)
        self.fetch = fetch or self._download
        self.data, self.loaded, self.tried = {}, {}, 0.0
        self.lock, self.busy = threading.Lock(), False

    def _download(self, name):
        req = urllib.request.Request(API + name, headers={"User-Agent": "sc-telemetry-dash"})
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.loads(r.read().decode("utf-8"))["data"]

    def _refresh(self):
        try:
            self.folder.mkdir(exist_ok=True)
            for name, keep in LISTS.items():
                f = self.folder / f"uex_{name}.json"
                age = time.time() - f.stat().st_mtime if f.exists() else 1e9
                if age > keep:
                    try:
                        rows = self.fetch(name)
                        f.write_text(json.dumps(rows), encoding="utf-8")
                        age = 0
                    except Exception:
                        if not f.exists():
                            continue   # nothing to fall back on; an old copy is still better than none
                if name not in self.data or self.loaded.get(name) != f.stat().st_mtime:
                    self.data[name] = json.loads(f.read_text(encoding="utf-8"))
                    self.loaded[name] = f.stat().st_mtime
        finally:
            self.busy = False

    def ensure(self):
        """Start a refresh in the background when the lists are missing or due; never waits for it."""
        with self.lock:
            if self.busy or time.time() - self.tried < 60:
                return
            self.busy, self.tried = True, time.time()
        threading.Thread(target=self._refresh, daemon=True).start()

    def suggest(self, names, limit=6):
        """names: the player's location from widest to narrowest, e.g. ['Nyx System', 'Delamar', 'Levski']."""
        self.ensure()
        if not all(n in self.data for n in LISTS):
            return {"status": "loading" if self.busy else "unavailable", "routes": []}
        terms = {t["id"]: t for t in self.data["terminals"]
                 if t.get("type") == "commodity" and t.get("is_available_live") and not t.get("is_player_owned")}
        illegal = {c["id"] for c in self.data["commodities"] if c.get("is_illegal")}
        want = [key(n) for n in names if key(n)]
        systems = {key(t.get("star_system_name")) for t in terms.values()}
        system = next((w for w in want if w in systems), None)
        in_system = [t for t in terms.values() if not system or key(t.get("star_system_name")) == system]

        def at(fields, name):
            return [t for t in in_system if any(len(k) >= 3 and (k == name or k.startswith(name) or name.startswith(k))
                                                 for k in (key(t.get(f)) for f in fields))]

        shown = [n for n in names if key(n)]
        tries = [(PLACE_KEYS, "here", sh, nm) for sh, nm in reversed(list(zip(shown, want))) if nm != system]  # narrowest first;
        for field, lvl in WIDER:                                           # 'Stanton' must not match 'Stanton Gateway'
            tries += [((field,), lvl, sh, nm) for sh, nm in reversed(list(zip(shown, want)))]
        updated = self.loaded.get("commodities_prices_all")
        for fields, level, scope, name in tries:
            local = at(fields, name)
            routes = self._routes(local, terms, system, illegal) if local else []
            if routes:   # a place with nothing worth buying (a gateway, say) falls through to the wider area
                return {"status": "ok", "scope": scope, "level": level, "terminals": len(local),
                        "routes": routes[:limit], "updated": updated}
        return {"status": "ok", "scope": None, "routes": [], "updated": updated}

    def _routes(self, local, terms, system, illegal):
        local_ids = {t["id"] for t in local}
        buys, sells = {}, {}   # commodity id -> cheapest local offer / every buyer elsewhere
        for p in self.data["commodities_prices_all"]:
            t = terms.get(p["id_terminal"])
            if not t:
                continue
            c = p["id_commodity"]
            if p["id_terminal"] in local_ids and p.get("price_buy", 0) > 0 and (c not in buys or p["price_buy"] < buys[c]["price_buy"]):
                buys[c] = p
            if p.get("price_sell", 0) > 0:
                same = not system or key(t.get("star_system_name")) == system
                sells.setdefault(c, []).append(((same, p["price_sell"]), p))   # a buyer in this system beats a better price a jump away
        routes = []
        for c, b in buys.items():
            there = [x for x in sells.get(c, []) if x[1]["id_terminal"] != b["id_terminal"]]
            if not there:
                continue
            (same, _), s = max(there, key=lambda x: x[0])
            profit = s["price_sell"] - b["price_buy"]
            if profit <= 0:
                continue
            to = terms[s["id_terminal"]]
            routes.append({
                "commodity": b.get("commodity_name"), "illegal": c in illegal,
                "from": terms[b["id_terminal"]].get("nickname") or b.get("terminal_name"),
                "buy": b["price_buy"], "stock": b.get("scu_buy") or 0,
                "to": to.get("nickname") or s.get("terminal_name"),
                # where the buyer is, nearest body first: "Yela · Crusader", plus the system when it is another one
                "to_where": " · ".join(dict.fromkeys(x for x in [to.get("moon_name"), to.get("planet_name") or to.get("orbit_name")]
                                                     + ([] if same else [to.get("star_system_name")]) if x)),
                "other_system": not same, "demand": s.get("scu_sell") or 0,
                "sell": s["price_sell"], "profit": profit, "margin": round(profit / b["price_buy"] * 100),
                "age_h": round((time.time() - min(b.get("date_modified") or 0, s.get("date_modified") or 0)) / 3600),
            })
        routes.sort(key=lambda r: r["profit"], reverse=True)
        return routes
