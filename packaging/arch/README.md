# Arch Linux package

`PKGBUILD` builds Lumikey from a tagged release's source tarball. The files it
installs come from `packaging/install-tree.sh`, the same layout as the `.deb` and
the RPM.

## Build locally

```bash
cd packaging/arch
makepkg -si          # builds, runs the unit tests (check()), installs
```

To build the current checkout instead of a release, put a tarball named
`lumikey-<version>.tar.gz` (top folder `lumikey-<version>/`) next to the PKGBUILD
and run `makepkg -si --skipchecksums`. `tools/vmtest` does exactly this in a fresh
Arch VM.

## Publishing to the AUR

This needs an AUR account with an SSH key, so it's done by hand for each release:

```bash
git clone ssh://aur@aur.archlinux.org/lumikey.git aur-lumikey
cp PKGBUILD lumikey.install aur-lumikey/
cd aur-lumikey
sed -i "s/^pkgver=.*/pkgver=<version>/; s/^pkgrel=.*/pkgrel=1/" PKGBUILD
updpkgsums                      # replaces 'SKIP' with the release tarball's sha256
makepkg --printsrcinfo > .SRCINFO
namcap PKGBUILD
git add PKGBUILD lumikey.install .SRCINFO
git commit -m "Update to <version>"
git push
```
