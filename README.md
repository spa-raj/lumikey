# Lumikey

[![CI](https://github.com/spa-raj/lumikey/actions/workflows/ci.yml/badge.svg)](https://github.com/spa-raj/lumikey/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/spa-raj/lumikey)](https://github.com/spa-raj/lumikey/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

RGB lighting, effects and macros for the **HP OMEN Sequencer** keyboard on Linux. It's an open-source replacement for OMEN Gaming Hub and OMEN Light Studio, which only run on Windows.

[![A real HP OMEN Sequencer on Linux, with Lumikey changing its lighting effects as keys are typed](docs/keyboard.gif)](docs/keyboard.mp4)

*Lumikey running on a real OMEN Sequencer ([MP4 version](docs/keyboard.mp4)).*

[![Lumikey demo: switching between onboard effects, effect layers and macros, with the live keyboard preview changing colour](docs/demo.gif)](docs/demo.mp4)

*A tour of the app ([MP4 version](docs/demo.mp4)), recorded with a simulated keyboard.*

## Features

- **A native app** (GTK 4 + libadwaita) that follows your system's light/dark mode and accent colour, with a live preview of your keyboard you can click to choose or paint keys
- **All 9 onboard effects**: wave, ripple, ghosting, starlight, raindrop, line streak, breathing and colour cycle, with the Galaxy, Volcano, Jungle, Ocean or custom themes, 3 speeds, wave directions and ripple sizes
- **Layers per zone**, like Light Studio: stack a wave on the letters, a breathing glow on WASD and ripples on top
- **Per-key painting**, gradients, **effects that react to typing**, a **music visualizer** and **screen sync** (ambient lighting matching your screen through PipeWire and the ScreenCast portal)
- **Macros on P1–P5 and the OMEN key**: global defaults that work in every profile with optional per-profile overrides; key combinations, typed text, waits, opening/raising/maximizing an app (with an optional GNOME Wayland helper via Settings or `lumikey gnome-focus --install`, plus Hyprland, Sway and X11 support), running a command (in the background or in a terminal window), switching profiles and brightness. Record them from your typing, and play once, repeat while held or toggle.
- **Profiles** with import and export, and global **brightness**
- Lighting comes back by itself after **sleep, reboot or unplugging** the keyboard
- A `lumikey` **command line** tool for scripts and keybindings
- Typing is never interrupted: Lumikey talks to the lighting interface only

## Install

### Ubuntu and Debian

Download the latest `.deb` for your system from the [Releases page](https://github.com/spa-raj/lumikey/releases/latest) and install it:

| System | File | App |
|---|---|---|
| Ubuntu 24.04 or newer, Debian 13 or newer | `lumikey_<version>_all.deb` | GTK app |
| Linux Mint 22.3 and 27, LMDE 7, Pop!_OS 24.04 and 26.04, Zorin OS 18, elementary OS 8.1, KDE neon | `lumikey_<version>_all.deb` | GTK app |
| Debian 12 (bookworm) | `lumikey_<version>-deb12_all.deb` | browser panel* |

```bash
gh release download -R spa-raj/lumikey -p '*.deb' -D /tmp/lumikey
# Ubuntu 24.04+, Debian 13+, Mint, LMDE, Pop!_OS, Zorin, elementary, KDE neon:
sudo apt install $(ls /tmp/lumikey/lumikey_*_all.deb | grep -v deb12)
# Debian 12:
sudo apt install /tmp/lumikey/lumikey_*-deb12_all.deb
```

\*Debian 12 ships libadwaita 1.2, and the GTK app needs 1.5, so on Debian 12 **Lumikey** in the app menu opens the same controls in your browser instead. Lighting, effects, macros and the `lumikey` command work the same.

Each release is tested in fresh virtual machines of Ubuntu 24.04 and 26.04, Debian 12, 13 and sid, and stand-ins for Linux Mint, LMDE, Pop!_OS, Zorin OS, elementary OS and KDE neon: Ubuntu or Debian systems switched to each distribution's own packages, including Mint's and Zorin's patched libadwaita, Pop!_OS's own systemd and udev, and KDE neon's base system and desktop portal (see [`tools/vmtest`](tools/vmtest)). These tests have no desktop session, so the app menu entry, the OMEN key and screen sync haven't been checked on Cinnamon, COSMIC, Pantheon, Plasma or Zorin's desktop yet. If you use one of them, please [open an issue](https://github.com/spa-raj/lumikey/issues) to say whether those work.

Then:

1. **Unplug and replug the keyboard** (first install only), so the new device permissions apply.
2. Open **Lumikey** from your app menu, or press the OMEN key.

To update, install the newer `.deb` the same way. To remove it, run `sudo apt remove lumikey`. Your profiles stay in `~/.config/lumikey`.

### Arch Linux, Manjaro and EndeavourOS

Build the package from the repository and install it (an AUR package is planned):

```bash
git clone https://github.com/spa-raj/lumikey.git
cd lumikey
packaging/arch/build-from-checkout.sh
sudo pacman -U dist/lumikey-*.pkg.tar.zst
```

Or download `lumikey-<version>-1-any.pkg.tar.zst` from the [Releases page](https://github.com/spa-raj/lumikey/releases/latest) and run `sudo pacman -U lumikey-*.pkg.tar.zst`. Then unplug and replug the keyboard. Remove it with `sudo pacman -Rns lumikey`.

Tested in a fresh Arch Linux VM on every change: the package is built with `makepkg`, checked with `namcap`, installed, and run through the same tests as the other systems. Manjaro and EndeavourOS use Arch's packages, so the same package works there; they aren't tested separately.

### Fedora and openSUSE

Download the RPM for your system from the [Releases page](https://github.com/spa-raj/lumikey/releases/latest) (`lumikey-<version>-1.fcNN.noarch.rpm` for Fedora, `lumikey-<version>-1.suse.noarch.rpm` for openSUSE) and install it:

```bash
sudo dnf install ./lumikey-*.fc*.noarch.rpm                         # Fedora
sudo zypper install --allow-unsigned-rpm ./lumikey-*.suse.noarch.rpm   # openSUSE Tumbleweed
```

Or build it from the repository with `packaging/rpm/build-from-checkout.sh` (needs `rpm-build`). Then unplug and replug the keyboard. Remove it with `sudo dnf remove lumikey` or `sudo zypper remove lumikey`. A COPR / Open Build Service repository is planned.

Tested in fresh Fedora 45 and openSUSE Tumbleweed VMs on every change: the RPM is built with `rpmbuild` (which runs the unit tests), checked with `rpmlint`, installed, and run through the same tests as the other systems.

### Bazzite, Silverblue, Kinoite and other Fedora Atomic systems

These keep `/usr` read-only, so add the Fedora RPM as a layer with rpm-ostree, then restart:

```bash
rpm-ostree install ./lumikey-*.fc*.noarch.rpm
systemctl reboot
```

After the restart, turn the service on for every user (rpm-ostree can't do this step for the package), then log out and back in and unplug and replug the keyboard once:

```bash
sudo systemctl --global enable lumikey.service
```

Remove it with `sudo systemctl --global disable lumikey.service`, then `rpm-ostree uninstall lumikey`, and restart. If OpenRGB is running, it can also control this keyboard, so close it (or remove the keyboard from it) while you use Lumikey, or the two will overwrite each other's colours.

Tested on Fedora CoreOS 45, which uses the same rpm-ostree as Bazzite: the RPM is built in a Fedora container, layered, and run through the same tests as the other systems, and removal is checked in the next boot's deployment. It hasn't been tested on Bazzite itself yet.

### SteamOS (Steam Deck)

SteamOS keeps its system files read-only, so Lumikey installs into your home folder with `install.sh`. In Desktop Mode, open Konsole:

```bash
passwd                       # only if you've never set a password; install.sh needs sudo once
git clone https://github.com/spa-raj/lumikey.git
cd lumikey
./install.sh
```

The udev rule goes into `/etc`, which SteamOS keeps across updates. If the keyboard stops working after a SteamOS update, run `./install.sh` again. SteamOS doesn't ship GTK 4 with libadwaita, so **Lumikey** opens its controls in your web browser. Lighting, effects, macros and the `lumikey` command work the same. Remove it with `./uninstall.sh`.

Tested on a SteamOS stand-in on every change: an Arch Linux VM with `/usr` mounted read-only and no GTK, where `install.sh` installs, the service runs, the browser panel opens, `uninstall.sh` removes everything, and nothing under `/usr` is written. It hasn't been tested on a real Steam Deck yet.

### NixOS and Nix

On NixOS with flakes, add Lumikey as a flake input and enable its module. It installs Lumikey, its udev rule and the per-user service, and loads uinput for macros:

```nix
# flake.nix
{
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    lumikey.url = "github:spa-raj/lumikey";
  };

  outputs = { nixpkgs, lumikey, ... }: {
    nixosConfigurations.my-host = nixpkgs.lib.nixosSystem {
      system = "x86_64-linux";
      modules = [
        ./configuration.nix
        lumikey.nixosModules.default
        { programs.lumikey.enable = true; }
      ];
    };
  };
}
```

Without flakes, import `packaging/nix/module.nix` directly from a release tarball (replace `<version>` with the latest release tag):

```nix
# configuration.nix
{ ... }:
let
  lumikey = builtins.fetchTarball "https://github.com/spa-raj/lumikey/archive/refs/tags/v<version>.tar.gz";
in {
  imports = [ "${lumikey}/packaging/nix/module.nix" ];
  programs.lumikey.enable = true;
}
```

Then `sudo nixos-rebuild switch` and log out and back in. To build or run it with Nix on another distribution:

```bash
nix build github:spa-raj/lumikey
./result/bin/lumikey --version
```

Tested with Nix 2.31 and nixpkgs 26.11 in an Ubuntu VM: the build (which runs the unit tests), the module's settings, the CLI, the udev rule, the user service, the browser panel and the native app. A full NixOS install with a desktop hasn't been tested yet.

### Other distributions, from source

```bash
git clone https://github.com/spa-raj/lumikey.git
cd lumikey
./install.sh          # installs to ~/.local; asks for sudo once, for the udev rule
```

Remove it with `./uninstall.sh`.

**Requirements:** systemd, Python 3.10+, PyGObject with GTK 4 and libadwaita 1.5+ for the app. Without those, `lumikey ui --web` opens a browser panel instead. The music visualizer needs PipeWire (`pw-record`), and screen sync needs GStreamer's PipeWire plugin and `xdg-desktop-portal`.

### Why not a Snap?

Snap's sandbox can't open `/dev/hidraw` devices on regular desktop installs, because the `hidraw` interface needs a slot that only Ubuntu Core gadget snaps provide. A store release would need *classic* confinement, which Canonical approves case by case. A snap will follow if that changes.

## Using Lumikey

**Lighting** has two modes:

| | Onboard effect | Layers |
|---|---|---|
| Runs on | the keyboard's own chip, using no CPU | your computer (about 1% CPU at 30 fps) |
| Effects | colour cycle, starlight, breathing, ghosting, ripple, wave, line streak, raindrop | solid colour, paint keys, gradient, breathing, colour cycle, wave, starlight, raindrop, light on keypress, ripple, line streak, music visualizer, screen sync |
| Where | whole keyboard | any keys or groups, stacked |
| Colours | Galaxy\*, Volcano, Jungle, Ocean, or 2–4 custom colours | any colours, or the rainbow / volcano / jungle / ocean / galaxy / OMEN palettes |

\* Galaxy only works with colour cycle and wave, the same as on Windows.

In Layers mode, press **Add layer** and choose an effect. A new layer starts with no keys. Click keys on the keyboard preview (or drag across them), or pick groups such as WASD, Arrows or P1–P5. The top layer is drawn over the ones below it. With the preview focused, the arrow keys move between keys and Space selects one.

### Macros

P1–P5 and the OMEN key each get their own macro, per profile. All six send the same key (F24) to the computer, so Lumikey asks the keyboard which one was pressed. With no macro set, the OMEN key opens Lumikey. **Settings → Try it** shows the key Lumikey recognised.

On the Macros page, switch a key on, then add steps:

| Step | What it does |
|---|---|
| Key combination | Presses something like `ctrl+shift+t` |
| Type text | Types text, using the US layout |
| Single key | Taps, presses or releases one key |
| Wait | Pauses for a number of milliseconds |
| Open app | Opens any app from your app menu |
| Run command | Runs a command in your login shell, so pipes, `&&` and your `PATH` work. Turn on **In terminal** to see the output in a terminal window |
| Switch profile | Changes the lighting profile |
| Set brightness | Sets brightness, or changes it with `+10` / `-10` |

**Record** fills in steps from your typing, and **Test** plays the macro straight away.

## Command line

```bash
lumikey ui                                   # open the app (--web for the browser panel)
lumikey static red                           # whole keyboard one colour
lumikey keys all 200010 wasd ff0000 pkeys white
lumikey effect wave --theme galaxy --direction left --speed fast
lumikey effect ripple --colors ff0000 00ffff --size big
lumikey off
lumikey brightness 40
lumikey profile                              # list profiles
lumikey profile --use Gaming
lumikey profile --export Gaming > gaming.json
lumikey profile --import gaming.json --name "Gaming 2"
lumikey identify wasd 69                     # flash keys, groups or LED slot numbers
lumikey list-keys
lumikey status
```

`static`, `keys` and `effect` save their result as the **Quick** profile. If the service isn't running, they write straight to the keyboard instead. `man lumikey` has the details.

## Compared with OMEN Gaming Hub and Light Studio

| Windows feature | Lumikey |
|---|---|
| Static colour, per-key colours, key groups | ✅ |
| Onboard animations with themes, speed, direction and size | ✅ all 9 |
| Light Studio layers per zone | ✅ |
| Interactive (reactive) effects | ✅ onboard and layered |
| Ambient / screen sync | ✅ via xdg-desktop-portal ScreenCast + PipeWire |
| Profiles | ✅ local, with import and export |
| P1–P5 macros with recording and repeat modes | ✅ plus opening apps and running commands |
| OMEN key opens the app | ✅ |
| Brightness | ✅ for layers, per-key colours and custom-colour onboard effects. Preset themes play at full brightness because the keyboard's own brightness command isn't known yet |
| Lighting sync with other HP, Razer or Hue devices; HP account cloud sync | ❌ |

## How it works

The keyboard accepts 64-byte HID reports on USB interface 2. Lumikey writes them to that interface's `/dev/hidraw` node, while the kernel's keyboard driver stays attached to the typing interfaces. The packet formats are documented in [docs/PROTOCOL.md](docs/PROTOCOL.md).

A per-user service (`lumikey.service`) owns the keyboard. It renders layers, reads key events from `/dev/input` for reactive effects and macros, plays macros through a virtual keyboard on `/dev/uinput`, and starts apps and commands in their own systemd scopes. The app and the CLI talk to it through a local API on `127.0.0.1:47271`. That API only accepts requests addressed to localhost that carry a token created at each start, so websites can't drive it. When the computer wakes from sleep or the keyboard is plugged back in, the service sends your lighting again.

### Security notes

The udev rule (`/usr/lib/udev/rules.d/70-lumikey.rules`) lets the **logged-in desktop user** read this keyboard's key events and use `/dev/uinput`. Reactive effects and macros need this, and Steam and other input tools ask for the same access. It also means programs running as you can read what you type on this keyboard. To turn that off, copy the file to `/etc/udev/rules.d/` and delete its second and third rules. Lighting keeps working; reactive effects and macros stop.

**Only import profiles you trust.** A profile's macros can run commands as you when you press a P key. Open an imported profile's Macros page before you use its macro keys.

## Troubleshooting

| Problem | Fix |
|---|---|
| "No permission to write /dev/hidrawN" | Unplug and replug the keyboard after installing. Check that `/usr/lib/udev/rules.d/70-lumikey.rules` exists |
| The app says Lumikey isn't running | Press **Start Lumikey**, or run `systemctl --user restart lumikey` |
| Macros don't fire | Check **Settings → Try it** while pressing a macro key, and the Status section for `/dev/uinput` errors |
| Screen sync stays dark | Make sure `xdg-desktop-portal` and GStreamer's PipeWire plugin are installed (`lumikey status` shows any screen error); delete `~/.config/lumikey/screencast-token` to re-run the share prompt |
| A key lights the wrong LED | Run `lumikey identify <slot>` and [report it](https://github.com/spa-raj/lumikey/issues/new?template=key_mapping.yml) |
| Anything else | `lumikey status` and `journalctl --user -u lumikey -n 50` show what the service sees |

## Contributing

Bug reports, key-mapping fixes, protocol findings and code are all welcome. [CONTRIBUTING.md](CONTRIBUTING.md) explains how to run Lumikey against a simulated keyboard, how the code is organised and how to send a change.

## Credits

The protocol was first worked out by these projects, which Lumikey uses as references. No code is copied from them.

- [slysherz/lights-for-omen-sequencer](https://github.com/slysherz/lights-for-omen-sequencer): per-key colour packets and LED order
- [simrat39/sequencer_lighting_linux](https://github.com/simrat39/sequencer_lighting_linux): onboard animations, themes and speeds
- [RizwanNaasir/hp-sequenser](https://github.com/RizwanNaasir/hp-sequenser): how to ask the keyboard which macro key was pressed, and the reply format

Lumikey is not affiliated with HP or OMEN.

## License

[MIT](LICENSE)
