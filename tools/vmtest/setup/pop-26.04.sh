#!/bin/bash
# Turns an Ubuntu cloud image into a stand-in for Pop!_OS 26.04: adds Pop's release
# repository and pins it the way Pop!_OS does, so Lumikey is tested against Pop's
# own systemd, udev and settings packages.
# Trusted: yes skips signature checks; fine for a throwaway test VM only.
# The file name matters: pop-default-settings edits pop-os-release.sources when it installs.
set -e
cat > /etc/apt/sources.list.d/pop-os-release.sources <<'LIST'
X-Repolib-Name: Pop_OS Release Sources
Enabled: yes
Types: deb
URIs: http://apt.pop-os.org/release
Suites: resolute
Components: main
Trusted: yes
LIST
cat > /etc/apt/preferences.d/derivative <<'PIN'
Package: *
Pin: origin apt.pop-os.org
Pin-Priority: 1001
PIN
apt-get update -q
apt-get -y -q --allow-downgrades -o Dpkg::Options::=--force-confold full-upgrade
