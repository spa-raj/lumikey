#!/usr/bin/env bash
# Install Lumikey's files under DESTDIR with the standard system layout. Every
# package format uses this (the .deb, the Arch PKGBUILD and the RPM spec), so
# they all install the same files in the same places.
#   packaging/install-tree.sh DESTDIR
set -euo pipefail
DEST="${1:?usage: install-tree.sh DESTDIR}"
cd "$(dirname "$0")/.."
ID=io.github.spa_raj.Lumikey

install -d "$DEST/usr/bin" "$DEST/usr/lib/lumikey" \
  "$DEST/usr/lib/udev/rules.d" "$DEST/usr/lib/systemd/user" "$DEST/usr/lib/modules-load.d" \
  "$DEST/usr/share/applications" "$DEST/usr/share/icons/hicolor/scalable/apps" \
  "$DEST/usr/share/metainfo" "$DEST/usr/share/man/man1"

cp -r lumikey "$DEST/usr/lib/lumikey/"
find "$DEST/usr/lib/lumikey" -name __pycache__ -prune -exec rm -rf {} +
find "$DEST/usr/lib/lumikey" -type d -exec chmod 755 {} +
find "$DEST/usr/lib/lumikey" -type f -exec chmod 644 {} +

cat > "$DEST/usr/bin/lumikey" <<'SH'
#!/bin/sh
PYTHONPATH="/usr/lib/lumikey${PYTHONPATH:+:$PYTHONPATH}" exec /usr/bin/python3 -m lumikey "$@"
SH
chmod 755 "$DEST/usr/bin/lumikey"

install -m644 packaging/udev/70-lumikey.rules "$DEST/usr/lib/udev/rules.d/70-lumikey.rules"
echo uinput > "$DEST/usr/lib/modules-load.d/lumikey.conf"
chmod 644 "$DEST/usr/lib/modules-load.d/lumikey.conf"
sed -e 's#^Environment=PYTHONPATH=.*#Environment=PYTHONPATH=/usr/lib/lumikey#' \
    -e 's#^ExecStart=.*#ExecStart=/usr/bin/python3 -m lumikey daemon#' \
    packaging/systemd/lumikey.service > "$DEST/usr/lib/systemd/user/lumikey.service"
chmod 644 "$DEST/usr/lib/systemd/user/lumikey.service"
install -m644 "data/$ID.desktop" "$DEST/usr/share/applications/$ID.desktop"
install -m644 "data/$ID.svg" "$DEST/usr/share/icons/hicolor/scalable/apps/$ID.svg"
gzip -9n < data/lumikey.1 > "$DEST/usr/share/man/man1/lumikey.1.gz"
chmod 644 "$DEST/usr/share/man/man1/lumikey.1.gz"
install -m644 "data/$ID.metainfo.xml" "$DEST/usr/share/metainfo/$ID.metainfo.xml"
