#!/usr/bin/env bash
# Build dist/lumikey-<version>-1<dist>.noarch.rpm from this checkout (used by CI
# and the release workflow). Run on Fedora or openSUSE with rpm-build installed.
# RPM_DIST sets the release suffix, e.g. RPM_DIST=.suse (Fedora sets .fcNN itself).
set -euo pipefail
cd "$(dirname "$0")/../.."
VER=$(python3 -c 'import lumikey; print(lumikey.__version__)')
TOP=$(mktemp -d)
trap 'rm -rf "$TOP"' EXIT
mkdir -p "$TOP/SOURCES"
tar -czf "$TOP/SOURCES/lumikey-$VER.tar.gz" --exclude=./.git --exclude=./dist --exclude=./.vmtest-results --exclude=__pycache__ \
    --transform "s#^\.#lumikey-$VER#" .
args=(--define "_topdir $TOP" --define "lk_version $VER")
[ -n "${RPM_DIST:-}" ] && args+=(--define "dist $RPM_DIST")
rpmbuild -bb "${args[@]}" packaging/rpm/lumikey.spec
mkdir -p dist
cp "$TOP"/RPMS/noarch/lumikey-*.rpm dist/
ls dist/lumikey-*.rpm
