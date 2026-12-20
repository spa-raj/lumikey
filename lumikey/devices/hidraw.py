"""Find and write to hidraw nodes through sysfs, with no external libraries."""

import glob
import os
import time


def find(vendor, product, interface):
    """Return the /dev/hidrawN path for a USB device's interface, or None."""
    want = f"0003:{vendor:08X}:{product:08X}"
    for node in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        try:
            with open(os.path.join(node, "device", "uevent")) as f:
                uevent = f.read()
        except OSError:
            continue
        if f"HID_ID={want}" not in uevent.upper():
            continue
        # .../1-3/1-3:1.2/0003:03F0:1F41.0006  ->  interface 2
        usb_iface = os.path.basename(os.path.dirname(os.path.realpath(os.path.join(node, "device"))))
        try:
            iface = int(usb_iface.rsplit(".", 1)[1])
        except (IndexError, ValueError):
            continue
        if iface == interface:
            return "/dev/" + os.path.basename(node)
    return None


def input_nodes(vendor, product):
    """All /dev/input/eventN nodes that belong to a USB device."""
    out = []
    for node in sorted(glob.glob("/sys/class/input/event*")):
        try:
            with open(os.path.join(node, "device", "id", "vendor")) as f:
                v = int(f.read(), 16)
            with open(os.path.join(node, "device", "id", "product")) as f:
                p = int(f.read(), 16)
            with open(os.path.join(node, "device", "name")) as f:
                name = f.read().strip()
        except (OSError, ValueError):
            continue
        if v == vendor and p == product:
            out.append(("/dev/input/" + os.path.basename(node), name))
    return out


class HidrawWriter:
    """Writes output reports to a hidraw node.

    The first byte of each packet is the report ID. Every Sequencer packet
    starts with a non-zero byte, so the kernel sends the 64 bytes unchanged,
    exactly what the libusb-based reference tool puts on the wire.
    """

    def __init__(self, path, gap=0.001):
        self.path = path
        self.gap = gap
        self.fd = os.open(path, os.O_WRONLY)

    def write(self, packets):
        for p in packets:
            os.write(self.fd, bytes(p))
            if self.gap:
                time.sleep(self.gap)

    def close(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            finally:
                self.fd = None
