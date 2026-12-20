# Contributing to Lumikey

Thanks for helping. Lumikey is small, has no dependencies beyond Python and the system's GTK, and you can work on most of it without owning the keyboard.

## Ways to help

- **Report a bug** with the [bug report form](https://github.com/spa-raj/lumikey/issues/new?template=bug_report.yml). Include the output of `lumikey status`.
- **Fix a key mapping.** If a key lights the wrong LED, use the [key mapping form](https://github.com/spa-raj/lumikey/issues/new?template=key_mapping.yml) or send a pull request (see [Key mappings](#key-mappings)).
- **Decode more of the protocol.** How the keyboard reports *which* macro key was pressed, its brightness command and its onboard memory are still unknown. USB captures from OMEN Gaming Hub on Windows help a lot. See [issue #1](https://github.com/spa-raj/lumikey/issues/1) and [Protocol research](#protocol-research).
- **Write code**: new layer effects, other keyboard layouts (ISO, other regions), translations, packaging for other distributions.
- **Improve the docs.**

For anything bigger than a small fix, open an issue first so we can agree on the approach.

## Getting set up

You need Python 3.10 or newer. The app also needs PyGObject with GTK 4 and libadwaita 1.5+. On Ubuntu that's `sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1`.

```bash
git clone https://github.com/spa-raj/lumikey.git
cd lumikey
python3 -m unittest discover -s tests       # run the tests
```

### Without the keyboard

`tools/dev_daemon.py` runs the real service against a simulated keyboard, so you can work on effects and the app on any machine. Use a separate config folder so your own profiles stay untouched:

```bash
export XDG_CONFIG_HOME=/tmp/lumikey-dev
python3 tools/dev_daemon.py --port 47299 &   # service, simulated keyboard
python3 -m lumikey gui                       # the app, talking to it
python3 -m lumikey status                    # the CLI works too
```

`tools/shot.py` saves a PNG of the app window, which is handy for checking UI changes and for pull requests:

```bash
python3 tools/shot.py /tmp/lighting.png lighting 0 1180 860 dark
```

### With the keyboard

Stop the installed service first, so two copies don't fight over the keyboard, then run yours in the foreground:

```bash
systemctl --user stop lumikey
python3 -m lumikey daemon                    # Ctrl+C to stop
systemctl --user start lumikey               # when you're done
```

## How the code is organised

| Path | What's there |
|---|---|
| `lumikey/devices/sequencer.py` | The keyboard's protocol: LED slot map, per-key packets, onboard effects |
| `lumikey/devices/hidraw.py` | Finds the keyboard in sysfs and writes HID reports |
| `lumikey/layout.py` | Key names and their positions, shared by all effects |
| `lumikey/effects.py` | Layer effects. Each one returns `{key: (r, g, b)}` for its keys |
| `lumikey/engine.py` | Stacks layers, drives the keyboard, recovers after sleep and unplugging |
| `lumikey/daemon.py` | The service and its local JSON API |
| `lumikey/gestures.py` | Turns presses of the shared macro key into press / double / hold gestures |
| `lumikey/macros.py`, `uinput.py`, `inputdev.py` | Macros, the virtual keyboard and reading key presses |
| `lumikey/audio.py`, `screen.py` | Music visualizer and screen sync sources |
| `lumikey/gui/` | The GTK 4 / libadwaita app (`stage.py` draws the keyboard preview) |
| `lumikey/web/` | The browser panel (`lumikey ui --web`) |
| `lumikey/cli.py` | The `lumikey` command |
| `packaging/`, `data/` | Debian package, udev rule, systemd unit, desktop file, icon, AppStream metadata |
| `tests/` | Unit tests; `test_protocol.py` checks packets byte for byte |

## Guidelines

**Dependencies.** Lumikey uses only the Python standard library plus PyGObject from the system. Please don't add packages from PyPI. If something seems to need one, raise it in an issue first.

**Code style.** Code must pass `python -m pyflakes lumikey tests tools`. Keep functions small and name things for what they mean to the user. Comments should say why, not what.

**Tests.** Add a test for any change in behaviour. Anything that touches packets belongs in `tests/test_protocol.py`, and must keep the existing byte-for-byte checks passing.

**The app.** Follow the [GNOME Human Interface Guidelines](https://developer.gnome.org/hig/) and use standard libadwaita widgets. Keep libadwaita 1.5 compatibility, because Ubuntu 24.04 ships it. Don't build `Gsk.RoundedRect` from Python: it crashes PyGObject, so `stage.py` draws with `Gsk.PathBuilder` instead. Keep text readable (4.5:1 contrast), keep everything usable from the keyboard, and give icon-only buttons an accessible label. [docs/DESIGN-REVIEW.md](docs/DESIGN-REVIEW.md) explains the design decisions so far.

**Wording.** Use sentence case and plain words, and name things the way users see them ("Onboard effect", "layer", "macro", "step", "profile"). Buttons say what they do ("Delete profile", not "OK"). Errors say what happened and how to fix it.

**Safety.** Macros can run commands, so never run anything from a profile without the user turning that macro on. The local API must keep its Host check and token. If you find a security problem, please report it privately through [GitHub's security advisories](https://github.com/spa-raj/lumikey/security/advisories/new) rather than in a public issue.

## Key mappings

Each of the keyboard's LEDs has a slot number, and `SLOT_TO_KEY` in `lumikey/devices/sequencer.py` maps slots to key names from `lumikey/layout.py`. To check a slot:

```bash
lumikey identify 69          # lights only LED slot 69 for 3 seconds
```

If the wrong key lights up, fix the entry, run the tests and send a pull request with the slot, the key it should be, and your keyboard's region or layout (for example US ANSI or UK ISO).

## Protocol research

The best source is a USB capture of OMEN Gaming Hub talking to the keyboard on Windows:

1. Install [Wireshark](https://www.wireshark.org/) with USBPcap.
2. Start a capture on the USB root hub the keyboard is plugged into, and filter with `usb.idVendor == 0x03f0 && usb.idProduct == 0x1f41`, or by its device address.
3. Change **one** setting in Gaming Hub, for example brightness from 100% to 50%. Note the time.
4. Save the capture as `.pcapng` and attach it to an issue, saying exactly what you changed and when.

Packets go to interface 2, endpoint `0x04`, 64 bytes each. [docs/PROTOCOL.md](docs/PROTOCOL.md) lists what's known. The full step-by-step capture plan is in [issue #1](https://github.com/spa-raj/lumikey/issues/1).

On Linux, `tools/listen_scan.py` shows the scan codes sent with the macro key, `tools/listen_raw.py` shows raw reports arriving together with it, and `tools/listen_vendor.py` shows reports on the lighting interface. None of them log ordinary typing.

## Sending a change

1. Fork the repo and create a branch: `git checkout -b fix-iso-enter-key`.
2. Make your change, with tests.
3. Run the checks:
   ```bash
   python3 -m pyflakes lumikey tests tools
   python3 -m unittest discover -s tests
   ./packaging/deb/build.sh        # if you touched packaging/ or data/
   ```
4. Write a commit message that starts with a short summary line, then a blank line, then what changed and why.
5. Open a pull request and fill in the template. Add a screenshot (`tools/shot.py`) for UI changes.

CI runs the same checks on Python 3.10, 3.12 and 3.13.

## Releases

Maintainers release by bumping `__version__` in `lumikey/__init__.py`, adding a `<release>` entry to `data/io.github.spa_raj.Lumikey.metainfo.xml` and updating the version in `data/lumikey.1`. Then they push a tag:

```bash
git tag -a v0.3.0 -m "Lumikey 0.3.0" && git push origin v0.3.0
```

The Release workflow checks that the tag matches the version, runs the tests and lintian, builds the `.deb` and publishes a GitHub release.

## Code of conduct

Be kind and assume good intent. Critique ideas and code, not people. Harassment and personal attacks aren't welcome here, and maintainers may remove comments or contributors that cross that line.

## License

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
