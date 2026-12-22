#!/bin/bash
# Turns an Ubuntu cloud image into a stand-in for Zorin OS 18: adds its package
# repositories, signed with its own key, and pins them the way the distribution
# does, so Lumikey is tested against that distribution's own versions of the
# packages it replaces. It then checks that the replacement really happened.
set -euo pipefail

# Fetch a signing key by its full fingerprint over HTTPS and refuse anything else.
key() {  # fingerprint keyring-file
  curl -fsSL "https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x$1" -o /tmp/key.asc
  got=$(gpg --show-keys --with-colons /tmp/key.asc | awk -F: '/^fpr/ && !n++ {print $10}')
  [ "$got" = "$1" ] || { echo "signing key mismatch: wanted $1, got ${got:-nothing}"; exit 1; }
  install -d -m 755 /etc/apt/keyrings
  gpg --dearmor < /tmp/key.asc > "$2"
}

# Fail unless apt's chosen version of a package comes from the distribution's repository.
from_repo() {  # package url-fragment
  local cand src
  cand=$(apt-cache policy "$1" | awk '/Candidate:/{print $2}')
  src=$(apt-cache policy "$1" | awk -v c="$cand" 'index($0, " " c " ") && !f {f=1; next} f && /:\/\// && !p++ {print}')
  case "$src" in
    *"$2"*) echo "check: $1 $cand comes from $2" ;;
    *) echo "check failed: $1 $cand comes from '${src:-nowhere}', not $2"; exit 1 ;;
  esac
}

# Zorin OS PPA signing key (fingerprint from the Launchpad API).
key B2228B8CCA5C00A2C59D35E530FCF8F64F71B61C /etc/apt/keyrings/zorinos.gpg
cat > /etc/apt/sources.list.d/derivative.list <<'LIST'
deb [signed-by=/etc/apt/keyrings/zorinos.gpg] https://ppa.launchpadcontent.net/zorinos/stable/ubuntu noble main
deb [signed-by=/etc/apt/keyrings/zorinos.gpg] https://ppa.launchpadcontent.net/zorinos/patches/ubuntu noble main
LIST
cat > /etc/apt/preferences.d/derivative <<'PIN'
Package: *
Pin: origin ppa.launchpadcontent.net
Pin-Priority: 700
PIN

apt-get update -q -o APT::Update::Error-Mode=any
apt-get -y -q --allow-downgrades -o Dpkg::Options::=--force-confold full-upgrade
from_repo libadwaita-1-0 zorinos/patches
