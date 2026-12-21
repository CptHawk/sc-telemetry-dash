"""Watch the raw telemetry stream for N seconds and summarise every field: range, distinct values, changes."""
import collections
import sys
import time

import grpc
from google.protobuf import unknown_fields

from server import METHOD, load_messages

SECS = float(sys.argv[1]) if len(sys.argv) > 1 else 120
Req, Resp = load_messages()
num = {}                                   # path -> [min, max, first, last]
cat = collections.defaultdict(list)        # path -> ordered distinct values
changes = collections.Counter()
kinds, unk, events = collections.Counter(), collections.Counter(), []
lastv = {}


def walk(msg, path, t):
    for uf in unknown_fields.UnknownFieldSet(msg):
        unk[f"{path}#{uf.field_number}"] += 1
    for fd in msg.DESCRIPTOR.fields:
        p = path + fd.name
        if fd.message_type:
            if fd.is_repeated:
                vals = getattr(msg, fd.name)
                rec(p + ".len", len(vals), t)
                for i, v in enumerate(vals):
                    walk(v, f"{p}[{i}].", t)
            elif msg.HasField(fd.name):
                walk(getattr(msg, fd.name), p + ".", t)
            else:
                rec(p, "<absent>", t)
        elif fd.is_repeated:
            vals = list(getattr(msg, fd.name))
            rec(p + ".len", len(vals), t)
            for i, v in enumerate(vals):
                rec(f"{p}[{i}]", v, t)
        else:
            if fd.has_presence and not msg.HasField(fd.name):
                rec(p, "<absent>", t)
                continue
            v = getattr(msg, fd.name)
            if fd.enum_type:
                v = fd.enum_type.values_by_number[v].name
            rec(p, v, t)


def rec(p, v, t):
    if lastv.get(p, v) != v:
        changes[p] += 1
    lastv[p] = v
    if isinstance(v, float):
        s = num.setdefault(p, [v, v, v, v])
        s[0], s[1], s[3] = min(s[0], v), max(s[1], v), v
    elif v not in cat[p] and len(cat[p]) < 12:
        cat[p].append(v)


n, t0 = 0, time.time()
with grpc.insecure_channel("127.0.0.1:2942") as ch:
    call = ch.unary_stream(METHOD, request_serializer=Req.SerializeToString, response_deserializer=Resp.FromString)
    try:
        for m in call(Req(), timeout=SECS):
            n += 1
            t = time.time() - t0
            for fd, _ in m.ListFields():
                kinds[fd.name] += 1
            for ev in m.events.events:
                events.append((round(t, 1), ev.DESCRIPTOR.fields_by_name["type"].enum_type.values_by_number[ev.type].name))
            for fd in m.DESCRIPTOR.fields:
                if m.HasField(fd.name) and fd.name != "events":
                    walk(getattr(m, fd.name), fd.name + ".", t)
    except grpc.RpcError as e:
        if e.code() != grpc.StatusCode.DEADLINE_EXCEEDED:
            print("stream error", e.code(), e.details())

print(f"frames={n} in {time.time()-t0:.0f}s  sub-frames={dict(kinds)}")
print("unknown fields:", dict(unk) or "none")
print("events:", events or "none")
print("\n-- numeric fields (min .. max, changes)")
for p, (lo, hi, first, last) in sorted(num.items()):
    flag = "" if changes[p] else "   [constant]"
    print(f"  {p:62s} {lo:.4g} .. {hi:.4g}  ({changes[p]} changes){flag}")
print("\n-- other fields that CHANGED")
for p, vals in sorted(cat.items()):
    if changes[p]:
        print(f"  {p:62s} {changes[p]}x: {vals}")
print("\n-- other fields constant")
for p, vals in sorted(cat.items()):
    if not changes[p]:
        print(f"  {p:62s} {vals[0]}")
