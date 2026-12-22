#!/usr/bin/env bash
# Build dist/lumikey-<version>-1-any.pkg.tar.zst from this checkout instead of a
# downloaded release tarball (used by CI and the release workflow). Run on Arch.
set -euo pipefail
cd "$(dirname "$0")/../.."
VER=$(python3 -c 'import lumikey; print(lumikey.__version__)')
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
tar -czf "$WORK/lumikey-$VER.tar.gz" --exclude=./.git --exclude=./dist --exclude=./.vmtest-results --exclude=__pycache__ \
    --transform "s#^\.#lumikey-$VER#" .
cp packaging/arch/PKGBUILD packaging/arch/lumikey.install "$WORK/"
sed -i "s/^pkgver=.*/pkgver=$VER/" "$WORK/PKGBUILD"
if [ "$(id -u)" -eq 0 ]; then           # makepkg refuses to run as root
  id builder >/dev/null 2>&1 || useradd -m builder
  chown -R builder "$WORK"
  runuser -u builder -- bash -c "cd '$WORK' && makepkg --nodeps --skipchecksums --noconfirm"
else
  (cd "$WORK" && makepkg --nodeps --skipchecksums --noconfirm)
fi
mkdir -p dist
cp "$WORK"/lumikey-*.pkg.tar.zst dist/
ls dist/lumikey-*.pkg.tar.zst
