#!/bin/bash
# Turns a Debian 13 cloud image into a stand-in for Linux Mint Debian Edition 7
# (Gigi): adds Mint's LMDE repository, signed with Mint's key, and pins it the
# way LMDE does, so Lumikey is tested against LMDE's own versions of the packages
# it replaces (libadwaita). It then checks that the replacement really happened.
set -euo pipefail

key() {  # fingerprint keyring-file
  curl -fsSL "https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x$1" -o /tmp/key.asc
  got=$(gpg --show-keys --with-colons /tmp/key.asc | awk -F: '/^fpr/ && !n++ {print $10}')
  [ "$got" = "$1" ] || { echo "signing key mismatch: wanted $1, got ${got:-nothing}"; exit 1; }
  install -d -m 755 /etc/apt/keyrings
  gpg --dearmor < /tmp/key.asc > "$2"
}
from_repo() {  # package url-fragment
  local cand src
  cand=$(apt-cache policy "$1" | awk '/Candidate:/{print $2}')
  src=$(apt-cache policy "$1" | awk -v c="$cand" 'index($0, " " c " ") && !f {f=1; next} f && /:\/\// && !p++ {print}')
  case "$src" in
    *"$2"*) echo "check: $1 $cand comes from $2" ;;
    *) echo "check failed: $1 $cand comes from '${src:-nowhere}', not $2"; exit 1 ;;
  esac
}

command -v gpg >/dev/null || { apt-get update -q && apt-get install -y -q gpg; }
# Linux Mint Repository Signing Key; Mint serves its repository over plain HTTP,
# so the signature check is what protects these packages.
key 302F0738F465C1535761F965A6616109451BBBF2 /etc/apt/keyrings/linuxmint.gpg
echo "deb [signed-by=/etc/apt/keyrings/linuxmint.gpg] http://packages.linuxmint.com gigi main upstream import backport" \
  > /etc/apt/sources.list.d/derivative.list
cat > /etc/apt/preferences.d/derivative <<'PIN'
Package: *
Pin: origin packages.linuxmint.com
Pin-Priority: 700
PIN

apt-get update -q -o APT::Update::Error-Mode=any
apt-get -y -q --allow-downgrades -o Dpkg::Options::=--force-confold full-upgrade
from_repo libadwaita-1-0 packages.linuxmint.com
