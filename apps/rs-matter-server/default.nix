# Always built for aarch64-linux, for the Pi, but on x86_64-linux: the crate is
# too heavy to compile under emulation. The price is a second glibc in the Pi's
# closure, the cross-compiled one.
{sources}: let
  pkgs = import sources.nixpkgs {
    localSystem = "x86_64-linux";
    crossSystem = "aarch64-linux";
  };
  src = "${sources.rs-matter-server}/server";
in
  pkgs.rustPlatform.buildRustPackage {
    pname = "rs-matter-server";
    version = (pkgs.lib.importTOML "${src}/Cargo.toml").package.version;

    inherit src;

    # Instead of a cargoHash, so that bumping the pin is enough.
    cargoLock = {
      lockFile = "${src}/Cargo.lock";
      allowBuiltinFetchGit = true;
    };

    # Aarch64 tests cannot run on the build machine, and they need multicast.
    doCheck = false;

    meta.mainProgram = "rs-matter-server";
  }
