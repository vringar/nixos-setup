{
  pkgs,
  sources,
}:
pkgs.rustPlatform.buildRustPackage {
  pname = "rtk";
  version = sources.rtk.version;

  src = sources.rtk;

  cargoHash = "sha256-rom7Axo1S0J8mqddO3K5qZdzlyBFKTVmkzXeZzLA1qU=";

  nativeBuildInputs = [pkgs.pkg-config];
  buildInputs = [pkgs.sqlite];
  nativeCheckInputs = [
    pkgs.curl
    pkgs.git
    pkgs.jq
    pkgs.which
  ];

  preCheck = ''
    export HOME=$(mktemp -d)
  '';

  # The tracking tests write to one tracker DB and then assert their own
  # record is still inside a small get_recent(N) window. preCheck points the
  # whole check phase at a single HOME, so parallel test threads share that
  # DB and evict each other's records: which test loses the race varies by
  # version. Serializing removes the race for all of them rather than
  # skipping them one at a time, and costs little -- the suite is ~1s.
  checkFlags = [
    "--test-threads=1"
    # Waits on a PATH shim being exec'd by a spawned child; never observes
    # the shim run inside the Nix build sandbox (works outside it).
    "--skip=signalled_run_still_prints_captured_output"
    # Hardcode /usr/bin/printf and /bin/echo, which the Nix build sandbox
    # lacks (it only provides /bin/sh).
    "--skip=a_passthrough_keeps_its_own_shell_flag"
    "--skip=positional_arguments_are_not_interpreted_by_a_shell"
    "--skip=summary_arguments_are_not_interpreted_by_a_shell"
    # Their recording stubs start with `#!/usr/bin/env bash`, and the Nix build
    # sandbox has no /usr/bin/env, so no stub ever runs and the oracle records
    # nothing (the tests refuse to compare empty traces).
    "--skip=a_rewrite_runs_the_same_programs"
    "--skip=the_oracle_objects_to_a_rewrite_that_changes_what_runs"
  ];
}
