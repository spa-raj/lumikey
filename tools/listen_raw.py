"""Show raw HID reports that arrive together with a macro-key press.

Reads every hidraw node of the Sequencer plus its key events, and prints only
the raw reports received within 60 ms of a KEY_F24 (194) event, so normal
typing is never shown. Usage: python3 tools/listen_raw.py [seconds]
"""
import glob
import os
import select
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lumikey.devices import sequencer as S  # noqa: E402

EV = struct.Struct("llHHi")
WINDOW = 0.06
seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 60

raw = {}
for node in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
    with open(os.path.join(node, "device", "uevent")) as f:
        if "03F0:00001F41" not in f.read().upper():
            continue
    iface = os.path.basename(os.path.dirname(os.path.realpath(os.path.join(node, "device"))))
    try:
        raw[os.open("/dev/" + os.path.basename(node), os.O_RDONLY | os.O_NONBLOCK)] = f"{os.path.basename(node)}({iface})"
    except OSError as e:
        print("can't open", node, e)
evs = {}
for path, name in S.hidraw.input_nodes(S.VENDOR, S.PRODUCT):
    evs[os.open(path, os.O_RDONLY | os.O_NONBLOCK)] = name

recent = []          # (time, label, hex)
presses = []         # times of F24 events
shown = set()
print("listening:", sorted(raw.values()), flush=True)
end = time.time() + seconds
while time.time() < end:
    r, _, _ = select.select(list(raw) + list(evs), [], [], 0.2)
    now = time.monotonic()
    for fd in r:
        if fd in raw:
            d = os.read(fd, 64)
            if d[2:4] == b"\x02\x00" and d[4:5] in (b"\xec", b"\xeb"):
                continue      # lighting acknowledgement
            recent.append((now, raw[fd], d[:20].hex()))
        else:
            data = os.read(fd, EV.size * 64)
            for off in range(0, len(data) - EV.size + 1, EV.size):
                _, _, typ, code, value = EV.unpack_from(data, off)
                if typ == 1 and code == 194:
                    presses.append((now, value))
    # report raw packets close to an F24 event, then forget everything older
    for t, label, hx in recent:
        for pt, value in presses:
            if abs(t - pt) <= WINDOW and (t, label, hx) not in shown:
                shown.add((t, label, hx))
                print(f"F24 {'down' if value else 'up'}: {label} {hx}", flush=True)
    cutoff = now - 0.5
    recent = [x for x in recent if x[0] > cutoff]
    presses = [p for p in presses if p[0] > cutoff]
    shown = {s for s in shown if s[0] > cutoff}
