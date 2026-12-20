"""Print which macro key (P1-P5, OMEN) is pressed, using the keyboard's key-event query.

Works while the Lumikey service is running. Usage: python3 tools/listen_macro_keys.py [seconds]
"""
import os
import select
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lumikey.devices import sequencer as S  # noqa: E402

EV = struct.Struct("llHHi")
kb = S.Sequencer()
fds = [os.open(p, os.O_RDONLY | os.O_NONBLOCK) for p, _ in kb.input_nodes()]
end = time.time() + float(sys.argv[1] if len(sys.argv) > 1 else 60)
print("press P1-P5 and the OMEN key", flush=True)
while time.time() < end:
    r, _, _ = select.select(fds, [], [], 1)
    for fd in r:
        data = os.read(fd, EV.size * 64)
        for off in range(0, len(data) - EV.size + 1, EV.size):
            _, _, typ, code, value = EV.unpack_from(data, off)
            if typ == 1 and code == 194 and value == 1:
                t = time.monotonic()
                key = kb.read_macro_key()
                print(f"{key or 'not recognised'}  ({(time.monotonic() - t) * 1000:.0f} ms)", flush=True)
