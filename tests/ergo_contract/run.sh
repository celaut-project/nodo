#!/bin/sh
# Compiles the script of ergo-reputation-proof.descriptor and runs the spend rules on a
# mock chain, in a container (the packages come from npm, so nothing runs on the host).
set -e
cd "$(dirname "$0")"
DESCRIPTOR="$(cd ../.. && pwd)/contract/descriptors/contracts/reputation/ergo-reputation-proof.descriptor"
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/work -e npm_config_cache=/work/.npm \
  -v "$PWD":/work -v "$DESCRIPTOR":/descriptor:ro -w /work node:20-slim \
  sh -c "npm install --no-audit --no-fund --silent && node check.js && node test_spend_rules.js"
