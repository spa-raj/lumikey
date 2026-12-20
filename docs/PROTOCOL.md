# HP OMEN Sequencer lighting protocol

USB `03f0:1f41`. Lighting is on **interface 2** (OUT endpoint `0x04`). Every report is **64 bytes**, and the first byte is the report ID. On Linux, write each packet to the interface's `/dev/hidrawN` as is.

## Per-key colours

| # | Bytes | Meaning |
|---|---|---|
| 1 | `09 00 01 00 ff` | select lighting mode |
| 2 | `04 00 02 00 fc ea` | begin colour upload |
| 3 | `04 01 12 00` + `ff` ×18 | zone mask |
| 4–6 | `05 0n LL 00` + LL bytes | **red** for LED slots, n = 0, 1, 2 and LL = `3c`, `3c`, `18` |
| 7–9 | `06 0n LL 00` + … | **green** |
| 10–12 | `07 0n LL 00` + … | **blue** |
| 13 | `04 01 12 00` + `ff` ×18 | commit |

The three chunks cover LED slots 0–59, 60–119 and 120–143. The slot-to-key table is `SLOT_TO_KEY` in [`lumikey/devices/sequencer.py`](../lumikey/devices/sequencer.py). 113 slots have an LED.

When Lumikey streams animation frames, it sends the full sequence once, then only packets 4–13 for each frame after that.

## Built-in animations

Packet 1 as above, then:

| Offset | Value |
|---|---|
| 0 | `03` |
| 1 | effect: `01` color cycle, `02` starlight, `03` breathing, `04` ghosting, `05` ripple, `06` wave, `07` line streak, `08` raindrop |
| 2 | `16` |
| 5 | theme: `01` custom, `02` volcano, `03` jungle, `04` ocean, `05` galaxy (color cycle and wave only) |
| 6 | custom: number of colours − 1; otherwise `04` |
| 10–21 | up to 4 custom colours, RGB |
| 22 | speed: `00` slow, `01` medium, `02` fast |
| 23 | ripple size: `00` small, `01` medium, `02` big |
| 24 | wave direction: `00` outwards, `01` inwards, `02` left, `03` right, `04` up, `05` down |

## Replies

Every command is answered with an input report on the same interface. Bytes 0–1 repeat the command and index, and bytes 4–5 are `ec ac` when it was accepted or `ec fa` when it was rejected.

## Macro keys

The OMEN key and P1–P5 all report `KEY_F24` (HID usage `0x70073`) on interface 1, with nothing in that report to tell them apart. The keyboard also latches a code for the key, which is read and cleared on interface 2. This was decoded from OMEN Gaming Hub by [RizwanNaasir/hp-sequenser](https://github.com/RizwanNaasir/hp-sequenser) and confirmed on Linux.

| Action | Bytes | Reply |
|---|---|---|
| Ask which key | `80 04 00 00` | `80 04 01 00 <code>`: 16–20 = P1–P5, 32 = OMEN, `ff` = none |
| Clear the latch | `01 04 01 00 ff` | `01 04 02 00 ec ac` |

Lumikey sends the query when F24 arrives (the answer takes about 4 ms), then clears the latch. `80 01 00 00` returns device information.

## Not yet known


- A hardware brightness command. Lumikey scales colours instead.
- Whether the keyboard can save lighting onboard so it survives a power cycle. Lumikey re-sends it.

Captures from OMEN Gaming Hub (Wireshark + USBPcap on Windows) that answer these are welcome.
