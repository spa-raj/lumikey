{
  description = "RGB lighting, effects and macros for the HP OMEN Sequencer keyboard on Linux";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  };

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAllSystems = nixpkgs.lib.genAttrs systems;
    in
    {
      packages = forAllSystems (system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
        in
        rec {
          lumikey = pkgs.callPackage ./packaging/nix/package.nix { };
          default = lumikey;
        }
      );

      apps = forAllSystems (system: {
        default = {
          type = "app";
          program = "${self.packages.${system}.lumikey}/bin/lumikey";
        };
      });

      nixosModules = rec {
        lumikey = ./packaging/nix/module.nix;
        default = lumikey;
      };

      checks = forAllSystems (system: {
        package = self.packages.${system}.lumikey;
        module = import ./packaging/nix/module-check.nix {
          inherit nixpkgs system;
        };
      });
    };
}
