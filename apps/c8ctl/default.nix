{pkgs}:
pkgs.buildNpmPackage {
  pname = "c8ctl";
  version = "4.8.0-alpha.60";

  src = pkgs.fetchurl {
    url = "https://registry.npmjs.org/@camunda8/cli/-/cli-4.8.0-alpha.60.tgz";
    hash = "sha256-Y8VAot1plr6WssXKhHQQYgwOEiDkoUpZSqhdERAxCsw=";
  };
  sourceRoot = "package";

  nodejs = pkgs.nodejs_22;
  nativeBuildInputs = [pkgs.python3];
  npmDepsFetcherVersion = 2;
  npmDepsHash = "sha256-CDEY4KfD96JCu8RXDXyWpqv7llIfutLj5Wfmzax97wQ=";
  dontNpmBuild = true;

  postPatch = ''
    cp ${./package-lock.json} package-lock.json
    ${pkgs.python3}/bin/python3 <<'PY'
    import json
    from pathlib import Path

    package_json = Path("package.json")
    data = json.loads(package_json.read_text())
    data.pop("devDependencies", None)
    # `npm pack` (run by npmInstallHook) triggers `prepare`, a dev git-hooks
    # installer whose script the published tarball does not ship.
    data.get("scripts", {}).pop("prepare", None)
    package_json.write_text(json.dumps(data, indent=2) + "\n")
    PY
  '';

  meta = {
    description = "Camunda 8 CLI";
    homepage = "https://github.com/camunda/c8ctl";
    downloadPage = "https://www.npmjs.com/package/@camunda8/cli";
    license = pkgs.lib.licenses.mit;
    mainProgram = "c8ctl";
  };
}
