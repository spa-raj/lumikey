#!/bin/bash
# Turns an Ubuntu cloud image into a stand-in for Zorin OS 18: adds its package
# repositories and pins them the way the distribution does, so Lumikey is tested
# against that distribution's own versions of the packages it replaces.
# [trusted=yes] skips signature checks; fine for a throwaway test VM only.
set -e
cat > /etc/apt/sources.list.d/derivative.list <<'LIST'
deb [trusted=yes] https://ppa.launchpadcontent.net/zorinos/stable/ubuntu noble main
deb [trusted=yes] https://ppa.launchpadcontent.net/zorinos/patches/ubuntu noble main
LIST
cat > /etc/apt/preferences.d/derivative <<'PIN'
Package: *
Pin: origin ppa.launchpadcontent.net
Pin-Priority: 700
PIN
apt-get update -q
apt-get -y -q --allow-downgrades -o Dpkg::Options::=--force-confold full-upgrade
