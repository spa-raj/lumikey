# Evaluates a small NixOS system with the module turned on (nothing is built)
# and writes what the module set, so a wrong option name fails loudly.
#   nix-build packaging/nix/module-check.nix
{ nixpkgs ? <nixpkgs>, system ? builtins.currentSystem }:
let
  pkgs = import nixpkgs { inherit system; };
  sys = import "${nixpkgs}/nixos/lib/eval-config.nix" {
    inherit system;
    modules = [
      ./module.nix
      {
        programs.lumikey.enable = true;
        boot.loader.grub.enable = false;
        fileSystems."/" = { device = "/dev/null"; fsType = "ext4"; };
        system.stateVersion = "26.11";
      }
    ];
  };
  c = sys.config;
  pkg = c.programs.lumikey.package;
  inSystemPackages = builtins.elem pkg c.environment.systemPackages;
  inUdevPackages = builtins.elem pkg c.services.udev.packages;
  inSystemdPackages = builtins.elem pkg c.systemd.packages;
  userServiceWantedBy = c.systemd.user.services.lumikey.wantedBy;
  kernelModules = c.boot.kernelModules;
in
assert inSystemPackages;
assert inUdevPackages;
assert inSystemdPackages;
assert builtins.elem "default.target" userServiceWantedBy;
assert builtins.elem "uinput" kernelModules;
pkgs.writeText "lumikey-module-check.json" (builtins.toJSON {
  inherit inSystemPackages inUdevPackages inSystemdPackages userServiceWantedBy kernelModules;
})
