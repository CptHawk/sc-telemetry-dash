"""System maps for the NAV page, worked out from UEX's public reference lists (https://uexcorp.space).

The game's feed names where the player is but gives no coordinates, and UEX has no coordinates either. It does
have the distance between every pair of orbits in a system (planets, Lagrange points, jump gateways), in
gigametres. A body's distance to the star is its orbit radius; its angle is then found by fitting it against
the distances to the other bodies. The result is a flat map that is right to about half a gigametre.
Distances alone cannot tell a map from its mirror image, so HINTS sets the handedness where it is known.

Moons and stations around a planet have no distances in the lists; the page draws them as an evenly spaced
ring around their planet, which shows what is there but not where.

Nothing about the player or the game is sent: the lists are downloaded whole and kept in .cache for a week.
"""
import hashlib
import json
import math
import re
import threading
import time
import urllib.request
from pathlib import Path

from trade import API, key

KEEP = 7 * 24 * 3600
# A built map is only reused if this file has not changed since: an edit to the tables below must show up.
REV = hashlib.md5(Path(__file__).read_bytes()).hexdigest()[:10]
LISTS = ("star_systems", "orbits", "moons", "space_stations", "cities", "outposts")
STEPS = 720   # angles tried per body: half a degree
# system: (body at 0 degrees, body that lies counter-clockwise of it within half a turn), as in the game
# The layout has no natural "up", so one body per system is pinned to its bearing on the game's own map
# (degrees, counter-clockwise from the right), and a second says which way round the rest go.
HINTS = {"stanton": ("hurston", 0, "microtech"), "nyx": ("pyrogateway", 119, "stantongateway")}
# Read off the game's map for worlds UEX has no distances for: gigametres from the star, bearing in degrees.
KNOWN = {"nyx": {"nyxi": (7.5, -30.39)}}
# Places UEX does not list at all, measured off a screenshot of the game's map (good to a few degrees).
EXTRA = {"nyx": [("QV Breaker Station BRK-127", 48, -10), ("QV Breaker Station BRK-204", 48, 160),
                 ("QV Breaker Station BRK-320", 48, 125), ("QV Breaker Station BRK-425", 48, -55),
                 ("QV Breaker Station BRK-548", 48, 70), ("Transit Point Glaciem Alpha", 15, 155),
                 ("Transit Point Glaciem Bravo", 15, -50), ("Transit Point Glaciem Charlie", 15, 50)]}


def short(o):
    """Label for an orbit: 'HUR-L1' for a Lagrange point, 'Pyro Gateway' for 'Pyro Gateway (Stanton system)'."""
    if o.get("is_lagrange"):
        return re.sub(r"\s+", "-", str(o.get("name_origin") or o["name"]).strip())
    return re.sub(r"\s*\(.*?\)", "", o["name"]).strip()


def kind(o):
    return ("star" if o.get("is_star") else "planet" if o.get("is_planet") else "lagrange" if o.get("is_lagrange")
            else "gateway" if o.get("is_jump_point") else "other")


def layout(ids, star, dist):
    """Angle in radians for each id in ids. dist(a, b) gives gigametres or None."""
    r = {i: dist(star, i) for i in ids}
    order = sorted(ids, key=lambda i: -sum(1 for j in ids if dist(i, j) is not None))   # best-connected first
    angles = [k * 2 * math.pi / STEPS for k in range(STEPS)]
    th = {}

    def miss(i, t, others):
        e = 0.0
        for j in others:
            d = dist(i, j)
            if d is not None:
                e += (math.sqrt(max(0.0, r[i] ** 2 + r[j] ** 2 - 2 * r[i] * r[j] * math.cos(t - th[j]))) - d) ** 2
        return e

    for i in order:
        th[i] = min(angles, key=lambda t: miss(i, t, list(th))) if th else 0.0
    for _ in range(5):   # each body again, now against all the others
        for i in order:
            th[i] = min(angles, key=lambda t: miss(i, t, [j for j in th if j != i]))
    return th


class StarMap:
    def __init__(self, folder, fetch=None):
        self.folder = Path(folder)
        self.fetch = fetch or self._download
        self.out, self.tried = None, 0.0
        self.lock, self.busy = threading.Lock(), False

    def _download(self, name):
        req = urllib.request.Request(API + name, headers={"User-Agent": "sc-telemetry-dash"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))["data"]

    def _list(self, name):
        """A UEX list, from .cache when it is under a week old, else downloaded (an old copy beats none)."""
        f = self.folder / ("uex_" + re.sub(r"[^a-z0-9_]", "_", name) + ".json")
        if not f.exists() or time.time() - f.stat().st_mtime > KEEP:
            try:
                f.write_text(json.dumps(self.fetch(name)), encoding="utf-8")
            except Exception:
                if not f.exists():
                    raise
        return json.loads(f.read_text(encoding="utf-8"))

    def _refresh(self):
        try:
            self.folder.mkdir(exist_ok=True)
            done = self.folder / "starmap.json"
            if done.exists() and time.time() - done.stat().st_mtime < KEEP:
                kept = json.loads(done.read_text(encoding="utf-8"))
                if kept.get("rev") == REV:
                    self.out = kept
                    return
            try:
                data = {n: self._list(n) for n in LISTS}
                live = [s for s in data["star_systems"] if s.get("is_available_live")]
                pairs = {s["id"]: self._list(f"orbits_distances?id_star_system={s['id']}") for s in live}
                self.out = dict(build(data, live, pairs), rev=REV)
                done.write_text(json.dumps(self.out), encoding="utf-8")
            except Exception:
                if done.exists():   # could not refresh: keep using the old map
                    self.out = json.loads(done.read_text(encoding="utf-8"))
        finally:
            self.busy = False

    def view(self):
        """The map, or a status while it is being fetched; never waits."""
        if self.out:
            return self.out
        with self.lock:
            if not self.busy and time.time() - self.tried >= 60:
                self.busy, self.tried = True, time.time()
                threading.Thread(target=self._refresh, daemon=True).start()
        return {"status": "loading" if self.busy else "unavailable", "systems": {}}


def build(data, live, pairs):
    systems = {}
    for s in live:
        d = {}
        for p in pairs[s["id"]]:
            try:
                d[(p["id_orbit_origin"], p["id_orbit_destination"])] = float(p["distance"])
            except (TypeError, ValueError):
                pass

        def dist(a, b):
            return d.get((a, b), d.get((b, a)))

        orbits = [o for o in data["orbits"] if o["id_star_system"] == s["id"] and (o.get("is_available_live") or o.get("is_visible"))]
        star = next((o for o in orbits if o.get("is_star")), None)
        if not star:
            continue
        placed = [o for o in orbits if not o.get("is_star") and dist(star["id"], o["id"])]
        th = layout([o["id"] for o in placed], star["id"], dist)
        by_key = {key(short(o)): o["id"] for o in placed}
        zero, bearing, ccw = HINTS.get(key(s["name"]), (None, 0, None))
        zero, ccw = by_key.get(zero), by_key.get(ccw)
        if zero in th:
            flip = -1 if ccw in th and math.sin(th[ccw] - th[zero]) < 0 else 1
            th = {i: flip * (t - th[zero]) + math.radians(bearing) for i, t in th.items()}

        bodies, index, ring_of = [], {}, {}
        for o in placed:
            r = dist(star["id"], o["id"])
            bodies.append({"id": o["id"], "name": short(o), "kind": kind(o), "r": r,
                           "x": round(r * math.cos(th[o["id"]]), 2), "y": round(r * math.sin(th[o["id"]]), 2), "ring": []})
            ring_of[o["id"]] = bodies[-1]["ring"]
            for name in (o["name"], short(o), o.get("name_origin")):
                if key(name):
                    index.setdefault(key(name), [o["id"], None])
        # Worlds UEX lists with no distances yet (Nyx I), but which live places name as their orbit: UEX files
        # those places under the star. They go where KNOWN says, or failing that inside the innermost known orbit, in the widest gap, marked approx.
        rows_here = [p for n in ("moons", "space_stations", "cities", "outposts") for p in data[n]
                     if p.get("id_star_system") == s["id"] and p.get("is_available_live")]
        named = {key(p.get("orbit_name")) for p in rows_here}
        known = {o["id"] for o in placed} | {star["id"]}
        loose = [o for o in data["orbits"] if o["id_star_system"] == s["id"] and o["id"] not in known and key(o["name"]) in named]
        stand_in = {}
        if loose and bodies:
            inner = min(b["r"] for b in bodies)
            taken = sorted(math.atan2(b["y"], b["x"]) for b in bodies)
            gaps = [(b - a, a) for a, b in zip(taken, taken[1:] + [taken[0] + 2 * math.pi])]
            width, start = max(gaps)
            for n, o in enumerate(loose):
                r, t = inner * (n + 1) / (len(loose) + 1), start + width * (n + 1) / (len(loose) + 1)
                fix = KNOWN.get(key(s["name"]), {}).get(key(short(o)))
                if fix:
                    r, t = fix[0], math.radians(fix[1])
                bodies.append({"id": o["id"], "name": short(o), "kind": "planet", "r": round(r, 2), "approx": not fix,
                               "x": round(r * math.cos(t), 2), "y": round(r * math.sin(t), 2), "ring": []})
                ring_of[o["id"]] = bodies[-1]["ring"]
                stand_in[key(o["name"])] = o["id"]
                index.setdefault(key(short(o)), [o["id"], None])
            for p in rows_here:
                if key(p.get("orbit_name")) in stand_in:
                    p["id_orbit"] = stand_in[key(p.get("orbit_name"))]
        for n, (name, r, deg) in enumerate(EXTRA.get(key(s["name"]), ())):
            if key(name) not in index:
                t = math.radians(deg)
                bodies.append({"id": -1 - n, "name": name, "kind": "other", "r": r,
                               "x": round(r * math.cos(t), 2), "y": round(r * math.sin(t), 2), "ring": []})
                index[key(name)] = [-1 - n, None]
        planets = {b["id"] for b in bodies if b["kind"] == "planet"}

        def here(row):
            return row.get("id_star_system") == s["id"] and row.get("id_orbit") in ring_of and row.get("is_available_live")

        moon_name = {}
        for m in data["moons"]:
            if here(m):
                moon_name[m["id"]] = m["name"]
                if m["id_orbit"] in planets:
                    ring_of[m["id_orbit"]].append({"name": m["name"], "kind": "moon"})
                for name in (m["name"], m.get("name_origin")):
                    if key(name):
                        index.setdefault(key(name), [m["id_orbit"], m["name"]])
        for kind_, rows in (("station", data["space_stations"]), ("city", data["cities"]), ("outpost", data["outposts"])):
            for p in rows:
                if not here(p):
                    continue
                ring = moon_name.get(p.get("id_moon"))
                # a station in orbit of the planet itself gets its own place on the ring
                if kind_ == "station" and not ring and p["id_orbit"] in planets:
                    ring = p.get("nickname") or p["name"]
                    ring_of[p["id_orbit"]].append({"name": ring, "kind": "station"})
                for name in (p["name"], p.get("nickname")):
                    if key(name):
                        index.setdefault(key(name), [p["id_orbit"], ring])
        systems[key(s["name"])] = {"name": s["name"], "star": short(star), "bodies": bodies, "index": index}
    return {"status": "ok", "systems": systems, "built": time.time()}
