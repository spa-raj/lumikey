#!/bin/bash
# Turns an Ubuntu 24.04 cloud image into a stand-in for KDE neon (User Edition):
# adds neon's repository, signed with neon's archive key, so Lumikey is tested
# against neon's own versions of the packages it replaces (base system packages,
# xdg-desktop-portal). It then checks that the replacement really happened.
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

# KDE neon archive signing key
key 444DABCF3667D0283F894EDDE6D4736255751E5D /etc/apt/keyrings/neon.gpg
# neon's archive has no command-not-found index (Ubuntu's cloud image asks for
# one from every source), so skip only that index for this source.
echo "deb [signed-by=/etc/apt/keyrings/neon.gpg target-=CNF] https://archive.neon.kde.org/user noble main" \
  > /etc/apt/sources.list.d/derivative.list
cat > /etc/apt/preferences.d/derivative <<'PIN'
Package: *
Pin: origin archive.neon.kde.org
Pin-Priority: 1001
PIN

apt-get update -q -o APT::Update::Error-Mode=any
apt-get -y -q --allow-downgrades -o Dpkg::Options::=--force-confold full-upgrade
from_repo base-files archive.neon.kde.org
from_repo xdg-desktop-portal archive.neon.kde.org
