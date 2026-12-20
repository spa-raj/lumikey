"""Print reports the OMEN Sequencer sends on its vendor (lighting) interface.

Lighting acknowledgements are filtered out, so only other reports show, such as
macro-key presses. Usage: python3 tools/listen_vendor.py [seconds]
"""
import os
import select
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lumikey.devices import sequencer as S  # noqa: E402

path = S.hidraw.find(S.VENDOR, S.PRODUCT, S.LIGHTING_INTERFACE)
fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
end = time.time() + float(sys.argv[1] if len(sys.argv) > 1 else 60)
print("listening on", path, flush=True)
while time.time() < end:
    r, _, _ = select.select([fd], [], [], 1)
    if not r:
        continue
    d = os.read(fd, 64)
    if d[2:4] == b"\x02\x00" and d[4:5] in (b"\xec", b"\xeb"):
        continue  # acknowledgement of a lighting packet
    print(f"{time.time() % 1000:8.2f}", d.hex(), flush=True)
