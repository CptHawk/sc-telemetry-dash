"""Fake telemetry feed for testing the dashboard without the game.

    python fake_game.py --port 2943     then:  python server.py --game 127.0.0.1:2943
"""
import argparse
import math
import time
from concurrent import futures

import grpc

from server import load_messages

FIVE = True
DESCENT = QUIRK = NOGEAR = NAV = False


# --nav: (where the ship is, as the game names it widest first; the name the quantum drive shows for it; metres flown to get there)
TRIPS = [(("Stanton", "Crusader", "Orison"), "Orison", 9.0e7),
         (("Stanton", "Crusader", "Daymar", "Shubin Mining Facility SCD-1"), "Daymar", 6.5e7),
         (("Stanton", "ArcCorp", "Area18"), "ArcCorp", 4.2e10),
         (("Stanton", "HUR-L1 Green Glade Station"), "HUR-L1 Green Glade Station", 2.9e10),
         (("Stanton", "Pyro Gateway"), "Pyro Gateway", 2.9e10),
         (("Stanton", "microTech", "Port Tressler"), "Port Tressler", 6.8e10),
         (("Stanton", "Crusader", "Yela", "GrimHEX"), "GrimHEX", 5.8e10)]
NYX_TRIPS = [(("Nyx", "Delamar", "Levski"), "Levski", 1.2e10),
             (("Nyx", "Nyx I", "Nam's Hub"), "Nyx I", 1.1e10),
             (("Nyx", "QV Breaker Station BRK-548"), "QV Breaker Station BRK-548", 5.0e10),
             (("Nyx", "People's Service Station Alpha"), "People's Service Station Alpha", 5.0e10)]


def frames(Resp):
    t0 = time.time()
    n = 0
    while True:
        t = time.time() - t0
        n += 1
        m = Resp()
        s = m.vehicle.state
        s.name, s.class_name, s.type, s.lights_enabled = "DRAK_Cutter_1234567", "DRAK_Cutter", 1, True
        fs = s.flight.state
        fs.is_landed, fs.gear, fs.vtol = False, 1 + int(t / 6) % 4, 1
        st = s.flight.settings
        st.ifcs_coupled.enabled = st.ifcs_coupled.active = True
        st.ifcs_g_safe.enabled = st.ifcs_g_safe.active = True
        st.ifcs_esp.enabled = True
        st.ifcs_cruise_mode.enabled = True
        st.ifcs_cruise_mode.active = int(t / 8) % 2 == 0
        st.ifcs_speed_limiter.enabled = True
        i = s.flight.instruments
        i.speed = 180 + 120 * math.sin(t / 3)
        i.hydrogen_fuel = max(0.05, 1 - (t % 120) / 120)
        i.g_meter.current, i.g_meter.max = 1 + 2.5 * abs(math.sin(t / 2)), 6.5
        i.boost.engaged = math.sin(t / 3) > 0.6
        i.boost.output, i.boost.reserves = max(0, math.sin(t / 3)), 0.5 + 0.5 * math.cos(t / 5)
        i.altitude = 3.4e38 if int(t / 20) % 2 else 4200 + 800 * math.sin(t / 4)
        if DESCENT:  # rolling hills below, sinking from 3 km to a landing over 40 s, then repeat
            ph = t % 45
            ground = 600 + 180 * math.sin(t / 2.3) + 60 * math.sin(t / 0.7)
            height = max(0.0, 3000 * (1 - ph / 40) ** 2)
            i.altitude, i.radar_altitude = ground + height, height
            i.vertical_speed_indicator = -150 * (1 - ph / 40) if ph < 40 else 0.0
            fs.gear = 1 if NOGEAR else 3 if height < 400 else 1
            if QUIRK and height > 500:  # as reported for the real game: no ground reading up high
                i.radar_altitude = i.altitude
        else:
            i.radar_altitude = i.altitude if i.altitude > 1e30 else 950 + 300 * math.sin(t / 4)
            i.vertical_speed_indicator = 25 * math.cos(t / 4)
        i.atmospheric_density, i.heading = 0.9, (t * 12) % 360
        p = s.power
        p.powerplants = p.engines = p.coolers = p.life_support = p.sensors = True
        p.shield_generators = p.shield_emitters = p.gravity_generators = True
        p.weapons = int(t / 10) % 2 == 0
        an = s.annunciators
        an.pwr = an.cool = 1
        an.wpn = 4 if p.weapons else 2
        an.radr = 4 if int(t / 14) % 3 == 1 else 1
        an.misl = (1, 1, 6, 5)[int(t / 6) % 4]
        an.thr = 6 if i.boost.engaged else 1
        an.shld = 3 if int(t / 7) % 3 == 1 else 1
        an.hit = 5 if int(t / 9) % 4 == 2 else 1
        an.prox = 4 if int(t / 11) % 3 == 1 else 1
        an.qdrv = 2
        if FIVE and "shields" in s.DESCRIPTOR.fields_by_name:  # 5.0-only fields
            s.shields.level = 0.5 + 0.5 * math.cos(t / 6)
            s.shields.faces.extend([max(0, math.cos(t / 6 + k)) for k in range(4)])
            s.health = 0.95 - 0.12 * (int(t / 13) % 6)  # a hit every 13 s
            s.master_mode.mode, s.master_mode.spooled = 1 + int(t / 10) % 2, int(t / 5) % 2 == 0
            q, phase = s.quantum_travel, int(t / 8) % 4
            used = int(t / 32) + ((t % 8) / 8 if phase == 2 else 1 if phase == 3 else 0)  # each jump burns 6%
            i.quantum_fuel = max(0.05, 0.9 - 0.06 * used)
            q.state = (2, 3, 4, 5)[phase]
            if phase == 1:
                q.spool_ratio, q.calibration_ratio = min(1, (t % 8) / 4), (t % 8) / 8
                q.destination.id, q.destination.display_name = "Stanton2b", "Daymar"
            if phase == 2:
                q.destination.id, q.destination.display_name = "Stanton2b", "Daymar"
                q.eta_seconds, q.remaining_distance_m = 8 - t % 8 + 95, (8 - t % 8) * 1.4e9
        if NAV and FIVE:   # stay in NAV and fly a round of quantum trips: 5 s idle, 6 s aligning, 20 s travelling, 4 s cooling
            leg, ph = int(t / 35) % len(TRIPS), t % 35
            place, (dest, metres) = TRIPS[leg][0], TRIPS[(leg + 1) % len(TRIPS)][1:]
            s.master_mode.mode, s.master_mode.spooled = 1, True
            s.shields.level = 0
            del s.shields.faces[:]
            q = s.quantum_travel
            q.Clear()
            q.state = 2 if ph < 5 else 3 if ph < 11 else 4 if ph < 31 else 5
            i.quantum_fuel = max(0.05, 0.9 - 0.06 * (int(t / 35) + (min(1, max(0, (ph - 11) / 20)))))
            if 5 <= ph < 31:
                q.destination.id, q.destination.display_name = dest, dest
            if 5 <= ph < 11:
                q.spool_ratio, q.calibration_ratio = min(1, (ph - 5) / 3), (ph - 5) / 6
            if 11 <= ph < 31:
                q.eta_seconds, q.remaining_distance_m = 31 - ph, metres * (31 - ph) / 20
                i.speed = metres / 20
            if ph >= 31:
                place = TRIPS[(leg + 1) % len(TRIPS)][0]
        w = m.weapons
        w.preset_name, w.settings.gimbals_locked = "All Guns", False
        for name in ("CF-227 Badger Repeater", "CF-227 Badger Repeater"):
            ws = w.weapons.add()
            ws.name, ws.is_powered, ws.ready_to_fire = name, p.weapons, p.weapons
        for typ, amt in ((1, 18), (2, 6)):
            cm = w.countermeasures.add()
            cm.type, cm.amount = typ, amt
        on_foot = FOOT is not None and (FOOT == 0 or int(t / FOOT) % 2 == 1)
        if on_foot:   # like the game: no vehicle or weapons frame away from a seat
            m.ClearField("vehicle"); m.ClearField("weapons")
        a = m.actor
        v = a.vitals
        v.health.current, v.health.max = 80 + 20 * math.sin(t / 15), 100
        v.hunger.current, v.hunger.max = 62, 100
        v.thirst.current, v.thirst.max = 34, 100
        v.oxygen.current, v.oxygen.max = 1, 1
        v.body_temperature.current, v.body_temperature.max = 36.6, 43
        v.heart_rate, v.gravity, v.pressure = 72 + 20 * abs(math.sin(t / 2)), 1.0, 0.98
        a.state.locomotion, a.state.crew_role = (1, 0) if on_foot else (3, 1)
        # the balance moves every 9 s: a sale, a purchase, a small fee
        a.state.seat_name, a.state.uec_balance = "" if on_foot else "Seat_Pilot", 1_234_567 + sum((48_200, -15_390, -350)[k % 3] for k in range(int(t / 9)))
        a.state.player_name = "TestPilot"
        a.environment.external_temperature, a.environment.breathable_atmosphere = -42.5, False
        if FIVE and "location" in a.state.DESCRIPTOR.fields_by_name:
            for shown in (place if NAV else ("Stanton", "Crusader", "Orison")):
                h = a.state.location.hierarchy.add()
                h.id, h.display_name = shown.replace(" ", ""), shown
            a.state.location.armistice_zone, a.state.crime_stat = int(t / 15) % 2 == 0, 0
            tc = a.state.tracked_contract
            tc.revision = 7
            if n % 100 == 1:  # like the game: details only once per revision, here repeated now and then
                tc.details.title, tc.details.giver_name = "Covalex Rush Delivery", "Covalex"
                tc.details.current_objective.text = "Deliver 3/5 boxes to Area18" if not on_foot else "Collect the remaining two boxes from the Covalex depot at Orison and deliver them to the Area18 freight office"
                tc.details.objectives_completed, tc.details.objectives_total = 3, 5
                tc.details.ends_at_unix_ms = int((t0 + (CONTRACT or 1800)) * 1000)
        if n % 170 == 1:
            m.events.events.add().type = 3
        yield m
        time.sleep(1 / 17)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=2943)
    ap.add_argument("--live", action="store_true", help="imitate 4.10 LIVE (no shields/hull/master mode)")
    ap.add_argument("--passphrase", help="refuse clients that do not send this, like 5.0")
    ap.add_argument("--descent", action="store_true", help="fly a repeating descent over hills, to exercise the profile view")
    ap.add_argument("--radar-quirk", action="store_true", help="with --descent: radar altitude repeats the sea-level altitude above 500 m")
    ap.add_argument("--no-gear", action="store_true", help="with --descent: leave the gear up, to raise CHECK GEAR")
    ap.add_argument("--unset", action="store_true", help="imitate 5.0 before it has made a passphrase")
    ap.add_argument("--lockout", type=int, default=0, metavar="N",
                    help="after N wrong passphrases within a second, refuse every call for a second, like 5.0")
    ap.add_argument("--foot", type=int, metavar="N", help="alternate N seconds seated and N seconds on foot (0: always on foot)")
    ap.add_argument("--contract", type=int, metavar="S", help="seconds the tracked contract has left at the start (default 1800)")
    ap.add_argument("--nav", action="store_true", help="stay in NAV mode and fly a round of quantum trips, to exercise the system map")
    ap.add_argument("--nyx", action="store_true", help="with --nav: fly the round in the Nyx system instead of Stanton")
    args = ap.parse_args()
    global FIVE, DESCENT, QUIRK, NOGEAR, FOOT, CONTRACT, NAV
    NAV = args.nav
    if args.nyx:
        TRIPS[:] = NYX_TRIPS
    FIVE, DESCENT, QUIRK, NOGEAR = not args.live, args.descent, args.radar_quirk, args.no_gear
    FOOT, CONTRACT = args.foot, args.contract
    Req, Resp = load_messages()

    wrong, locked = [], [0.0]

    def serve(req, ctx):
        sent = dict(ctx.invocation_metadata()).get("authorization")
        now = time.time()
        if args.unset:
            ctx.abort(grpc.StatusCode.UNAVAILABLE, "No passphrase yet")
        if now < locked[0]:
            ctx.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, "Too many wrong passphrases")
        if args.passphrase and sent != "Bearer " + args.passphrase:
            wrong[:] = [t for t in wrong if now - t < 1] + [now]
            if args.lockout and len(wrong) >= args.lockout:
                locked[0] = now + 1
            ctx.abort(grpc.StatusCode.UNAUTHENTICATED, "Wrong or missing passphrase")
        yield from frames(Resp)

    handler = grpc.method_handlers_generic_handler("sc.game.telemetry.v1.GameTelemetryService", {
        "TelemetryStream": grpc.unary_stream_rpc_method_handler(
            serve,
            request_deserializer=Req.FromString, response_serializer=Resp.SerializeToString)})
    srv = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    srv.add_generic_rpc_handlers((handler,))
    srv.add_insecure_port(f"127.0.0.1:{args.port}")
    srv.start()
    print(f"Fake telemetry on 127.0.0.1:{args.port}")
    srv.wait_for_termination()


if __name__ == "__main__":
    main()
