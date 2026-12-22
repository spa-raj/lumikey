#!/usr/bin/env bash
# Build dist/lumikey_<version>_all.deb with plain dpkg-deb (no debhelper needed).
set -euo pipefail
cd "$(dirname "$0")/../.."
VERSION="${1:-$(python3 -c 'import lumikey; print(lumikey.__version__)')}"
# VARIANT=deb12 ./packaging/deb/build.sh builds for Debian 12, whose libadwaita (1.2)
# is too old for the GTK app: it depends on less and `lumikey ui` opens the browser panel.
VARIANT="${VARIANT:-}"
case "$VARIANT" in
  "")    DEPENDS="python3 (>= 3.10), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.5), systemd, udev"
         RECOMMENDS="pipewire-bin, gir1.2-gstreamer-1.0, gstreamer1.0-pipewire, gstreamer1.0-plugins-base, xdg-desktop-portal, xdg-utils" ;;
  deb12) VERSION="${VERSION}~deb12"
         DEPENDS="python3 (>= 3.10), python3-gi, systemd, udev, xdg-utils"
         RECOMMENDS="pipewire-bin, gir1.2-gstreamer-1.0, gstreamer1.0-pipewire, gstreamer1.0-plugins-base, xdg-desktop-portal" ;;
  *) echo "unknown VARIANT: $VARIANT (use deb12 or leave empty)" >&2; exit 2 ;;
esac
# GitHub release asset names can't keep "~", so the file uses "-" (the package version keeps "~").
FILE="lumikey_${VERSION/\~/-}_all.deb"
ROOT="$(mktemp -d)/lumikey_${VERSION}_all"
trap 'rm -rf "$(dirname "$ROOT")"' EXIT

install -d "$ROOT/DEBIAN" "$ROOT/usr/share/doc/lumikey"
packaging/install-tree.sh "$ROOT"

cat > "$ROOT/usr/share/doc/lumikey/copyright" <<COPY
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: lumikey
Source: https://github.com/spa-raj/lumikey

Files: *
Copyright: 2026 Sparsh Raj
License: MIT
$(sed -e 's/^$/./' -e 's/^/ /' LICENSE)
COPY
printf 'lumikey (%s) stable; urgency=medium\n\n  * Release %s.\n\n -- Sparsh Raj <sparsh.raj30@gmail.com>  %s\n' \
  "$VERSION" "$VERSION" "$(date -R)" | gzip -9n > "$ROOT/usr/share/doc/lumikey/changelog.gz"
chmod 644 "$ROOT/usr/share/doc/lumikey/"*

SIZE=$(du -sk --exclude=DEBIAN "$ROOT" | cut -f1)
cat > "$ROOT/DEBIAN/control" <<CTRL
Package: lumikey
Version: $VERSION
Architecture: all
Maintainer: Sparsh Raj <sparsh.raj30@gmail.com>
Installed-Size: $SIZE
Depends: $DEPENDS
Recommends: $RECOMMENDS
Section: utils
Priority: optional
Homepage: https://github.com/spa-raj/lumikey
Description: RGB lighting, effects and macros for the HP OMEN Sequencer
 Lumikey controls the lighting and P1-P5 macro keys of the HP OMEN Sequencer
 keyboard on Linux: onboard effects, per-key colours, layered effects, effects
 that react to typing, screen sync, a music visualizer, profiles and macros.
 It includes a GTK 4 app, a command line tool and a per-user service.
CTRL

cat > "$ROOT/DEBIAN/postinst" <<'POST'
#!/bin/sh
set -e
# Runs systemctl --user for one logged-in user. `-M user@` needs a user D-Bus
# socket that stock Debian doesn't always have, so fall back to runuser using
# the user's session bus or systemd's private socket.
user_ctl() {
  u=$1; shift
  systemctl --user -M "$u@" "$@" >/dev/null 2>&1 && return 0
  uid=$(id -u "$u" 2>/dev/null) || return 0
  if [ -S "/run/user/$uid/bus" ]; then
    runuser -u "$u" -- env XDG_RUNTIME_DIR="/run/user/$uid" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" \
      systemctl --user "$@" >/dev/null 2>&1 || true
  elif [ -S "/run/user/$uid/systemd/private" ]; then
    runuser -u "$u" -- env XDG_RUNTIME_DIR="/run/user/$uid" \
      systemctl --user "$@" >/dev/null 2>&1 || true
  fi
}
if [ "$1" = "configure" ]; then
  modprobe uinput 2>/dev/null || true
  if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
    udevadm trigger --action=change --subsystem-match=hidraw --subsystem-match=input --subsystem-match=misc || true
  fi
  systemctl --global enable lumikey.service >/dev/null 2>&1 || true
  # start on first install, try-restart on upgrade (so a deliberately stopped service stays stopped)
  if [ -z "$2" ]; then action=start; else action=try-restart; fi
  for u in $(loginctl list-users --no-legend 2>/dev/null | awk '{print $2}'); do
    user_ctl "$u" daemon-reload
    user_ctl "$u" "$action" lumikey.service
  done
fi
exit 0
POST
cat > "$ROOT/DEBIAN/prerm" <<'PRE'
#!/bin/sh
set -e
# Runs systemctl --user for one logged-in user. `-M user@` needs a user D-Bus
# socket that stock Debian doesn't always have, so fall back to runuser using
# the user's session bus or systemd's private socket.
user_ctl() {
  u=$1; shift
  systemctl --user -M "$u@" "$@" >/dev/null 2>&1 && return 0
  uid=$(id -u "$u" 2>/dev/null) || return 0
  if [ -S "/run/user/$uid/bus" ]; then
    runuser -u "$u" -- env XDG_RUNTIME_DIR="/run/user/$uid" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" \
      systemctl --user "$@" >/dev/null 2>&1 || true
  elif [ -S "/run/user/$uid/systemd/private" ]; then
    runuser -u "$u" -- env XDG_RUNTIME_DIR="/run/user/$uid" \
      systemctl --user "$@" >/dev/null 2>&1 || true
  fi
}
# Python writes __pycache__ folders under /usr/lib/lumikey at runtime. dpkg doesn't
# know about them, so remove them here or they block removal of the package folders.
find /usr/lib/lumikey -depth -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true
if [ "$1" = "remove" ]; then
  for u in $(loginctl list-users --no-legend 2>/dev/null | awk '{print $2}'); do
    user_ctl "$u" stop lumikey.service
  done
  systemctl --global disable lumikey.service >/dev/null 2>&1 || true
fi
exit 0
PRE
cat > "$ROOT/DEBIAN/postrm" <<'POSTRM'
#!/bin/sh
set -e
if [ "$1" = "remove" ] || [ "$1" = "purge" ]; then
  command -v udevadm >/dev/null 2>&1 && udevadm control --reload-rules || true
fi
exit 0
POSTRM
chmod 755 "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/prerm" "$ROOT/DEBIAN/postrm"
(cd "$ROOT" && find usr -type f -exec md5sum {} + > DEBIAN/md5sums)

mkdir -p dist
dpkg-deb --root-owner-group -Zxz --build "$ROOT" "dist/$FILE" >/dev/null
echo "dist/$FILE"
