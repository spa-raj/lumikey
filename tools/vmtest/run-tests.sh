#!/bin/bash
# Overnight Lumikey tests on Debian-based distros, one small KVM VM at a time.
# Work dir and logs: ~/lumikey-vmtests. Base images are deleted after each distro.
set -u
W=$HOME/lumikey-vmtests; H=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$W/results" "$W/seed"; cd "$W"
RAM_MB=2048; CPUS=2; VM_TIMEOUT=$((75*60)); PORT=8765
MIN_FREE_RAM_MB=3000; MIN_FREE_DISK_MB=5000
DISTROS=(
 "ubuntu-26.04|https://cloud-images.ubuntu.com/resolute/current/resolute-server-cloudimg-amd64.img"
 "ubuntu-24.04|https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img"
 "debian-13|https://cloud.debian.org/images/cloud/trixie/latest/debian-13-genericcloud-amd64.qcow2"
 "debian-12|https://cloud.debian.org/images/cloud/bookworm/latest/debian-12-genericcloud-amd64.qcow2"
 "debian-sid|https://cloud.debian.org/images/cloud/sid/daily/latest/debian-sid-genericcloud-amd64-daily.qcow2"
 # Other package formats: the guest builds the package from source with the distribution's tools
 "arch|https://geo.mirror.pkgbuild.com/images/latest/Arch-Linux-x86_64-cloudimg.qcow2"
 "fedora-45|https://download.fedoraproject.org/pub/fedora/linux/releases/45/Cloud/x86_64/images/Fedora-Cloud-Base-Generic-45-1.4.x86_64.qcow2"
 "steamos-sim|https://geo.mirror.pkgbuild.com/images/latest/Arch-Linux-x86_64-cloudimg.qcow2"
 "opensuse-tw|https://download.opensuse.org/tumbleweed/appliances/openSUSE-Tumbleweed-Minimal-VM.x86_64-Cloud.qcow2"
 # Ubuntu-based distributions ("derived"): an Ubuntu cloud image plus setup/<name>.sh,
 # which adds that distribution's own package repositories (none of them publish cloud
 # images). A derived entry without its setup file is recorded as a failure.
 "mint-22.3|https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img|derived"
 "mint-27|https://cloud-images.ubuntu.com/resolute/current/resolute-server-cloudimg-amd64.img|derived"
 "pop-24.04|https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img|derived"
 "pop-26.04|https://cloud-images.ubuntu.com/resolute/current/resolute-server-cloudimg-amd64.img|derived"
 "zorin-18|https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img|derived"
 "elementary-8|https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img|derived"
 "lmde-7|https://cloud.debian.org/images/cloud/trixie/latest/debian-13-genericcloud-amd64.qcow2|derived"
 "fedora-atomic|https://builds.coreos.fedoraproject.org/prod/streams/stable/builds/45.20261201.3.2/x86_64/fedora-coreos-45.20261201.3.2-qemu.x86_64.qcow2.xz|ignition"
 "nix-flake|https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img"
 "kde-neon|https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img|derived"
)
say(){ echo "$(date '+%F %T') $*" | tee -a "$W/run.log"; }
free_ram(){ awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo; }
free_disk(){ df -Pm "$W" | awk 'NR==2{print $4}'; }

cp "$H/guest-test.sh" "$W/seed/guest-test.sh"
rm -f "$W/seed/lumikey.deb" "$W/seed/lumikey-deb12.deb"
[ -n "${LOCAL_DEB:-}" ] && cp "$LOCAL_DEB" "$W/seed/lumikey.deb"
[ -n "${LOCAL_DEB12:-}" ] && cp "$LOCAL_DEB12" "$W/seed/lumikey-deb12.deb"
# Source tree the guest builds packages from: the checkout these scripts live in,
# unless LOCAL_SRC names another one. (Released tags can't build newer packaging.)
LOCAL_SRC="${LOCAL_SRC:-$(cd "$H/../.." && pwd)}"
rm -f "$W/seed/lk-src.tgz"; [ -n "${LOCAL_SRC:-}" ] && tar -czf "$W/seed/lk-src.tgz" -C "$LOCAL_SRC" --exclude=.git --exclude=dist --exclude=__pycache__ --exclude=.vmtest-results .
python3 -m http.server $PORT --bind 127.0.0.1 --directory "$W/seed" >"$W/http.log" 2>&1 &
HTTP=$!; trap 'kill $HTTP 2>/dev/null' EXIT
say "start: free RAM $(free_ram)MB disk $(free_disk)MB"

for entry in "${DISTROS[@]}"; do
  IFS='|' read -r name url kind <<< "$entry"
  if [ -n "${ONLY:-}" ] && [[ " $ONLY " != *" $name "* ]]; then continue; fi
  [ -f "results/$name.done" ] && { say "$name already done, skipping"; continue; }
  if [ "${kind:-}" = derived ] && [ ! -f "$H/setup/$name.sh" ]; then
    say "$name: FAILED, setup/$name.sh is missing"
    printf 'RESULT|derivative_setup|FAIL|setup/%s.sh is missing, so nothing was tested\nALLDONE\n' "$name" > "results/$name.log"
    continue   # no .done marker: it runs again once the file exists
  fi
  # wait (up to 30 min) for enough RAM and disk
  for i in $(seq 30); do
    [ "$(free_ram)" -ge $MIN_FREE_RAM_MB ] && [ "$(free_disk)" -ge $MIN_FREE_DISK_MB ] && break
    say "$name waiting: RAM $(free_ram)MB disk $(free_disk)MB"; sleep 60
  done
  if [ "$(free_ram)" -lt $MIN_FREE_RAM_MB ] || [ "$(free_disk)" -lt $MIN_FREE_DISK_MB ]; then
    say "$name SKIPPED: not enough RAM ($(free_ram)MB) or disk ($(free_disk)MB)"; echo "SKIPPED low resources" > "results/$name.log"; continue
  fi
  say "$name: downloading image"
  if ! curl -fsSL --retry 3 -o base.img "$url"; then say "$name: download failed"; echo "SKIPPED download failed" > "results/$name.log"; rm -f base.img; continue; fi
  if [[ "$url" == *.xz ]]; then mv base.img base.img.xz && xz -dc base.img.xz > base.img && rm -f base.img.xz; fi
  fmt=$(qemu-img info --output=json base.img | python3 -c 'import sys,json;print(json.load(sys.stdin)["format"])')
  qemu-img create -q -f qcow2 -b base.img -F "$fmt" disk.qcow2 12G
  mkdir -p "seed/$name"
  setup_flag=; [ "${kind:-}" = derived ] && setup_flag=needs-setup
  printf 'instance-id: lumikey-%s\nlocal-hostname: lk-%s\n' "$name" "$name" > "seed/$name/meta-data"
  cat > "seed/$name/user-data" <<UD
#cloud-config
package_update: false
runcmd:
  - [ bash, -c, "curl -fsS http://10.0.2.2:$PORT/guest-test.sh -o /root/guest-test.sh && bash /root/guest-test.sh $name $setup_flag" ]
UD
  : > "seed/$name/vendor-data"
  # Fedora CoreOS reads Ignition, not cloud-init: a unit that runs the tests,
  # with automatic updates (and their reboots) turned off.
  fwcfg=()
  if [ "${kind:-}" = ignition ]; then
    python3 - "$name" "$PORT" > "seed/$name/config.ign" <<'IGN'
import json, sys
name, port = sys.argv[1], sys.argv[2]
unit = ("[Unit]\nAfter=network-online.target\nWants=network-online.target\n"
        "[Service]\nType=oneshot\nExecStart=/bin/bash -c 'curl -fsS http://10.0.2.2:%s/guest-test.sh"
        " -o /var/tmp/guest-test.sh && bash /var/tmp/guest-test.sh %s'\n"
        "[Install]\nWantedBy=multi-user.target\n") % (port, name)
print(json.dumps({"ignition": {"version": "3.4.0"},
                  "systemd": {"units": [{"name": "zincati.service", "mask": True},
                                        {"name": "lumikey-test.service", "enabled": True, "contents": unit}]}}))
IGN
    fwcfg=(-fw_cfg "name=opt/com.coreos/config,file=$W/seed/$name/config.ign")
  fi
  rm -f "seed/$name/setup.sh"; [ "${kind:-}" = derived ] && cp "$H/setup/$name.sh" "seed/$name/setup.sh"
  say "$name: booting VM (${RAM_MB}MB RAM, $CPUS CPUs); free RAM $(free_ram)MB, disk $(free_disk)MB"
  start=$(date +%s)
  timeout $VM_TIMEOUT nice -n 10 qemu-system-x86_64 -enable-kvm -cpu host -m $RAM_MB -smp $CPUS \
    -display none -no-reboot \
    -drive file=disk.qcow2,if=virtio \
    -netdev user,id=n0 -device virtio-net-pci,netdev=n0 \
    -smbios "type=1,serial=ds=nocloud-net;s=http://10.0.2.2:$PORT/$name/" \
    "${fwcfg[@]}" \
    -serial file:"results/$name.console.log" -serial file:"results/$name.log"
  rc=$?
  say "$name: VM exited rc=$rc after $(( ($(date +%s)-start)/60 )) min"
  grep -q ALLDONE "results/$name.log" || say "$name: tests did not finish (timeout or crash)"
  if grep -q '^PNG|' "results/$name.log"; then grep '^PNG|' "results/$name.log" | cut -d'|' -f2 | tr -d '\n' | base64 -d > "results/$name.png" 2>/dev/null; fi
  rm -f disk.qcow2 base.img
  if [ "${kind:-}" = derived ] && ! grep -q '^RESULT|derivative_setup|PASS' "results/$name.log"; then
    say "$name: FAILED, the distribution setup didn't complete, so its tests didn't run. It will run again next time."
  else
    touch "results/$name.done"
  fi
done
python3 "$H/report.py" "$W/results" > "$W/REPORT.md"
say "all done, report at $W/REPORT.md"
