{pkgs}:
# The published tarball bundles its full node_modules (34 bundleDependencies),
# so there is nothing to resolve or fetch: unpack it and wrap node around it.
pkgs.stdenvNoCC.mkDerivation (finalAttrs: {
  pname = "salesforce-cli";
  version = "2.162.7";

  src = pkgs.fetchurl {
    url = "https://registry.npmjs.org/@salesforce/cli/-/cli-${finalAttrs.version}.tgz";
    hash = "sha256-xhcij+tIRhF5PZMip1k706JVx28VmjffQ3EyP9859MQ=";
  };
  sourceRoot = "package";

  nativeBuildInputs = [pkgs.makeWrapper];

  dontBuild = true;

  installPhase = ''
    runHook preInstall
    mkdir -p $out/lib/salesforce-cli $out/bin
    cp -r . $out/lib/salesforce-cli
    for bin in sf sfdx; do
      makeWrapper ${pkgs.nodejs_22}/bin/node $out/bin/$bin \
        --add-flags "--no-deprecation $out/lib/salesforce-cli/bin/run.js"
    done
    runHook postInstall
  '';

  meta = {
    description = "Salesforce CLI";
    homepage = "https://github.com/salesforcecli/cli";
    downloadPage = "https://www.npmjs.com/package/@salesforce/cli";
    license = pkgs.lib.licenses.asl20;
    mainProgram = "sf";
  };
})
