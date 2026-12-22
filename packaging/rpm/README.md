# RPM package (Fedora and openSUSE)

`lumikey.spec` builds one noarch RPM. Dependencies are chosen per distribution
(`%if 0%{?suse_version}`): Fedora uses `gtk4`, `libadwaita >= 1.5` and `systemd-udev`;
openSUSE uses `typelib(Gtk) = 4.0`, `typelib(Adw) = 1`, `libadwaita-1-0 >= 1.5` and `udev`.
The files come from `packaging/install-tree.sh`, the same layout as the `.deb`
and the Arch package. `%check` runs the unit tests.

## Build

```bash
packaging/rpm/build-from-checkout.sh              # Fedora: dist/lumikey-<ver>-1.fcNN.noarch.rpm
RPM_DIST=.suse packaging/rpm/build-from-checkout.sh  # openSUSE: dist/lumikey-<ver>-1.suse.noarch.rpm
rpmlint dist/*.rpm
```

## Publishing to a repository

Releases attach both RPMs. To give users `dnf upgrade` / `zypper up` updates, set
up a repository with your own account:

- **Fedora COPR**: create a project at copr.fedorainfracloud.org, then
  `copr-cli build <project> lumikey-<ver>-1.src.rpm` (build the SRPM with
  `rpmbuild -bs`) or connect the GitHub repository with the spec path
  `packaging/rpm/lumikey.spec`.
- **openSUSE Build Service**: create a package at build.opensuse.org and upload
  `lumikey.spec` and the source tarball (`osc commit`).
