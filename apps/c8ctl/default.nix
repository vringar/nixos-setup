{pkgs}:
pkgs.buildNpmPackage (finalAttrs: {
  pname = "c8ctl";
  version = "4.8.0-alpha.158";

  src = pkgs.fetchFromGitHub {
    owner = "camunda";
    repo = "c8ctl";
    tag = "v${finalAttrs.version}";
    hash = "sha256-smdXSQGMLi597Qsrbsr8h8DW+lMESOCaikt8SLslHvg=";
  };

  nodejs = pkgs.nodejs_22;
  npmDepsHash = "sha256-CEGKWF91C9SFT7r/lYrk6HPylNITMTRogmz56wNq7kI=";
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
