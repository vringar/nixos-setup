# Packages from apps/ that nix-update can bump:
#   nix-update -f packages.nix <attr> [--version-regex ...]
{...}: let
  pkgs = import (import ./npins).nixpkgs {};
in {
  c8ctl = import ./apps/c8ctl {inherit pkgs;};
  salesforce-cli = import ./apps/salesforce-cli {inherit pkgs;};
}
