#!/bin/bash
# Runs inside each test VM as root (started by cloud-init). Writes results to /dev/ttyS1.
exec 3>/dev/ttyS1
r(){ echo "RESULT|$1|$2|$3" >&3; }
log(){ echo "LOG|$*" >&3; }
run(){ local id=$1; shift; local out rc
  out=$(timeout 1200 bash -c "$*" 2>&1); rc=$?
  printf '%s\n' "$out" | tail -n 30 | sed "s/^/OUT|$id|/" >&3
  if [ $rc -eq 0 ]; then r "$id" PASS ""; else r "$id" FAIL "exit $rc"; fi
  return $rc; }
export DEBIAN_FRONTEND=noninteractive
. /etc/os-release
log "os|$PRETTY_NAME"
log "kernel|$(uname -r)"
log "python|$(python3 -V 2>&1)"
log "systemd|$(systemctl --version | head -1)"
TAG=v0.4.1
run apt_update "apt-get update -q"
VM=${1:-}           # the test name, e.g. mint-22.3 (the hostname can't hold dots)
NEEDS_SETUP=${2:-}  # "needs-setup" when this test stands in for an Ubuntu-based distribution
if [ "$NEEDS_SETUP" = needs-setup ]; then
  # Without the distribution's own packages this would only be another Ubuntu test,
  # so stop here rather than report it as a pass.
  if ! curl -fsS -o /root/setup.sh "http://10.0.2.2:8765/$VM/setup.sh"; then
    r derivative_setup FAIL "setup script for $VM could not be downloaded; tests stopped"
    echo "ALLDONE" >&3; sync; poweroff; exit 1
  fi
  if ! run derivative_setup "set -o pipefail; bash /root/setup.sh 2>&1 | tail -n 25"; then
    r tests_stopped FAIL "distribution setup failed, so the remaining tests were not run"
    echo "ALLDONE" >&3; sync; poweroff; exit 1
  fi
  ( . /etc/os-release; log "os_after_setup|$PRETTY_NAME" )
fi
log "libadwaita_candidate|$(apt-cache policy gir1.2-adw-1 | awk '/Candidate/{print $2}')"
log "gtk4_candidate|$(apt-cache policy gir1.2-gtk-4.0 | awk '/Candidate/{print $2}')"
if curl -fsS -o /tmp/lumikey.deb http://10.0.2.2:8765/lumikey.deb 2>/dev/null; then
  r download_deb PASS "local build from the host"; log "deb|local build"
else
  run download_deb "curl -fsSL -o /tmp/lumikey.deb https://github.com/spa-raj/lumikey/releases/download/$TAG/lumikey_${TAG#v}_all.deb"; log "deb|release $TAG"
fi
useradd -m -s /bin/bash tester; loginctl enable-linger tester
TUID=$(id -u tester)
for i in $(seq 60); do [ -S /run/user/$TUID/bus ] && break; sleep 1; done
U(){ runuser -u tester -- env XDG_RUNTIME_DIR=/run/user/$TUID DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$TUID/bus HOME=/home/tester bash -c "cd ~; $*"; }
export -f U; export TUID

if run install_deb "apt-get install -y -q /tmp/lumikey.deb"; then
  run files "test -x /usr/bin/lumikey && test -f /usr/lib/udev/rules.d/70-lumikey.rules && test -f /usr/lib/systemd/user/lumikey.service && test -f /usr/share/applications/io.github.spa_raj.Lumikey.desktop && echo all files present"
  run cli_version "lumikey --version"
  run cli_list_keys "lumikey list-keys | head -5"
  if udevadm verify --help >/dev/null 2>&1; then run udev_rule "udevadm verify /usr/lib/udev/rules.d/70-lumikey.rules"; else r udev_rule SKIP "udevadm verify not in this systemd"; fi
  run unit_verify "systemd-analyze --user verify /usr/lib/systemd/user/lumikey.service 2>&1 | grep -v -i 'not found\|bus' ; true"
  if modprobe uinput 2>/dev/null && [ -e /dev/uinput ]; then r uinput PASS "/dev/uinput available"; else r uinput WARN "kernel module missing (cloud kernel), macros need it on real installs"; fi
  run service_start "U 'systemctl --user daemon-reload; systemctl --user enable --now lumikey.service'; sleep 20; U 'systemctl --user is-active lumikey.service'"
  run service_logs "U 'journalctl --user -u lumikey -n 15 --no-pager' ; true"
  run cli_status "U 'lumikey status'"
  run web_panel "U 'curl -fsS http://127.0.0.1:47271/ | grep -qi lumikey && echo browser panel served'"
  if PYTHONPATH=/usr/lib/lumikey python3 -c 'from lumikey import gui; raise SystemExit(0 if gui.available() else 1)' 2>/dev/null; then
    log "native_app|available"
  else
    log "native_app|not available (libadwaita missing or older than 1.5)"
    run ui_fallback "U 'BROWSER=echo lumikey ui' 2>&1 | tee /dev/stderr | grep -q http://127.0.0.1:"
  fi
  U 'systemctl --user stop lumikey.service'
  INSTALLED=1
else
  INSTALLED=0
fi

run deps_for_source "apt-get install -y -q --no-install-recommends git ca-certificates python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 xvfb xauth dbus-user-session"
if curl -fsS -o /tmp/lk-src.tgz http://10.0.2.2:8765/lk-src.tgz 2>/dev/null; then
  run clone "U 'mkdir lk && tar -xzf /tmp/lk-src.tgz -C lk && echo local source tree'"
else
  run clone "U 'git clone -q --depth 1 --branch $TAG https://github.com/spa-raj/lumikey lk'"
fi
run unit_tests "U 'cd lk && python3 -m unittest discover -s tests 2>&1 | tail -15'"
U 'cd lk && XDG_CONFIG_HOME=/tmp/lkcfg nohup python3 tools/dev_daemon.py >/tmp/devd.log 2>&1 &'
sleep 6
C="cd lk && export XDG_CONFIG_HOME=/tmp/lkcfg && python3 -m lumikey"
run sim_status "U '$C status'"
run sim_static "U '$C static ff0000'"
run sim_keys "U '$C keys wasd 00ff00'"
run sim_effect "U '$C effect wave --speed fast'"
run sim_brightness "U '$C brightness 40'"
run sim_profiles "U '$C profile'"
run sim_off "U '$C off'"
ADWV=$(dpkg-query -W -f='${Version}' gir1.2-adw-1 2>/dev/null)
if dpkg --compare-versions "${ADWV:-0}" lt 1.5; then
  r gui_screenshot SKIP "libadwaita ${ADWV:-missing} is older than 1.5, so the browser panel is used"
else
run gui_screenshot "U 'cd lk && export XDG_CONFIG_HOME=/tmp/lkcfg GSK_RENDERER=cairo && timeout 90 xvfb-run -a -s \"-screen 0 1280x900x24\" python3 tools/shot.py /tmp/shot.png lighting -1 1180 860 dark' && test -s /tmp/shot.png"
fi
if [ -s /tmp/shot.png ]; then base64 -w 0 /tmp/shot.png | fold -w 1000 | sed "s/^/PNG|/" >&3; echo >&3; fi
run sim_daemon_log "tail -n 10 /tmp/devd.log; true"
run build_deb "U 'cd lk && bash packaging/deb/build.sh >/dev/null && ls dist/'"
if [ $INSTALLED = 1 ]; then
  run purge "apt-get purge -y -q lumikey > /tmp/purge.log 2>&1; cat /tmp/purge.log | grep -i -e lumikey -e warning; ! grep -qi \"not empty\" /tmp/purge.log && ! test -e /usr/lib/lumikey && ! test -e /usr/bin/lumikey && ! test -e /usr/lib/udev/rules.d/70-lumikey.rules && echo removed cleanly, nothing left behind"
fi
for p in libadwaita-1-0 gir1.2-adw-1 libgtk-4-1 python3-gi systemd udev; do
  v=$(dpkg-query -W -f='${Version}' $p 2>/dev/null) || continue
  o=$(apt-cache policy $p | awk '/\*\*\*/{getline; print $2}' | sed 's#https\?://##')
  log "pkg_$p|$v (${o:-local})"
done
echo "ALLDONE" >&3
sync
poweroff
