"""Pull the telemetry protobuf schema out of StarCitizen.exe (read-only file scan).

The game embeds serialized FileDescriptorProtos for its gRPC services. This finds
the sc/game/telemetry/v1 ones plus anything they import and writes schema.desc
(a FileDescriptorSet) next to this script. Re-run after a game patch.
"""
import argparse
import passphrase
import mmap
import sys
from pathlib import Path

from google.protobuf import descriptor_pb2, descriptor_pool

HERE = Path(__file__).parent
DEFAULT_EXE = str(passphrase.DEFAULT_ROOT / "LIVE" / "Bin64" / "StarCitizen.exe")
PREFIX = b"sc/game/telemetry/v1/"


def read_varint(buf, pos):
    result = shift = 0
    while True:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, pos
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def walk_end(buf, start, limit):
    """Walk top-level FileDescriptorProto fields from start; return every field boundary."""
    pos, ends = start, []
    while pos < limit:
        try:
            tag, nxt = read_varint(buf, pos)
            field, wire = tag >> 3, tag & 7
            if not 1 <= field <= 14:
                break
            if wire == 2:
                ln, nxt = read_varint(buf, nxt)
                nxt += ln
            elif wire == 0:
                _, nxt = read_varint(buf, nxt)
            else:
                break
            if nxt > limit:
                break
        except (ValueError, IndexError):
            break
        pos = nxt
        ends.append(pos)
    return ends


def parse_at(buf, start):
    for end in reversed(walk_end(buf, start, min(len(buf), start + 4_000_000))):
        fd = descriptor_pb2.FileDescriptorProto()
        try:
            fd.ParseFromString(bytes(buf[start:end]))
        except Exception:
            continue
        if fd.name and (fd.message_type or fd.service or fd.enum_type):
            return fd
    return None


def find_file(buf, name=None):
    """Find descriptors whose name == `name`, or (name=None) any under PREFIX."""
    needle = name.encode() if name else PREFIX
    found, pos = {}, 0
    while True:
        hit = buf.find(needle, pos)
        if hit < 0:
            break
        pos = hit + 1
        # name field is: 0x0A <len> <name>; len < 128 so one byte
        if hit < 2 or buf[hit - 2] != 0x0A:
            continue
        ln = buf[hit - 1]
        fname = bytes(buf[hit:hit + ln])
        if not fname.endswith(b".proto") or (name and fname != needle):
            continue
        fd = parse_at(buf, hit - 2)
        if fd and fd.name not in found:
            found[fd.name] = fd
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=DEFAULT_EXE)
    ap.add_argument("--out", default="schema", help="output base name (writes <out>.desc and <out>.txt)")
    args = ap.parse_args()
    out = args.out

    with open(args.exe, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as buf:
        files = find_file(buf)
        if not files:
            sys.exit("No telemetry descriptors found in " + args.exe)
        todo = [d for fd in files.values() for d in fd.dependency]
        while todo:
            dep = todo.pop()
            if dep in files:
                continue
            try:
                descriptor_pool.Default().FindFileByName(dep)  # google/protobuf/*
                continue
            except KeyError:
                pass
            got = find_file(buf, dep)
            if dep not in got:
                sys.exit("Missing import: " + dep)
            files[dep] = got[dep]
            todo.extend(got[dep].dependency)

    fds = descriptor_pb2.FileDescriptorSet(file=list(files.values()))
    (HERE / f"{out}.desc").write_bytes(fds.SerializeToString())

    # Human-readable dump for reference
    lines = []
    for fd in files.values():
        lines.append(f"// ===== {fd.name}  package {fd.package}")
        for svc in fd.service:
            for m in svc.method:
                s = "stream " if m.server_streaming else ""
                lines.append(f"rpc {svc.name}.{m.name}({m.input_type}) returns ({s}{m.output_type})")
        for en in fd.enum_type:
            lines.append(f"enum {en.name} {{ " + ", ".join(f"{v.name}={v.number}" for v in en.value) + " }")

        def dump(msg, ind=""):
            lines.append(f"{ind}message {msg.name} {{")
            for en in msg.enum_type:
                lines.append(f"{ind}  enum {en.name} {{ " + ", ".join(f"{v.name}={v.number}" for v in en.value) + " }")
            for nm in msg.nested_type:
                dump(nm, ind + "  ")
            for fl in msg.field:
                t = fl.type_name or descriptor_pb2.FieldDescriptorProto.Type.Name(fl.type)[5:].lower()
                rep = "repeated " if fl.label == 3 else ""
                oneof = f"  // oneof {msg.oneof_decl[fl.oneof_index].name}" if fl.HasField("oneof_index") else ""
                lines.append(f"{ind}  {rep}{t} {fl.name} = {fl.number};{oneof}")
            lines.append(f"{ind}}}")

        for msg in fd.message_type:
            dump(msg)
    (HERE / f"{out}.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {out}.desc and {out}.txt ({len(files)} files: {', '.join(files)})")


if __name__ == "__main__":
    main()
