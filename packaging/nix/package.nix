# Lumikey for Nix. Uses packaging/install-tree.sh (the same layout as the .deb,
# Arch and RPM packages), then moves it from /usr into the store path and points
# the launcher and the user service at a Python that has PyGObject.
{ lib
, stdenvNoCC
, python3
, gtk4
, libadwaita
, glib
, pango
, graphene
, gobject-introspection
, wrapGAppsHook4
, gst_all_1
, makeWrapper
}:

let
  python = python3.withPackages (ps: [ ps.pygobject3 ]);
  version = lib.head (builtins.match ''.*__version__ = "([^"]+)".*''
    (builtins.readFile ../../lumikey/__init__.py));
in
stdenvNoCC.mkDerivation {
  pname = "lumikey";
  inherit version;

  src = lib.cleanSourceWith {
    src = ../..;
    filter = path: type:
      let base = baseNameOf path; in
      !(builtins.elem base [ ".git" ".vmtest-results" "dist" "__pycache__" "result" ]);
  };

  nativeBuildInputs = [ gobject-introspection wrapGAppsHook4 makeWrapper ];
  buildInputs = [ gtk4 libadwaita glib pango graphene gst_all_1.gstreamer gst_all_1.gst-plugins-base ];

  dontBuild = true;
  dontWrapGApps = true;   # wrapped by hand below, with the GApps arguments

  installPhase = ''
    runHook preInstall
    patchShebangs packaging/install-tree.sh
    packaging/install-tree.sh "$TMPDIR/tree"
    mkdir -p "$out"
    cp -r "$TMPDIR/tree/usr/." "$out/"
    rm "$out/bin/lumikey"
    substituteInPlace "$out/lib/systemd/user/lumikey.service" \
      --replace-fail "Environment=PYTHONPATH=/usr/lib/lumikey" "Environment=PYTHONPATH=$out/lib/lumikey" \
      --replace-fail "ExecStart=/usr/bin/python3 -m lumikey daemon" "ExecStart=$out/bin/lumikey daemon"
    runHook postInstall
  '';

  postFixup = ''
    makeWrapper ${python}/bin/python3 "$out/bin/lumikey" \
      --add-flags "-m lumikey" \
      --prefix PYTHONPATH : "$out/lib/lumikey" \
      "''${gappsWrapperArgs[@]}"
  '';

  doInstallCheck = true;
  installCheckPhase = ''
    runHook preInstallCheck
    export HOME="$TMPDIR"
    "$out/bin/lumikey" --version
    "$out/bin/lumikey" list-keys > /dev/null
    ${python}/bin/python3 -m unittest discover -s tests
    runHook postInstallCheck
  '';

  meta = {
    description = "RGB lighting, effects and macros for the HP OMEN Sequencer keyboard";
    homepage = "https://github.com/spa-raj/lumikey";
    license = lib.licenses.mit;
    platforms = lib.platforms.linux;
    mainProgram = "lumikey";
  };
}
