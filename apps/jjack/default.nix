# Packages jjack (https://github.com/david-crespo/jjack): stacked GitHub pull
# requests from jj changes.
# Source is tracked in npins; update with `npins update jjack`.
# If npmDepsHash is stale, set it to "" and rebuild — Nix will print the correct value.
#
# `jjack` is scripts/jjack-guard.py in front of the real binary: `submit` pushes
# with git directly, so the checks of the `jj push` alias would not run.
# The real binary is `passthru.unwrapped`.
{
  pkgs,
  sources,
}: let
  unwrapped = pkgs.buildNpmPackage {
    pname = "jjack";
    version = (builtins.fromJSON (builtins.readFile "${sources.jjack}/package.json")).version;

    src = sources.jjack;

    nodejs = pkgs.nodejs_24;
    npmDepsHash = "sha256-FtlXqfN3uITxp1oWn+3QfJJtVdJY7TrCKrsTM5/Bfjs=";

    nativeBuildInputs = [pkgs.makeWrapper];

    doCheck = true;
    # The suite drives real jj and git against an in-process fake GitHub.
    nativeCheckInputs = [
      pkgs.git
      pkgs.jujutsu
    ];
    checkPhase = ''
      runHook preCheck
      export HOME=$(mktemp -d)
      npm test
      runHook postCheck
    '';

    # The user's own jj and git win; these are only a fallback. gh is left to
    # the user's PATH so that its login and GH_TOKEN apply.
    postInstall = ''
      wrapProgram $out/bin/jjack \
        --suffix PATH : ${pkgs.lib.makeBinPath [pkgs.git pkgs.jujutsu]}
    '';

    meta = with pkgs.lib; {
      description = "Stacks of GitHub pull requests from jj changes";
      homepage = "https://github.com/david-crespo/jjack";
      license = licenses.mit;
      mainProgram = "jjack";
    };
  };
in
  (pkgs.writeShellScriptBin "jjack" ''
    exec ${pkgs.python3}/bin/python3 ${../../scripts/jjack-guard.py} ${unwrapped}/bin/jjack "$@"
  '')
  // {
    inherit unwrapped;
    inherit (unwrapped) version meta;
  }
