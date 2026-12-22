#!/usr/bin/env bash
# Install Lumikey for the current user from source. Only the udev rule needs sudo.
# On Ubuntu/Debian, the .deb from GitHub Releases is the easier option.
set -euo pipefail
cd "$(dirname "$0")"

if [ "$(id -u)" -eq 0 ]; then
  echo "Run this as your normal user (it asks for sudo only for the udev rule)." >&2
  exit 1
fi
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
python3 - <<'PY' || { echo "Python 3.10 or newer is required" >&2; exit 1; }
import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)
PY

APP="$HOME/.local/share/lumikey"
BIN="$HOME/.local/bin"
UNIT="$HOME/.config/systemd/user"
APPS="$HOME/.local/share/applications"

echo "==> Installing app files to $APP"
rm -rf "$APP/lumikey"
mkdir -p "$APP" "$BIN" "$UNIT" "$APPS"
cp -r lumikey "$APP/"
find "$APP" -name __pycache__ -prune -exec rm -rf {} +

cat > "$BIN/lumikey" <<SH
#!/bin/sh
PYTHONPATH="$APP\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -m lumikey "\$@"
SH
chmod +x "$BIN/lumikey"
install -m644 packaging/systemd/lumikey.service "$UNIT/lumikey.service"
install -m644 data/io.github.spa_raj.Lumikey.desktop "$APPS/io.github.spa_raj.Lumikey.desktop"
sed -i "s#^Exec=lumikey#Exec=$BIN/lumikey#" "$APPS/io.github.spa_raj.Lumikey.desktop"
install -Dm644 data/io.github.spa_raj.Lumikey.svg "$HOME/.local/share/icons/hicolor/scalable/apps/io.github.spa_raj.Lumikey.svg"
rm -f "$APPS/lumikey.desktop"

if [ "${LUMIKEY_SKIP_UDEV:-0}" != "1" ]; then
  echo "==> Installing udev rule (needs sudo)"
  sudo install -m644 packaging/udev/70-lumikey.rules /etc/udev/rules.d/70-lumikey.rules
  sudo modprobe uinput 2>/dev/null || true
  echo uinput | sudo tee /etc/modules-load.d/lumikey-uinput.conf >/dev/null
  sudo udevadm control --reload-rules
  sudo udevadm trigger --subsystem-match=hidraw --subsystem-match=input --subsystem-match=misc --action=change
fi

echo "==> Starting the service"
systemctl --user daemon-reload
systemctl --user enable lumikey.service >/dev/null
systemctl --user restart lumikey.service

case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: add $BIN to your PATH to use the 'lumikey' command.";; esac
echo
echo "Done. Open the app with:  lumikey ui   (or 'Lumikey' in your app menu)"
if ! python3 -c 'import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); from gi.repository import Adw; raise SystemExit(0 if (Adw.get_major_version(), Adw.get_minor_version()) >= (1, 5) else 1)' 2>/dev/null; then
  echo "GTK 4 / libadwaita 1.5 isn't available here, so the app opens in your web browser instead (same controls)."
fi
