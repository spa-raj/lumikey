"""Show the HID scan codes sent with one key code (default 194, KEY_F24).

The Sequencer's OMEN and P1-P5 keys all report KEY_F24, but each may carry a
different MSC_SCAN value. Only frames that contain the chosen key code are
printed, so ordinary typing is never logged.

Usage: python3 tools/listen_scan.py [seconds] [keycode]
"""
import os
import select
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lumikey.devices import sequencer as S  # noqa: E402

EV = struct.Struct("llHHi")
EV_SYN, EV_KEY, EV_MSC, MSC_SCAN = 0, 1, 4, 4
seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 60
watch = int(sys.argv[2]) if len(sys.argv) > 2 else 194

fds = {}
for path, name in S.hidraw.input_nodes(S.VENDOR, S.PRODUCT):
    try:
        fds[os.open(path, os.O_RDONLY | os.O_NONBLOCK)] = name
    except OSError as e:
        print("can't open", path, e)
frames = {fd: [] for fd in fds}
print("listening", sorted(set(fds.values())), flush=True)
end = time.time() + seconds
while time.time() < end:
    r, _, _ = select.select(list(fds), [], [], 1)
    for fd in r:
        data = os.read(fd, EV.size * 64)
        for off in range(0, len(data) - EV.size + 1, EV.size):
            _, _, typ, code, value = EV.unpack_from(data, off)
            if typ == EV_SYN:
                frame, frames[fd] = frames[fd], []
                keys = [(c, v) for t, c, v in frame if t == EV_KEY]
                if any(c == watch for c, _ in keys):
                    scans = [hex(v & 0xFFFFFFFF) for t, c, v in frame if t == EV_MSC and c == MSC_SCAN]
                    print(f"{time.time() % 1000:8.2f} {fds[fd]}: keys={keys} scan={scans}", flush=True)
            else:
                frames[fd].append((typ, code, value))
