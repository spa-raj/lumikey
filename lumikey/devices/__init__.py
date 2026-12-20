from .sequencer import Sequencer

DRIVERS = [Sequencer]


def open_first():
    """Open the first supported keyboard, or raise FileNotFoundError."""
    for drv in DRIVERS:
        if drv.present():
            return drv()
    raise FileNotFoundError("No supported keyboard found (HP OMEN Sequencer, 03f0:1f41).")


def any_present():
    return any(d.present() for d in DRIVERS)
