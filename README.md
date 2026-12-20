# Lumikey

RGB lighting, effects and macros for the **HP OMEN Sequencer** keyboard on Linux. It's an open-source replacement for OMEN Gaming Hub and OMEN Light Studio, which only run on Windows.

- All 9 **built-in keyboard effects** (wave, ripple, ghosting, starlight, raindrop, line streak, breathing, colour cycle) with the Galaxy / Volcano / Jungle / Ocean / custom themes, 3 speeds, wave directions and ripple sizes
- **Per-key colours** and **layered effects per zone**, like Light Studio: stack a wave on the letters, a breathing glow on WASD and ripples on top
- **Interactive effects** that react to typing, **screen sync** (ambient) and a **music visualizer**
- **Macros on P1–P5** (and the OMEN key): key combos, typed text, delays, opening an app, running a command in your shell or in a terminal window, and profile switching. You can record them and pick once, repeat-while-held or toggle.
- **Profiles** with import/export, global **brightness**
- Comes back on its own after **sleep, reboot or unplugging** the keyboard
- A native **GTK 4 / libadwaita app** with a live, glowing preview of your keyboard, a `lumikey` **CLI**, and a per-user **systemd service**
- Pure Python and your system's GTK. You don't need pip or a compiler.

![Lumikey](docs/screenshot.png)

## Install

### Ubuntu and Debian (.deb)

Download `lumikey_<version>_all.deb` from the [latest release](https://github.com/spa-raj/lumikey/releases/latest) and install it:

```bash
sudo apt install ./lumikey_*_all.deb
```

It needs Ubuntu 24.04 or newer (or Debian 13), because it uses libadwaita 1.5+. The package installs the app, its menu entry and icon, the `lumikey` command, a udev rule that gives your desktop session access to the keyboard and to `/dev/uinput` (needed for macros), and a user service that starts when you log in. **Unplug and replug the keyboard** after the first install, then open **Lumikey** from your app menu, or press the OMEN key.

In the app, go to **Settings** and press **Learn** next to P1–P5 once, so macros know your keys.

Remove it with `sudo apt remove lumikey`. Your profiles stay in `~/.config/lumikey`.

### Other distributions (from source)

```bash
git clone https://github.com/spa-raj/lumikey.git
cd lumikey
./install.sh
```

This installs to `~/.local` and asks for `sudo` once, for the udev rule. Remove it with `./uninstall.sh`.

**Requirements:** systemd, Python 3.10+, GTK 4 and libadwaita 1.5+ with PyGObject for the app (`lumikey ui --web` opens a browser panel if you don't have them), PipeWire (`pw-record`) for the music visualizer, and GStreamer's PipeWire plugin + `xdg-desktop-portal` for screen sync.

### Why not a Snap?

Snap's sandbox can't open `/dev/hidraw` devices on regular desktop installs. The `hidraw` interface needs a slot that only Ubuntu Core gadget snaps provide. A store release would need *classic* confinement, which Canonical approves case by case. If that changes, a snap will follow.

## Command line

```bash
lumikey static red                       # whole keyboard one colour
lumikey keys all 200010 wasd ff0000 pkeys white   # per key / per group
lumikey effect wave --theme galaxy --direction left --speed fast
lumikey effect ripple --colors ff0000 00ffff --size big
lumikey off
lumikey brightness 40
lumikey profile                          # list
lumikey profile --use Gaming
lumikey profile --export Gaming > gaming.json
lumikey profile --import gaming.json --name "Gaming 2"
lumikey identify wasd 69                 # flash keys (or LED slot numbers)
lumikey ui                               # open the app (--web for the browser panel)
lumikey list-keys                        # key and group names
lumikey status
```

`static`, `keys` and `effect` save themselves as the **Quick** profile. If the service isn't running, they write straight to the keyboard instead.

## Built-in vs layered effects

| | Built-in (onboard) | Layers |
|---|---|---|
| Runs on | the keyboard's chip | your CPU (about 1% at 30 fps) |
| Effects | color cycle, starlight, breathing, ghosting, ripple, wave, line streak, raindrop | static, per-key, gradient, breathing, color cycle, wave, starlight, raindrop, reactive (interactive), ripple, line streak, music, screen sync |
| Zones | whole keyboard | any keys or groups, stacked |
| Themes | Galaxy*, Volcano, Jungle, Ocean, or 2–4 custom colours | any colours, plus rainbow/volcano/jungle/ocean/galaxy/omen palettes |

\* Galaxy only works with color cycle and wave, the same as on Windows.

## Feature parity with OMEN Gaming Hub / Light Studio

| Windows feature | Lumikey |
|---|---|
| Static colour, per-key colours, key groups | ✅ |
| Onboard animations, themes, speed, direction, size | ✅ all 9 |
| Light Studio layers per zone | ✅ |
| Interactive (reactive) effects | ✅ onboard and layered |
| Ambient / screen sync | ✅ through the screen-cast portal (asks once for permission) |
| Profiles | ✅ local JSON, import/export |
| P1–P5 macros (record, repeat modes) | ✅ |
| OMEN key opens the app | ✅ |
| Brightness | ✅ for per-key, layers and custom-colour onboard effects (preset themes play at full brightness) |
| Sync with other HP/Razer/Hue devices, HP account cloud sync | ❌ out of scope |

## How it works

The keyboard takes 64-byte HID reports on USB interface 2. Lumikey writes them to that interface's `/dev/hidraw` node. The kernel's own keyboard driver stays attached, so typing is never interrupted. The packet formats are in [docs/PROTOCOL.md](docs/PROTOCOL.md).

The service (`python3 -m lumikey daemon`) owns the keyboard. It renders layers, reads key events from `/dev/input` for reactive effects and macros, and plays macros through a virtual keyboard on `/dev/uinput`. The app and the CLI talk to it over a local API on `http://127.0.0.1:47271/`, which also serves a browser panel. That API only answers requests addressed to localhost that carry a random per-start token, so other websites can't drive it. When the system resumes from sleep (it watches `CLOCK_BOOTTIME`) or the keyboard is plugged back in, it re-sends your lighting.

### Security notes

The udev rule gives the **logged-in desktop user** (via `uaccess`) read access to this keyboard's input events and write access to `/dev/uinput`. That is what reactive effects and macros need, and it's the same access Steam and other input tools ask for. It also means programs running as you can read keys typed on this keyboard. If you don't want that, delete the second and third rules in `/etc/udev/rules.d/70-lumikey.rules`. Lighting will still work; reactive effects and macros won't.

## Troubleshooting

- **"No permission to write /dev/hidrawN"**: run `./install.sh`, then unplug and replug the keyboard.
- **Macros don't fire**: run `lumikey learn`, and check `lumikey status` for `/dev/uinput` errors.
- **Screen sync is dark**: the first time, a "share your screen" dialog appears. Pick your monitor. Logs: `journalctl --user -u lumikey -f`.
- **A key lights the wrong LED**: run `lumikey identify <slot>` and open an issue with the slot number and the key that lit up.

## Development

```bash
python3 -m unittest discover -s tests          # tests
XDG_CONFIG_HOME=/tmp/lk python3 tools/dev_daemon.py --port 47299   # service with a simulated keyboard
XDG_CONFIG_HOME=/tmp/lk python3 -m lumikey gui  # the app against it
./packaging/deb/build.sh                         # builds dist/lumikey_<version>_all.deb
```

Pushing a `v*` tag builds the .deb and attaches it to a GitHub release.

## Credits

The protocol was worked out by the authors of these projects, which Lumikey uses as references. No code is copied from them.

- [slysherz/lights-for-omen-sequencer](https://github.com/slysherz/lights-for-omen-sequencer): per-key colour packets and LED order
- [simrat39/sequencer_lighting_linux](https://github.com/simrat39/sequencer_lighting_linux): built-in animations, themes and speeds

Not affiliated with HP or OMEN.

## License

MIT
