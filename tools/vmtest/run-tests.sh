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
 # Ubuntu-based distributions: an Ubuntu cloud image plus setup/<name>.sh, which adds
 # that distribution's own package repositories (none of them publish cloud images)
 "mint-22.3|https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img"
 "mint-27|https://cloud-images.ubuntu.com/resolute/current/resolute-server-cloudimg-amd64.img"
 "pop-24.04|https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img"
 "pop-26.04|https://cloud-images.ubuntu.com/resolute/current/resolute-server-cloudimg-amd64.img"
 "zorin-18|https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img"
 "elementary-8|https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img"
)
say(){ echo "$(date '+%F %T') $*" | tee -a "$W/run.log"; }
free_ram(){ awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo; }
free_disk(){ df -Pm "$W" | awk 'NR==2{print $4}'; }

cp "$H/guest-test.sh" "$W/seed/guest-test.sh"
rm -f "$W/seed/lumikey.deb"; [ -n "${LOCAL_DEB:-}" ] && cp "$LOCAL_DEB" "$W/seed/lumikey.deb"
rm -f "$W/seed/lk-src.tgz"; [ -n "${LOCAL_SRC:-}" ] && tar -czf "$W/seed/lk-src.tgz" -C "$LOCAL_SRC" --exclude=.git --exclude=dist --exclude=__pycache__ --exclude=.vmtest-results .
python3 -m http.server $PORT --bind 127.0.0.1 --directory "$W/seed" >"$W/http.log" 2>&1 &
HTTP=$!; trap 'kill $HTTP 2>/dev/null' EXIT
say "start: free RAM $(free_ram)MB disk $(free_disk)MB"

for entry in "${DISTROS[@]}"; do
  name=${entry%%|*}; url=${entry#*|}
  if [ -n "${ONLY:-}" ] && [[ " $ONLY " != *" $name "* ]]; then continue; fi
  [ -f "results/$name.done" ] && { say "$name already done, skipping"; continue; }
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
  fmt=$(qemu-img info --output=json base.img | python3 -c 'import sys,json;print(json.load(sys.stdin)["format"])')
  qemu-img create -q -f qcow2 -b base.img -F "$fmt" disk.qcow2 12G
  mkdir -p "seed/$name"
  setup_flag=; [ -f "$H/setup/$name.sh" ] && setup_flag=needs-setup
  printf 'instance-id: lumikey-%s\nlocal-hostname: lk-%s\n' "$name" "$name" > "seed/$name/meta-data"
  cat > "seed/$name/user-data" <<UD
#cloud-config
package_update: false
runcmd:
  - [ bash, -c, "curl -fsS http://10.0.2.2:$PORT/guest-test.sh -o /root/guest-test.sh && bash /root/guest-test.sh $name $setup_flag" ]
UD
  : > "seed/$name/vendor-data"
  rm -f "seed/$name/setup.sh"; [ -f "$H/setup/$name.sh" ] && cp "$H/setup/$name.sh" "seed/$name/setup.sh"
  say "$name: booting VM (${RAM_MB}MB RAM, $CPUS CPUs); free RAM $(free_ram)MB, disk $(free_disk)MB"
  start=$(date +%s)
  timeout $VM_TIMEOUT nice -n 10 qemu-system-x86_64 -enable-kvm -cpu host -m $RAM_MB -smp $CPUS \
    -display none -no-reboot \
    -drive file=disk.qcow2,if=virtio \
    -netdev user,id=n0 -device virtio-net-pci,netdev=n0 \
    -smbios "type=1,serial=ds=nocloud-net;s=http://10.0.2.2:$PORT/$name/" \
    -serial file:"results/$name.console.log" -serial file:"results/$name.log"
  rc=$?
  say "$name: VM exited rc=$rc after $(( ($(date +%s)-start)/60 )) min"
  grep -q ALLDONE "results/$name.log" || say "$name: tests did not finish (timeout or crash)"
  if grep -q '^PNG|' "results/$name.log"; then grep '^PNG|' "results/$name.log" | cut -d'|' -f2 | tr -d '\n' | base64 -d > "results/$name.png" 2>/dev/null; fi
  if [ -f "seed/$name/setup.sh" ] && ! grep -q '^RESULT|derivative_setup|PASS' "results/$name.log"; then
    say "$name: WARNING the distribution setup did not run or failed, so this was a plain Ubuntu test"
  fi
  rm -f disk.qcow2 base.img
  touch "results/$name.done"
done
python3 "$H/report.py" "$W/results" > "$W/REPORT.md"
say "all done, report at $W/REPORT.md"
