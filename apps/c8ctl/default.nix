{pkgs}:
pkgs.buildNpmPackage (finalAttrs: {
  pname = "c8ctl";
  version = "4.8.0-alpha.149";

  src = pkgs.fetchFromGitHub {
    owner = "camunda";
    repo = "c8ctl";
    tag = "v${finalAttrs.version}";
    hash = "sha256-G6tRxoo6WIiP/I3LMOhx25jyYCY72OX4/5fzbjhhyA8=";
  };

  nodejs = pkgs.nodejs_22;
  npmDepsHash = "sha256-+Kk0uuhUY5EMF6ldmNuokxo8Yo9K90D7ekWNOi2aTMk=";
  npmDepsFetcherVersion = 2;
  npmFlags = ["--ignore-scripts"];
  npmBuildScript = "build:dist";

  # package.json carries a placeholder; semantic-release injects the real one.
  postPatch = ''
    substituteInPlace package.json \
      --replace-fail '0.0.0-semantically-released' '${finalAttrs.version}'
  '';
  # Workspace symlinks in node_modules point at default-plugins/, which the
  # npm "files" allowlist leaves out of the installed package.
  postInstall = "cp -r default-plugins $out/lib/node_modules/@camunda8/cli/";

  meta = {
    description = "Camunda 8 CLI";
    homepage = "https://github.com/camunda/c8ctl";
    license = pkgs.lib.licenses.mit;
    mainProgram = "c8ctl";
  };
})
