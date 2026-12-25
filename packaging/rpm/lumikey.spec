# RPM package for Fedora and openSUSE. Build from a source tarball:
#   rpmbuild -bb --define "lk_version 0.5.2" packaging/rpm/lumikey.spec
%global lk_ver %{?lk_version}%{!?lk_version:0.5.2}

Name:           lumikey
Version:        %{lk_ver}
Release:        1%{?dist}
Summary:        RGB lighting, effects and macros for the HP OMEN Sequencer keyboard
License:        MIT
URL:            https://github.com/spa-raj/lumikey
Source0:        %{url}/archive/refs/tags/v%{version}/%{name}-%{version}.tar.gz
BuildArch:      noarch

BuildRequires:  python3 >= 3.10
Requires:       python3 >= 3.10
Requires:       systemd
%if 0%{?suse_version}
Requires:       python3-gobject
Requires:       python3-gobject-Gdk
Requires:       typelib(Gtk) = 4.0
Requires:       typelib(Adw) = 1
Requires:       libadwaita-1-0 >= 1.5
Requires:       udev
Recommends:     pipewire-tools
Recommends:     gstreamer-plugin-pipewire
Recommends:     xdg-desktop-portal
Recommends:     xdg-utils
%else
Requires:       python3-gobject
Requires:       gtk4
Requires:       libadwaita >= 1.5
Requires:       systemd-udev
Recommends:     pipewire-utils
Recommends:     pipewire-gstreamer
Recommends:     gstreamer1-plugins-base
Recommends:     xdg-desktop-portal
Recommends:     xdg-utils
%endif
# The GTK app needs libadwaita 1.5 (older versions get the browser panel).
# GTK and libadwaita are used through GObject introspection. openSUSE ships the
# typelibs separately and provides typelib(...) capabilities; Fedora ships them in
# gtk4 and libadwaita themselves.

# The app lives in /usr/lib/lumikey and is started by /usr/bin/lumikey; don't
# byte-compile it at build time (Python writes its own cache at runtime and the
# package removes it on uninstall).
%global __brp_python_bytecompile %{nil}
%global _python_bytecompile_extra 0

%description
Lumikey controls the lighting and P1-P5 macro keys of the HP OMEN Sequencer
keyboard on Linux: onboard effects, per-key colors, layered effects, effects
that react to typing, a music visualizer, profiles and macros. It includes a
GTK 4 app, a command line tool and a per-user service.

%prep
%setup -q

%build
# Nothing to build: plain Python.

%install
packaging/install-tree.sh %{buildroot}

%check
python3 -m unittest discover -s tests

%post
modprobe uinput >/dev/null 2>&1 || :
if command -v udevadm >/dev/null 2>&1; then
  udevadm control --reload-rules >/dev/null 2>&1 || :
  udevadm trigger --action=change --subsystem-match=hidraw --subsystem-match=input --subsystem-match=misc >/dev/null 2>&1 || :
fi
if [ "$1" -eq 1 ]; then
  systemctl --global enable lumikey.service >/dev/null 2>&1 || :
fi
# Users who are logged in now: start it on a first install, restart it on an upgrade.
if [ "$1" -eq 1 ]; then action=start; else action=try-restart; fi
for u in $(loginctl list-users --no-legend 2>/dev/null | awk '{print $2}'); do
  systemctl --user -M "$u@" daemon-reload >/dev/null 2>&1 || :
  systemctl --user -M "$u@" "$action" lumikey.service >/dev/null 2>&1 || :
done

%preun
if [ "$1" -eq 0 ]; then
  for u in $(loginctl list-users --no-legend 2>/dev/null | awk '{print $2}'); do
    systemctl --user -M "$u@" stop lumikey.service >/dev/null 2>&1 || :
  done
  systemctl --global disable lumikey.service >/dev/null 2>&1 || :
fi
# Python's runtime cache isn't part of the package; remove it so the folders can go.
find /usr/lib/lumikey -depth -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || :

%postun
command -v udevadm >/dev/null 2>&1 && udevadm control --reload-rules >/dev/null 2>&1 || :

%files
%license LICENSE
%doc README.md
/usr/bin/lumikey
/usr/lib/lumikey/
/usr/lib/udev/rules.d/70-lumikey.rules
/usr/lib/systemd/user/lumikey.service
/usr/lib/modules-load.d/lumikey.conf
/usr/share/applications/io.github.spa_raj.Lumikey.desktop
/usr/share/icons/hicolor/scalable/apps/io.github.spa_raj.Lumikey.svg
/usr/share/metainfo/io.github.spa_raj.Lumikey.metainfo.xml
%{_mandir}/man1/lumikey.1*

%changelog
* Fri Dec 25 2026 Sparsh Raj <sparsh.raj30@gmail.com> - 0.5.2-1
- Add global default macros with per-profile overrides and fix empty-actions OMEN fallback
- Raise, focus and optionally maximize app windows on Open app macros (with optional GNOME Wayland helper)

* Wed Dec 23 2026 Sparsh Raj <sparsh.raj30@gmail.com> - 0.5.1-1
- Fix screen sync on GNOME/Wayland by keeping the portal D-Bus session alive
- Improve cross-OS portability, multi-user safety and browser panel token handling

* Tue Dec 22 2026 Sparsh Raj <sparsh.raj30@gmail.com> - 0.5.0-1
- Start the service for logged-in users on a first install
- Require libadwaita 1.5 or newer

* Tue Dec 22 2026 Sparsh Raj <sparsh.raj30@gmail.com> - 0.4.1-1
- First RPM package
