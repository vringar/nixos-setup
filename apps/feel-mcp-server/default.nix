# Packages feel-mcp-server from camunda/mcp monorepo.
# Calls an external FEEL evaluation API (feel.upgradingdave.com) via stdio MCP.
{
  pkgs,
  sources,
  ...
}: let
  # Upstream pins httpx==0.29.0 exactly and nixpkgs ships 0.28.x. A package-set
  # override (not just this package's dependency) so that mcp and everything
  # else in the closure agree on one httpx. Drop once nixpkgs reaches 0.29.
  python = pkgs.python3.override {
    packageOverrides = _: prev: {
      httpx = prev.httpx.overridePythonAttrs (old: rec {
        version = "0.29.0";
        src = old.src.override {
          tag = version;
          hash = "sha256-Op7m33EiVKFkHi7BkMPo/fftdRowx6vfixUDTn+hp/s=";
        };
      });
    };
  };
  python3Packages = python.pkgs;
in
  python3Packages.buildPythonPackage {
    pname = "feel-mcp-server";
    version = "1.0.0";

    pyproject = true;

    src = "${sources.mcp}/feel-mcp-server";

    build-system = with python3Packages; [
      setuptools
      wheel
    ];

    # Upstream pins mcp==2.4.0 exactly and nixpkgs ships 2.3.0. Only the pin is
    # relaxed (a minor-version skew); the smoke test below exercises the real
    # mcp API. Drop once nixpkgs reaches 2.4.
    pythonRelaxDeps = ["mcp"];

    dependencies = with python3Packages; [
      mcp
      httpx
      pydantic
    ];

    # Upstream's tests need the live FEEL API, which the build sandbox lacks, so
    # run an offline smoke test instead (python packages run checkPhase after
    # install): a stdio handshake against the installed executable, and the tools against a local fake API. It catches mcp/httpx
    # version skew at build time.
    doCheck = true;
    checkPhase = ''
      runHook preCheck
      python ${./smoke_test.py} $out/bin/feel-mcp-server
      runHook postCheck
    '';

    meta = with pkgs.lib; {
      description = "MCP Server for FEEL expression validation using live API";
      homepage = "https://github.com/camunda/mcp";
      license = licenses.asl20;
      mainProgram = "feel-mcp-server";
    };
  }
