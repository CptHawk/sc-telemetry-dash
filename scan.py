"""One-off survey of what the game's local gRPC server exposes beyond the dashboard's fields."""
import collections
import passphrase
import mmap
import re
import sys
import time

import grpc
from google.protobuf import unknown_fields

from server import METHOD, load_messages

ADDR = "127.0.0.1:2942"
EXE = str(passphrase.DEFAULT_ROOT / "LIVE" / "Bin64" / "StarCitizen.exe")
LOG = str(passphrase.DEFAULT_ROOT / "LIVE" / "Game.log")


def unknown(msg, path=""):
    out = []
    for uf in unknown_fields.UnknownFieldSet(msg):
        out.append(f"{path}#{uf.field_number} (wire {uf.wire_type})")
    for fd, val in msg.ListFields():
        if fd.message_type:
            for v in (val if fd.is_repeated else [val]):
                out += unknown(v, f"{path}{fd.name}.")
    return out


print("== 1. Raw stream, 6 seconds ==")
Req, Resp = load_messages()
kinds, unk, sizes, n = collections.Counter(), collections.Counter(), [], 0
seen_vals = collections.defaultdict(set)
with grpc.insecure_channel(ADDR) as ch:
    call = ch.unary_stream(METHOD, request_serializer=Req.SerializeToString, response_deserializer=Resp.FromString)
    stream = call(Req(), timeout=6)
    t0 = time.time()
    try:
        for m in stream:
            n += 1
            sizes.append(m.ByteSize())
            for fd, _ in m.ListFields():
                kinds[fd.name] += 1
            for u in unknown(m):
                unk[u] += 1
            if m.HasField("force_feedback"):
                ff = m.force_feedback
                seen_vals["ff.gunfire"].add(round(ff.gunfire, 2))
                seen_vals["ff.stick_shaker"].add(round(ff.stick_shaker, 2))
                seen_vals["ff.linear.x.res"].add(round(ff.linear.x.resistance, 2))
                seen_vals["ff.angular.x.res"].add(round(ff.angular.x.resistance, 2))
            if m.HasField("turret"):
                seen_vals["turret.light_amp"].add(m.turret.light_amplification)
    except grpc.RpcError as e:
        if e.code() != grpc.StatusCode.DEADLINE_EXCEEDED:
            print("stream error:", e.code(), e.details())
    dt = time.time() - t0
print(f"frames={n} rate={n/dt:.1f}/s avg_size={sum(sizes)/max(1,len(sizes)):.0f} bytes")
print("sub-frames seen:", dict(kinds))
print("fields NOT in schema:", dict(unk) or "none")
for k, v in seen_vals.items():
    print(f"  {k}: {sorted(v)[:12]}")

print("\n== 2. Other methods / reflection on the same port ==")
with grpc.insecure_channel(ADDR) as ch:
    ident = lambda b: b
    for meth in ("/grpc.reflection.v1alpha.ServerReflection/ServerReflectionInfo",
                 "/grpc.reflection.v1.ServerReflection/ServerReflectionInfo",
                 "/grpc.health.v1.Health/Check",
                 "/sc.game.telemetry.v1.GameTelemetryService/ListTriggerableActions",
                 "/sc.game.telemetry.v1.GameTelemetryService/TriggerGameAction"):
        try:
            if "Reflection" in meth:
                # list_services request = field 3 (string) -> 0x1a 0x00
                resp = list(ch.stream_stream(meth, request_serializer=ident, response_deserializer=ident)(iter([b"\x1a\x00"]), timeout=3))
                print(meth, "->", resp)
            elif "Trigger" in meth and "List" not in meth:
                print(meth, "-> not called (would send a command)")
            else:
                print(meth, "->", ch.unary_unary(meth, request_serializer=ident, response_deserializer=ident)(b"", timeout=3))
        except grpc.RpcError as e:
            print(meth, "->", e.code().name, (e.details() or "")[:80])

print("\n== 3. Game.log: registered services / local server lines ==")
pat = re.compile(r"Register Service|Local services|\[Insecure\]|GameTelemetry|\[Env Var|grpc\.client\.server|telemetry", re.I)
with open(LOG, encoding="utf-8", errors="replace") as f:
    shown = 0
    for line in f:
        if pat.search(line) and shown < 40:
            print(" ", line.rstrip()[:230])
            shown += 1

print("\n== 4. Strings in the exe ==")
with open(EXE, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as buf:
    def strings(rx):
        return sorted({m.group(0).decode("ascii", "replace") for m in re.finditer(rx, buf)})
    print("-- config options:")
    for s in strings(rb"(?:server\.game\.telemetry|grpc\.client\.server|GRPC_CLIENT_SERVER|grpc-client-server|GameTelemetry|LocalServices)[\w.\-]{0,60}"):
        print("  ", s)
    print("-- proto files under sc/game/:")
    for s in strings(rb"sc/game/[\w/]{1,80}\.proto"):
        print("  ", s)
    print("-- telemetry RPC paths:")
    for s in strings(rb"/sc\.game\.[\w.]{1,80}/\w{1,60}"):
        print("  ", s)
