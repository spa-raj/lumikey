#!/usr/bin/env bash
set -euo pipefail
systemctl --user disable --now lumikey.service 2>/dev/null || true
rm -f "$HOME/.config/systemd/user/lumikey.service" "$HOME/.local/bin/lumikey" \
      "$HOME/.local/share/applications/lumikey.desktop" \
      "$HOME/.local/share/applications/io.github.spa_raj.Lumikey.desktop" \
      "$HOME/.local/share/icons/hicolor/scalable/apps/io.github.spa_raj.Lumikey.svg"
rm -rf "$HOME/.local/share/lumikey"
systemctl --user daemon-reload
if [ -f /etc/udev/rules.d/70-lumikey.rules ]; then
  sudo rm -f /etc/udev/rules.d/70-lumikey.rules /etc/modules-load.d/lumikey-uinput.conf
  sudo udevadm control --reload-rules
fi
echo "Lumikey removed. Your profiles are kept in ~/.config/lumikey (delete it to remove them)."
