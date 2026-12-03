#!/bin/sh
# End-to-end tests (Playwright, mobile + desktop) against the real API and an isolated *_e2e database.
set -eu
cd "$(dirname "$0")/.."
docker compose -f compose.test.yml up -d --wait
cd apps/web
npm ci --no-audit --no-fund
npx playwright install chromium
npx playwright test "$@"
