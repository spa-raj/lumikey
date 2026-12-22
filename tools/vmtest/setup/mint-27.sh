#!/bin/bash
# Turns an Ubuntu cloud image into a stand-in for Linux Mint 27 (Adrien): adds its package
# repositories and pins them the way the distribution does, so Lumikey is tested
# against that distribution's own versions of the packages it replaces.
# [trusted=yes] skips signature checks; fine for a throwaway test VM only.
set -e
cat > /etc/apt/sources.list.d/derivative.list <<'LIST'
deb [trusted=yes] http://packages.linuxmint.com adrien main upstream import backport
LIST
cat > /etc/apt/preferences.d/derivative <<'PIN'
Package: *
Pin: origin packages.linuxmint.com
Pin-Priority: 700
PIN
apt-get update -q
apt-get -y -q --allow-downgrades -o Dpkg::Options::=--force-confold full-upgrade
