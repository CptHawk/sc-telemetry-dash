"""Find the passphrase Star Citizen 5.0 asks telemetry apps for.

The game saves it in the player's profile (attributes.xml) or it can be set in user.cfg.
Read afresh on every connection, so a new one made in the game's Options is picked up.
It is only ever sent to the game on this PC, and never printed or served to the page.
4.x has no passphrase and ignores one.
"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import os
import string


def find_root():
    """The folder that holds LIVE, PTU and so on. Set SC_ROOT, or pass --sc-root, if it is somewhere unusual."""
    if os.environ.get("SC_ROOT"):
        return Path(os.environ["SC_ROOT"])
    tails = (r"Program Files\Roberts Space Industries\StarCitizen", r"Roberts Space Industries\StarCitizen",
             r"RSI\StarCitizen", r"Games\Roberts Space Industries\StarCitizen", r"Games\StarCitizen", "StarCitizen")
    channels = ("LIVE", "PTU", "EPTU", "HOTFIX", "TECH-PREVIEW")
    best, newest = Path(r"C:\Program Files\Roberts Space Industries\StarCitizen"), -1.0
    for drive in string.ascii_uppercase[2:]:
        for tail in tails:
            root = Path(f"{drive}:\\") / tail
            try:
                if not any((root / ch / "Bin64").is_dir() for ch in channels):
                    continue
                played = max(_mtime(root / ch / "Game.log") for ch in channels)
            except OSError:
                continue
            if played > newest:  # several installs: the one played most recently
                best, newest = root, played
    return best


CFG_LINE = re.compile(r"^\s*server\.game\.telemetry\.passphrase\s*=\s*(.*?)\s*$", re.I)


def _usable(value):
    # gRPC metadata only carries printable ASCII; the game allows up to 128 characters
    return bool(value) and len(value) <= 128 and all(32 <= ord(c) < 127 for c in value)


def _mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


DEFAULT_ROOT = find_root()


def find(root=DEFAULT_ROOT):
    """Every passphrase saved under the game folder, most recently played channel first."""
    found = []
    try:
        channels = [d for d in Path(root).iterdir() if d.is_dir()]
    except OSError:
        return found
    for ch in sorted(channels, key=lambda d: _mtime(d / "Game.log"), reverse=True):
        values = []
        for f in sorted(ch.glob("user/client/*/Profiles/*/attributes.xml"), key=_mtime, reverse=True):
            try:
                values += [a.get("value", "") for a in ET.parse(f).iter("Attr")
                           if a.get("name") == "GameTelemetryPassphrase"]
            except (OSError, ET.ParseError):
                pass  # being rewritten by the game: the next try reads it
        try:
            for line in (ch / "user.cfg").read_text(encoding="utf-8-sig", errors="replace").splitlines():
                m = CFG_LINE.match(line)
                if m:
                    values.append(m.group(1).strip('"'))
        except OSError:
            pass
        found += [v for v in values if _usable(v) and v not in found]
    return found
