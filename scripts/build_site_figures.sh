#!/usr/bin/env sh
# Rebuilds site/hairline.js: the line figure the landing page shows (the plug, in "Your model") from Hairline (MIT,
# github.com/lucasmarkes/hairline), bundled into one small ES module with nothing else in it. Needs node and network
# access. For another figure, add its name to the export below and a <div class="fig" data-fig="name"> to the page,
# run this, and commit the new site/hairline.js.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
npm init -y >/dev/null
npm i -s --ignore-scripts @lucasmarkes/hairline@0.5.1 esbuild@0.24.0 >/dev/null
echo 'export { plug } from "@lucasmarkes/hairline";' > entry.js
{ printf '/* Hairline figures (c) 2026 Lucas Marques, MIT License (hairline.LICENSE.txt), github.com/lucasmarkes/hairline. Built by scripts/build_site_figures.sh. */\n'
  npx esbuild entry.js --bundle --minify --format=esm --legal-comments=none; } > "$here/site/hairline.js"
echo "wrote site/hairline.js ($(wc -c < "$here/site/hairline.js") bytes)"
