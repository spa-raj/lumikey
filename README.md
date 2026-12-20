# Lumikey

RGB lighting, effects and macros for the **HP OMEN Sequencer** keyboard on Linux. It's an open-source replacement for OMEN Gaming Hub and OMEN Light Studio, which only run on Windows.

- All 9 **built-in keyboard effects** (wave, ripple, ghosting, starlight, raindrop, line streak, breathing, colour cycle) with the Galaxy / Volcano / Jungle / Ocean / custom themes, 3 speeds, wave directions and ripple sizes
- **Per-key colours** and **layered effects per zone**, like Light Studio: stack a wave on the letters, a breathing glow on WASD and ripples on top
- **Interactive effects** that react to typing, **screen sync** (ambient) and a **music visualizer**
- **Macros on P1–P5** (and the OMEN key): key combos, typed text, delays, commands and profile switching. You can record them and pick once, repeat-while-held or toggle.
- **Profiles** with import/export, global **brightness**
- Comes back on its own after **sleep, reboot or unplugging** the keyboard
- A **control panel** in your browser, a `lumikey` **CLI**, and a user **systemd service**
- Pure Python 3 standard library. You don't need pip or a compiler.

## Install

```bash
git clone https://github.com/spa-raj/lumikey.git
cd lumikey
./install.sh
```

The installer copies Lumikey to `~/.local/share/lumikey`, adds the `lumikey` command and an app-menu entry, and starts the `lumikey` user service. It asks for `sudo` only once, to add a udev rule that gives your desktop session access to the keyboard and to `/dev/uinput` (needed for macros). **Unplug and replug the keyboard** after the first install.

Then open the control panel:

```bash
lumikey ui          # or "Lumikey" in your app menu, or press the OMEN key
lumikey learn       # once: press P1..P5 and the OMEN key when asked
```

Remove it with `./uninstall.sh`. Your profiles stay in `~/.config/lumikey`.

**Requirements:** Linux with systemd, Python 3.9+, PipeWire (`pw-record`) for the music visualizer, and GStreamer + PyGObject + `xdg-desktop-portal` for screen sync. Ubuntu 22.04+ and Fedora have all of these by default.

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

The service (`python3 -m lumikey daemon`) owns the keyboard. It renders layers, reads key events from `/dev/input` for reactive effects and macros, plays macros through a virtual keyboard on `/dev/uinput`, and serves the control panel on `http://127.0.0.1:47271/`. That API only answers requests addressed to localhost that carry a random per-start token, so other websites can't drive it. When the system resumes from sleep (it watches `CLOCK_BOOTTIME`) or the keyboard is plugged back in, it re-sends your lighting.

### Security notes

The udev rule gives the **logged-in desktop user** (via `uaccess`) read access to this keyboard's input events and write access to `/dev/uinput`. That is what reactive effects and macros need, and it's the same access Steam and other input tools ask for. It also means programs running as you can read keys typed on this keyboard. If you don't want that, delete the second and third rules in `/etc/udev/rules.d/70-lumikey.rules`. Lighting will still work; reactive effects and macros won't.

## Troubleshooting

- **"No permission to write /dev/hidrawN"**: run `./install.sh`, then unplug and replug the keyboard.
- **Macros don't fire**: run `lumikey learn`, and check `lumikey status` for `/dev/uinput` errors.
- **Screen sync is dark**: the first time, a "share your screen" dialog appears. Pick your monitor. Logs: `journalctl --user -u lumikey -f`.
- **A key lights the wrong LED**: run `lumikey identify <slot>` and open an issue with the slot number and the key that lit up.

## Credits

The protocol was worked out by the authors of these projects, which Lumikey uses as references. No code is copied from them.

- [slysherz/lights-for-omen-sequencer](https://github.com/slysherz/lights-for-omen-sequencer): per-key colour packets and LED order
- [simrat39/sequencer_lighting_linux](https://github.com/simrat39/sequencer_lighting_linux): built-in animations, themes and speeds

Not affiliated with HP or OMEN.

## License

MIT
