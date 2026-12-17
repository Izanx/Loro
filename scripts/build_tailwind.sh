#!/usr/bin/env bash
# Genera server/loro_api/web/static/vendor/tailwind.css a partir de las clases de la web.
# Hay que volver a ejecutarlo cuando cambie una clase de Tailwind en web/*.html o web/static/**/*.js
# (o cambie la configuración de tools/tailwind-build/tailwind.config.js).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/tools/tailwind-build"

if [ ! -d node_modules ]; then
  npm ci --ignore-scripts --no-audit --no-fund
fi
npm run --silent build
ls -l "$ROOT/server/loro_api/web/static/vendor/tailwind.css"
