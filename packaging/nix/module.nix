# NixOS module: installs Lumikey, its udev rule (device access for the logged-in
# user) and its per-user service, and loads uinput for macros.
#   imports = [ "${lumikey-source}/packaging/nix/module.nix" ];
#   programs.lumikey.enable = true;
{ config, lib, pkgs, ... }:

let
  cfg = config.programs.lumikey;
in
{
  options.programs.lumikey = {
    enable = lib.mkEnableOption "Lumikey, lighting and macros for the HP OMEN Sequencer";
    package = lib.mkOption {
      type = lib.types.package;
      default = pkgs.callPackage ./package.nix { };
      defaultText = lib.literalExpression "pkgs.callPackage ./package.nix { }";
      description = "The Lumikey package to use.";
    };
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ cfg.package ];
    services.udev.packages = [ cfg.package ];
    systemd.packages = [ cfg.package ];
    systemd.user.services.lumikey.wantedBy = [ "default.target" ];
    boot.kernelModules = [ "uinput" ];
  };
}
