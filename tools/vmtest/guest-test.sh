#!/bin/bash
# Runs inside each test VM as root (started by cloud-init). Writes results to /dev/ttyS1.
#   guest-test.sh NAME [needs-setup]
# Works on Debian/Ubuntu (.deb), Arch (pacman), Fedora (dnf), openSUSE (zypper)
# and Fedora Atomic (rpm-ostree).
exec 3>/dev/ttyS1
r(){ echo "RESULT|$1|$2|$3" >&3; }
log(){ echo "LOG|$*" >&3; }
run(){ local id=$1; shift; local out rc
  out=$(timeout 1800 bash -o pipefail -c "$*" 2>&1); rc=$?
  printf '%s\n' "$out" | tail -n 30 | sed "s/^/OUT|$id|/" >&3
  if [ $rc -eq 0 ]; then r "$id" PASS ""; else r "$id" FAIL "exit $rc"; fi
  return $rc; }
finish(){ echo "ALLDONE" >&3; sync; poweroff; exit 0; }
export DEBIAN_FRONTEND=noninteractive
. /etc/os-release
case " $ID ${ID_LIKE:-} " in
  *" arch "*)                      FAM=arch ;;
  *" fedora "*|*" rhel "*)         FAM=fedora ;;
  *" suse "*|*" opensuse "*|*opensuse-*) FAM=suse ;;
  *)                               FAM=deb ;;
esac
[ -e /run/ostree-booted ] && FAM=ostree   # Fedora Atomic / CoreOS: rpm-ostree, read-only /usr
log "os|$PRETTY_NAME"
log "family|$FAM"
log "kernel|$(uname -r)"
log "python|$(python3 -V 2>&1)"
log "systemd|$(systemctl --version | head -1)"
TAG=v0.5.0
VM=${1:-}           # the test name, e.g. mint-22.3 (the hostname can't hold dots)
NEEDS_SETUP=${2:-}  # "needs-setup" when this test stands in for another distribution

# ---- package manager per family --------------------------------------------
case $FAM in
  deb)    PM_REFRESH="apt-get update -q"
          pm_install(){ apt-get install -y -q --no-install-recommends "$@"; }
          SRC_DEPS="git ca-certificates python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 xvfb xauth dbus-user-session" ;;
  arch)   PM_REFRESH="pacman -Syu --noconfirm --ignore linux"   # keep the running kernel so its modules (uinput) stay loadable
          pm_install(){ pacman -S --noconfirm --needed "$@"; }
          SRC_DEPS="git python-gobject gtk4 libadwaita xorg-server-xvfb xorg-xauth base-devel sudo" ;;
  fedora) PM_REFRESH="dnf -y -q makecache"
          pm_install(){ dnf -y -q install "$@"; }
          SRC_DEPS="git python3-gobject gtk4 libadwaita xorg-x11-server-Xvfb xorg-x11-xauth rpm-build rpmlint" ;;
  ostree) PM_REFRESH="rpm-ostree refresh-md"
          pm_install(){ rpm-ostree install -y --apply-live --idempotent "$@"; }
          SRC_DEPS="" ;;
  suse)   PM_REFRESH="zypper -n -q refresh"
          pm_install(){ zypper -n -q install --no-recommends "$@"; }
          SRC_DEPS="git python3-gobject python3-gobject-Gdk typelib-1_0-Gtk-4_0 typelib-1_0-Adw-1 xvfb-run xauth rpm-build rpmlint" ;;
esac
export -f pm_install
pkg_ver(){ case $FAM in deb) dpkg-query -W -f='${Version}' "$1" 2>/dev/null ;;
                         arch) pacman -Q "$1" 2>/dev/null | awk '{print $2}' ;;
                         *) rpm -q --qf '%{VERSION}-%{RELEASE}' "$1" 2>/dev/null ;; esac; }
run pm_refresh "$PM_REFRESH"

if [ "$NEEDS_SETUP" = needs-setup ]; then
  # Without the distribution's own packages this would only test the base image,
  # so stop here rather than report it as a pass.
  if ! curl -fsS -o /root/setup.sh "http://10.0.2.2:8765/$VM/setup.sh"; then
    r derivative_setup FAIL "setup script for $VM could not be downloaded; tests stopped"
    finish
  fi
  if ! run derivative_setup "set -o pipefail; bash /root/setup.sh 2>&1 | tail -n 25"; then
    r tests_stopped FAIL "distribution setup failed, so the remaining tests were not run"
    finish
  fi
  ( . /etc/os-release; log "os_after_setup|$PRETTY_NAME" )
fi

useradd -m -s /bin/bash tester; loginctl enable-linger tester
TUID=$(id -u tester)
for i in $(seq 60); do [ -S /run/user/$TUID/bus ] && break; sleep 1; done
U(){ runuser -u tester -- env XDG_RUNTIME_DIR=/run/user/$TUID DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$TUID/bus HOME=/home/tester bash -o pipefail -c "cd ~; $*"; }
export -f U; export TUID FAM TAG
# Checks a udev rules file: `udevadm verify` where systemd has it (255+), otherwise
# makes udev parse every rule (udevadm test) and fails on any complaint about this file.
check_rule(){
  if udevadm verify --help >/dev/null 2>&1; then udevadm verify "$1"; return; fi
  local out; out=$(udevadm test --action=add /sys/class/mem/null 2>&1)
  printf '%s\n' "$out" | grep -i "$(basename "$1")" || { echo "udev did not read $1"; return 1; }
  ! printf '%s\n' "$out" | grep -iE "$(basename "$1").*(invalid|error|unknown|fail|ignor)"
}
export -f check_rule

get_source(){
  if curl -fsS -o /tmp/lk-src.tgz http://10.0.2.2:8765/lk-src.tgz 2>/dev/null; then
    run clone "U 'mkdir lk && tar -xzf /tmp/lk-src.tgz -C lk && echo local source tree'"
  else
    run clone "U 'git clone -q --depth 1 --branch $TAG https://github.com/spa-raj/lumikey lk'"
  fi
  VER=$(cd /home/tester/lk && python3 -c 'import lumikey; print(lumikey.__version__)' 2>/dev/null)
  log "source_version|$VER"
}

# ---- SteamOS stand-in -----------------------------------------------------------
# Arch with /usr mounted read-only (like SteamOS) and no GTK or libadwaita (the
# Steam Deck's desktop doesn't ship them), installed into the home folder with
# install.sh, which is how SteamOS users install it.
if [ "$VM" = steamos-sim ]; then
  run deps_for_source "pm_install git sudo"
  echo 'tester ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/tester
  get_source
  run readonly_usr "mount --bind /usr /usr && mount -o remount,bind,ro /usr && ! touch /usr/.lumikey-write-test 2>/dev/null && echo /usr is read-only, like SteamOS"
  run install_script "U 'cd lk && ./install.sh 2>&1 | tail -n 12'"
  run files "U 'test -x ~/.local/bin/lumikey && test -f ~/.config/systemd/user/lumikey.service && test -f ~/.local/share/applications/io.github.spa_raj.Lumikey.desktop' && test -f /etc/udev/rules.d/70-lumikey.rules && test -f /etc/modules-load.d/lumikey-uinput.conf && echo installed in the home folder and /etc"
  run cli_version "U '~/.local/bin/lumikey --version'"
  run cli_list_keys "U '~/.local/bin/lumikey list-keys > /tmp/keys.txt && head -5 /tmp/keys.txt'"
  run udev_rule "check_rule /etc/udev/rules.d/70-lumikey.rules"
  if modprobe uinput 2>/dev/null && [ -e /dev/uinput ]; then r uinput PASS "/dev/uinput available"; else r uinput WARN "kernel module missing (cloud kernel), macros need it on real installs"; fi
  run service_start "sleep 15; U 'systemctl --user is-active lumikey.service'"
  run service_logs "U 'journalctl --user -u lumikey -n 15 --no-pager' ; true"
  run cli_status "U '~/.local/bin/lumikey status'"
  run web_panel "U 'curl -fsS -o /tmp/panel.html http://127.0.0.1:47271/ && grep -qi lumikey /tmp/panel.html && echo browser panel served'"
  run ui_fallback "U 'BROWSER=echo ~/.local/bin/lumikey ui' > /tmp/ui.txt 2>&1; cat /tmp/ui.txt; grep -q http://127.0.0.1: /tmp/ui.txt"
  run unit_tests "U 'cd lk && python3 -m unittest discover -s tests 2>&1 | tail -15'"
  run uninstall_script "U 'cd lk && ./uninstall.sh 2>&1 | tail -n 5' && ! test -e /home/tester/.local/share/lumikey && ! test -e /home/tester/.local/bin/lumikey && ! test -e /etc/udev/rules.d/70-lumikey.rules && ! test -e /etc/modules-load.d/lumikey-uinput.conf && echo removed cleanly, nothing left behind"
  run usr_still_readonly "! touch /usr/.lumikey-write-test 2>/dev/null && echo /usr was never written to"
  finish
fi

# ---- Nix flake ------------------------------------------------------------------
# Ubuntu with the official Nix installer (multi-user). Builds packaging/nix (whose
# installCheck runs the CLI and unit tests inside the Nix sandbox), runs
# evaluates the NixOS module, checks what the module
# sets, then runs the Nix-built service and native app.
if [ "$VM" = nix-flake ]; then
  NIXENV=". /nix/var/nix/profiles/default/etc/profile.d/nix-daemon.sh"
  N(){ U "set -o pipefail; $NIXENV; $*"; }; export -f N; export NIXENV
  run deps_for_source "pm_install curl xz-utils ca-certificates git xvfb xauth imagemagick dbus-user-session"
  get_source
  run install_nix "set -o pipefail; curl -fsSL https://releases.nixos.org/nix/nix-2.31.2/install -o /tmp/nix-install && HOME=/root sh /tmp/nix-install --daemon --yes 2>&1 | tail -n 5 && printf 'experimental-features = nix-command flakes\n' >> /etc/nix/nix.conf && systemctl restart nix-daemon && $NIXENV && nix --version"
  log "nix|$(N 'nix --version' 2>&1)"
  NIXPKGS=https://github.com/NixOS/nixpkgs/archive/1fbe61b5b2777efca71359c92e61e1a638760997.tar.gz   # nixos-26.11, 22 Dec 2026
  export NIXPKGS
  run nix_build "N 'nix-build -I nixpkgs=$NIXPKGS -E \"(import <nixpkgs> { }).callPackage \$HOME/lk/packaging/nix/package.nix { }\" -o ~/result 2>&1 | tail -n 25'"
  OUT=$(readlink -f /home/tester/result)
  log "nix_out|$OUT"
  run module_eval "N 'nix-build -I nixpkgs=$NIXPKGS ~/lk/packaging/nix/module-check.nix --no-out-link' > /tmp/mod && cat \$(tail -n 1 /tmp/mod) && python3 - \$(tail -n 1 /tmp/mod) <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
assert d['inSystemPackages'], 'package not in environment.systemPackages'
assert d['inUdevPackages'], 'package not in services.udev.packages'
assert d['inSystemdPackages'], 'package not in systemd.packages'
assert 'default.target' in d['userServiceWantedBy'], 'user service not started at login'
assert 'uinput' in d['kernelModules'], 'uinput not loaded'
print()
print('module sets all five')
PY"
  if [ -f /home/tester/lk/flake.nix ]; then
    run nix_flake_check "N 'nix flake check -L path:\$HOME/lk 2>&1 | tail -n 15'"
  else
    r nix_flake_check SKIP "flake.nix is not in this source tree yet"
  fi
  run files "test -x $OUT/bin/lumikey && test -f $OUT/lib/udev/rules.d/70-lumikey.rules && test -f $OUT/lib/modules-load.d/lumikey.conf && test -f $OUT/lib/systemd/user/lumikey.service && test -f $OUT/share/applications/io.github.spa_raj.Lumikey.desktop && test -f $OUT/share/icons/hicolor/scalable/apps/io.github.spa_raj.Lumikey.svg && test -f $OUT/share/man/man1/lumikey.1.gz && ! grep -rn '/usr/' $OUT/lib/systemd/user/lumikey.service && echo all files in the store path, no /usr paths in the service"
  run cli_version "N 'nix-env -i $OUT 2>&1 | tail -n 3; lumikey --version'"
  run cli_list_keys "N 'lumikey list-keys > /tmp/keys.txt && head -5 /tmp/keys.txt'"
  run udev_rule "udevadm verify $OUT/lib/udev/rules.d/70-lumikey.rules"
  run unit_file "U 'systemd-analyze --user verify $OUT/lib/systemd/user/lumikey.service'"
  if modprobe uinput 2>/dev/null && [ -e /dev/uinput ]; then r uinput PASS "/dev/uinput available"; else r uinput WARN "kernel module missing (cloud kernel), macros need it on real installs"; fi
  run service_start "U 'systemctl --user link $OUT/lib/systemd/user/lumikey.service && systemctl --user start lumikey.service' && sleep 10 && U 'systemctl --user is-active lumikey.service'"
  run service_logs "U 'journalctl --user -u lumikey -n 15 --no-pager' ; true"
  run cli_status "N 'lumikey status'"
  run web_panel "U 'curl -fsS -o /tmp/panel.html http://127.0.0.1:47271/ && grep -qi lumikey /tmp/panel.html && echo browser panel served'"
  cat > /tmp/ui-test.sh <<UI
#!/bin/bash
# Opens the Nix-built native app on a virtual screen, photographs it after 20 s,
# and passes if the app is still running and printed no Python traceback.
export GSK_RENDERER=cairo
$OUT/bin/lumikey ui > /tmp/ui.log 2>&1 &
sleep 20
import -window root /tmp/shot.png
if pgrep -u tester -f "lumikey ui" > /dev/null; then echo "app still running after 20 s"; ok=0; else echo "app exited"; ok=1; fi
kill %1 2>/dev/null
cat /tmp/ui.log
grep -q Traceback /tmp/ui.log && ok=1
exit \$ok
UI
  chmod 755 /tmp/ui-test.sh
  run native_app "U 'timeout 120 xvfb-run -a -s \"-screen 0 1280x900x24\" /tmp/ui-test.sh' && test -s /tmp/shot.png"
  if [ -s /tmp/shot.png ]; then base64 -w 0 /tmp/shot.png | fold -w 1000 | sed "s/^/PNG|/" >&3; echo >&3; fi
  run unit_tests "N 'nix log $OUT' 2>&1 | sed 's/\x1b\[[0-9;]*m//g' > /tmp/nixlog.txt; grep -aE 'Ran [0-9]+ tests|OK|FAILED' /tmp/nixlog.txt | cat -v; ! grep -aq FAILED /tmp/nixlog.txt && grep -aqE 'Ran [0-9]+ tests' /tmp/nixlog.txt && grep -aqE '(^|[^A-Za-z])OK([^A-Za-z]|$)' /tmp/nixlog.txt"
  run removal "U 'systemctl --user stop lumikey.service; systemctl --user disable lumikey.service' && N 'nix-env -e lumikey 2>&1 | tail -n 2; ! command -v lumikey' && ! test -e /home/tester/.config/systemd/user/lumikey.service && echo removed from the profile and the user service"
  finish
fi


# ---- Fedora Atomic stand-in (Bazzite, Silverblue, Kinoite) ----------------------
# Fedora CoreOS: an rpm-ostree system with a read-only /usr, like Bazzite. The RPM
# is built in a Fedora container with podman (as Bazzite users would with
# distrobox), then layered with rpm-ostree, which runs the package's scriptlets
# its own way. Removal is checked in the new deployment rpm-ostree prepares.
if [ "$VM" = fedora-atomic ]; then
  log "ostree|$(rpm-ostree --version | awk '/Version/{print $2}' | tr -d "'")"
  get_source
  run build_pkg "set -o pipefail; podman run --rm -v /home/tester/lk:/src:Z registry.fedoraproject.org/fedora:45 bash -c 'dnf -y -q install rpm-build python3 python3-gobject gtk4 libadwaita tar gzip >/dev/null && cd /src && RPM_DIST=.fc45 packaging/rpm/build-from-checkout.sh' 2>&1 | tail -n 15"
  RPM=$(ls /home/tester/lk/dist/lumikey-*.noarch.rpm 2>/dev/null | head -1)
  log "rpm|$(basename "${RPM:-none}")"
  run install_pkg "set -o pipefail; rpm-ostree install -y --apply-live $RPM 2>&1 | tail -n 15"
  log "pkg_libadwaita|$(rpm -q --qf '%{VERSION}' libadwaita 2>/dev/null)"
  log "pkg_gtk4|$(rpm -q --qf '%{VERSION}' gtk4 2>/dev/null)"
  run files "test -x /usr/bin/lumikey && test -d /usr/lib/lumikey/lumikey && test -f /usr/lib/udev/rules.d/70-lumikey.rules && test -f /usr/lib/modules-load.d/lumikey.conf && test -f /usr/lib/systemd/user/lumikey.service && test -f /usr/share/applications/io.github.spa_raj.Lumikey.desktop && echo files in place"
  run usr_readonly "! touch /usr/.lumikey-write-test 2>/dev/null && echo /usr is read-only"
  run cli_version "lumikey --version"
  run cli_list_keys "lumikey list-keys > /tmp/keys.txt && head -5 /tmp/keys.txt"
  run udev_rule "udevadm verify /usr/lib/udev/rules.d/70-lumikey.rules"
  run unit_file "U 'systemd-analyze --user verify /usr/lib/systemd/user/lumikey.service'"
  # rpm-ostree runs the package's %post in a sandbox while it builds the next
  # deployment, where `systemctl --global enable` has no effect (checked here and
  # logged). The README tells Atomic users to run it themselves; test that command.
  ostree admin status 2>&1 | sed "s/^/OUT|ostree_status|/" >&3
  PEND=$(ostree admin status 2>/dev/null | awk '/\((staged|pending)\)/{print $2; exit}')
  D=/ostree/deploy/fedora-coreos/deploy/$PEND
  log "pending_deployment|$PEND"
  log "scriptlet_enabled_service|$( { test -L $D/usr/etc/systemd/user/default.target.wants/lumikey.service || test -L $D/etc/systemd/user/default.target.wants/lumikey.service || test -L /etc/systemd/user/default.target.wants/lumikey.service; } && echo yes || echo no)"
  run service_enabled_globally "systemctl --global enable lumikey.service && test -L /etc/systemd/user/default.target.wants/lumikey.service && echo enabled for all users with the command in the README"
  if modprobe uinput 2>/dev/null && [ -e /dev/uinput ]; then r uinput PASS "/dev/uinput available"; else r uinput WARN "kernel module missing (cloud kernel), macros need it on real installs"; fi
  # The service starts at login for every user; the tester's session started
  # before the package was layered, so start it once by hand.
  run service_start "U 'systemctl --user daemon-reload && systemctl --user start lumikey.service' && sleep 10 && U 'systemctl --user is-active lumikey.service'"
  run service_logs "U 'journalctl --user -u lumikey -n 15 --no-pager' ; true"
  run cli_status "U 'lumikey status'"
  run web_panel "U 'curl -fsS -o /tmp/panel.html http://127.0.0.1:47271/ && grep -qi lumikey /tmp/panel.html && echo browser panel served'"
  U 'systemctl --user stop lumikey.service'
  run gui_deps "set -o pipefail; rpm-ostree install -y --apply-live --idempotent xorg-x11-server-Xvfb xorg-x11-xauth 2>&1 | tail -n 5"
  U 'cd lk && XDG_CONFIG_HOME=/tmp/lkcfg nohup python3 tools/dev_daemon.py >/tmp/devd.log 2>&1 &'
  sleep 6
  run gui_screenshot "U 'cd lk && export XDG_CONFIG_HOME=/tmp/lkcfg GSK_RENDERER=cairo && timeout 90 xvfb-run -a -s \"-screen 0 1280x900x24\" python3 tools/shot.py /tmp/shot.png lighting -1 1180 860 dark' && test -s /tmp/shot.png"
  if [ -s /tmp/shot.png ]; then base64 -w 0 /tmp/shot.png | fold -w 1000 | sed "s/^/PNG|/" >&3; echo >&3; fi
  pkill -f tools/dev_daemon.py 2>/dev/null || true
  run unit_tests "U 'cd lk && python3 -m unittest discover -s tests 2>&1 | tail -15'"
  run uninstall_pkg "set -o pipefail; systemctl --global disable lumikey.service && rpm-ostree uninstall -y lumikey 2>&1 | tail -n 10"
  # The removal takes effect in the next deployment; check that one.
  ostree admin status 2>&1 | sed "s/^/OUT|ostree_status|/" >&3
  NEXT=$(ostree admin status 2>/dev/null | awk '/\((staged|pending)\)/{print $2; exit}')
  DEP=/ostree/deploy/fedora-coreos/deploy/$NEXT
  log "next_deployment|$NEXT"
  run removed_in_next_deployment "test -n '$NEXT' && test -d $DEP && ! test -e $DEP/usr/bin/lumikey && ! test -e $DEP/usr/lib/lumikey && ! test -e $DEP/usr/lib/udev/rules.d/70-lumikey.rules && ! test -e $DEP/usr/lib/systemd/user/lumikey.service && ! test -e $DEP/etc/systemd/user/default.target.wants/lumikey.service && ! test -e $DEP/usr/etc/systemd/user/default.target.wants/lumikey.service && echo next boot has no Lumikey files, and no service link in /etc"
  finish
fi


# ---- get the package ------------------------------------------------------------
# Debian family: the released .deb (or a local build). Others: build the package
# from source with the distribution's own tools, which tests the packaging too.
PKGFILE=
case $FAM in
  deb)
    log "libadwaita_candidate|$(apt-cache policy gir1.2-adw-1 | awk '/Candidate/{print $2}')"
    log "gtk4_candidate|$(apt-cache policy gir1.2-gtk-4.0 | awk '/Candidate/{print $2}')"
    # Debian 12's libadwaita is too old for the app, so it gets its own build.
    DEBNAME=lumikey.deb; RELNAME=lumikey_${TAG#v}_all.deb
    if [ "$ID" = debian ] && [ "${VERSION_ID:-}" = 12 ]; then DEBNAME=lumikey-deb12.deb; RELNAME=lumikey_${TAG#v}-deb12_all.deb; fi
    if curl -fsS -o /tmp/lumikey.deb http://10.0.2.2:8765/$DEBNAME 2>/dev/null; then
      r download_deb PASS "local build from the host ($DEBNAME)"; log "deb|local build $DEBNAME"
    else
      run download_deb "curl -fsSL -o /tmp/lumikey.deb https://github.com/spa-raj/lumikey/releases/download/$TAG/$RELNAME"; log "deb|release $TAG $RELNAME"
    fi
    PKGFILE=/tmp/lumikey.deb ;;
  arch)
    run deps_for_source "pm_install $SRC_DEPS"
    echo 'tester ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/tester
    get_source
    # makepkg runs as a normal user; it builds from a release-style tarball of the source.
    run build_pkg "U 'set -eo pipefail; rm -rf pkg && mkdir pkg && cp lk/packaging/arch/PKGBUILD lk/packaging/arch/lumikey.install pkg/ && tar -czf pkg/lumikey-$VER.tar.gz --transform s#^lk#lumikey-$VER# lk && cd pkg && sed -i s/^pkgver=.*/pkgver=$VER/ PKGBUILD && makepkg --nodeps --skipchecksums --noconfirm 2>&1 | tail -n 15 && ls *.pkg.tar.*'"
    PKGFILE=$(ls /home/tester/pkg/lumikey-*.pkg.tar.* 2>/dev/null | head -1)
    if [ -n "$PKGFILE" ]; then
      if pm_install namcap >/dev/null 2>&1; then
        # namcap exits 0 for warnings; an error line ("E:") fails the check.
        run namcap_lint "set -o pipefail; namcap $PKGFILE /home/tester/pkg/PKGBUILD | tee /tmp/namcap.txt; ! grep -q ' E: ' /tmp/namcap.txt"
      else r namcap_lint SKIP "namcap could not be installed"; fi
    fi ;;
  fedora|suse)
    run deps_for_source "pm_install $SRC_DEPS"
    get_source
    run build_pkg "U 'set -eo pipefail; mkdir -p rpmbuild/SOURCES && tar -czf rpmbuild/SOURCES/lumikey-$VER.tar.gz --transform s#^lk#lumikey-$VER# lk && rpmbuild -bb --define \"_topdir \$HOME/rpmbuild\" --define \"lk_version $VER\" lk/packaging/rpm/lumikey.spec 2>&1 | tail -n 15 && ls rpmbuild/RPMS/noarch/'"
    PKGFILE=$(ls /home/tester/rpmbuild/RPMS/noarch/lumikey-*.rpm 2>/dev/null | head -1)
    if [ -n "$PKGFILE" ]; then
      # rpmlint's exit code depends on the distribution's badness threshold, so also
      # require "0 errors" in its summary.
      if command -v rpmlint >/dev/null; then run rpmlint_check "set -o pipefail; rpmlint $PKGFILE | tee /tmp/rpmlint.txt; grep -q ' 0 errors' /tmp/rpmlint.txt"
      else r rpmlint_check SKIP "rpmlint is not installed"; fi
    fi ;;
esac

case $FAM in
  deb)    INSTALL_CMD="apt-get install -y -q $PKGFILE";      INSTALL_ID=install_deb ;;
  arch)   INSTALL_CMD="pacman -U --noconfirm $PKGFILE";      INSTALL_ID=install_pkg ;;
  fedora) INSTALL_CMD="dnf -y install $PKGFILE";             INSTALL_ID=install_pkg ;;
  suse)   INSTALL_CMD="zypper -n install --allow-unsigned-rpm $PKGFILE"; INSTALL_ID=install_pkg ;;
esac

if [ -n "$PKGFILE" ] && [ -s "$PKGFILE" ] && run $INSTALL_ID "$INSTALL_CMD"; then
  run files "test -x /usr/bin/lumikey && test -f /usr/lib/udev/rules.d/70-lumikey.rules && test -f /usr/lib/systemd/user/lumikey.service && test -f /usr/share/applications/io.github.spa_raj.Lumikey.desktop && test -f /usr/lib/modules-load.d/lumikey.conf && echo all files present"
  run cli_version "lumikey --version"
  run cli_list_keys "lumikey list-keys > /tmp/keys.txt && head -5 /tmp/keys.txt"
  run udev_rule "check_rule /usr/lib/udev/rules.d/70-lumikey.rules"
  run unit_verify "systemd-analyze --user verify /usr/lib/systemd/user/lumikey.service 2>&1 | grep -v -i 'not found\|bus' ; true"
  run service_enabled_globally "test -L /etc/systemd/user/default.target.wants/lumikey.service && echo enabled for all users by the package"
  if ! modprobe uinput 2>/dev/null && [ $FAM = suse ]; then
    # openSUSE's minimal VM image uses kernel-default-base, which leaves uinput out;
    # desktop installs use kernel-default. Install it for the running version.
    zypper -n -q install --force-resolution kernel-default >/dev/null 2>&1 || true
  fi
  if modprobe uinput 2>/dev/null && [ -e /dev/uinput ]; then r uinput PASS "/dev/uinput available"; else r uinput WARN "kernel module missing (cloud kernel), macros need it on real installs"; fi
  # The tester is logged in (lingering) before the install, so the package itself
  # must start the service for them; nothing here starts it by hand.
  run service_running_after_install "sleep 8; U 'systemctl --user is-active lumikey.service'"
  run service_start "U 'systemctl --user daemon-reload; systemctl --user enable --now lumikey.service'; sleep 20; U 'systemctl --user is-active lumikey.service'"
  run service_logs "U 'journalctl --user -u lumikey -n 15 --no-pager' ; true"
  run cli_status "U 'lumikey status'"
  run web_panel "U 'curl -fsS -o /tmp/panel.html http://127.0.0.1:47271/ && grep -qi lumikey /tmp/panel.html && echo browser panel served'"
  if PYTHONPATH=/usr/lib/lumikey python3 -c 'from lumikey import gui; raise SystemExit(0 if gui.available() else 1)' 2>/dev/null; then
    log "native_app|available"
  else
    log "native_app|not available (libadwaita missing or older than 1.5)"
    run ui_fallback "U 'BROWSER=echo lumikey ui' > /tmp/ui.txt 2>&1; cat /tmp/ui.txt; grep -q http://127.0.0.1: /tmp/ui.txt"
  fi
  U 'systemctl --user stop lumikey.service'
  INSTALLED=1
else
  [ -z "$PKGFILE" ] && r $INSTALL_ID FAIL "no package to install (the build step failed)"
  INSTALLED=0
fi

# ---- tests from source (simulated keyboard, app window, package build) -----------
if [ $FAM = deb ]; then
  run deps_for_source "pm_install $SRC_DEPS"
  get_source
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
if ! U 'cd lk && python3 -c "from lumikey import gui; raise SystemExit(0 if gui.available() else 1)"' 2>/dev/null; then
  r gui_screenshot SKIP "libadwaita is missing or older than 1.5, so the browser panel is used"
else
  run gui_screenshot "U 'cd lk && export XDG_CONFIG_HOME=/tmp/lkcfg GSK_RENDERER=cairo && timeout 90 xvfb-run -a -s \"-screen 0 1280x900x24\" python3 tools/shot.py /tmp/shot.png lighting -1 1180 860 dark' && test -s /tmp/shot.png"
fi
if [ -s /tmp/shot.png ]; then base64 -w 0 /tmp/shot.png | fold -w 1000 | sed "s/^/PNG|/" >&3; echo >&3; fi
run sim_daemon_log "tail -n 10 /tmp/devd.log; true"
[ $FAM = deb ] && run build_deb "U 'cd lk && bash packaging/deb/build.sh >/dev/null && ls dist/'"

# ---- uninstall ------------------------------------------------------------------
LEFT="! test -e /usr/lib/lumikey && ! test -e /usr/bin/lumikey && ! test -e /usr/lib/udev/rules.d/70-lumikey.rules && ! test -e /etc/systemd/user/default.target.wants/lumikey.service && ! test -L /etc/systemd/user/default.target.wants/lumikey.service && echo removed cleanly, nothing left behind"
if [ $INSTALLED = 1 ]; then
  case $FAM in
    deb)    run purge "apt-get purge -y -q lumikey > /tmp/purge.log 2>&1; cat /tmp/purge.log | grep -i -e lumikey -e warning; ! grep -qi \"not empty\" /tmp/purge.log && $LEFT" ;;
    arch)   run purge "pacman -Rns --noconfirm lumikey 2>&1 | tail -n 5; $LEFT" ;;
    fedora) run purge "dnf -y remove lumikey 2>&1 | tail -n 5; $LEFT" ;;
    suse)   run purge "zypper -n remove lumikey 2>&1 | tail -n 5; $LEFT" ;;
  esac
fi
case $FAM in
  deb)    PKGS="libadwaita-1-0 gir1.2-adw-1 libgtk-4-1 python3-gi systemd udev" ;;
  arch)   PKGS="libadwaita gtk4 python-gobject systemd" ;;
  fedora) PKGS="libadwaita gtk4 python3-gobject systemd systemd-udev" ;;
  suse)   PKGS="libadwaita-1-0 libgtk-4-1 python3-gobject systemd udev" ;;
esac
for p in $PKGS; do
  v=$(pkg_ver $p) || continue; [ -n "$v" ] || continue
  o=; [ $FAM = deb ] && o=$(apt-cache policy $p | awk '/\*\*\*/{getline; print $2}' | sed 's#https\?://##')
  log "pkg_$p|$v${o:+ ($o)}"
done
finish
