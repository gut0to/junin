#!/bin/sh
# Runs the whole API test suite inside the API image (pg_dump/pg_restore 17), which includes the
# encrypted backup -> restore roundtrip that is skipped on hosts without PostgreSQL client tools.
# Defaults target the compose.test.yml network; override for other setups:
#   JUNIN_TEST_NETWORK, JUNIN_TEST_DATABASE_URL, JUNIN_TEST_REDIS_URL
set -eu
cd "$(dirname "$0")/.."
NET="${JUNIN_TEST_NETWORK:-junin-test_default}"
DB="${JUNIN_TEST_DATABASE_URL:-postgresql+psycopg://junin:junin_test_pw@testdb:5432/junin_test}"
REDIS="${JUNIN_TEST_REDIS_URL:-redis://testredis:6379/0}"

docker build -f apps/api/Dockerfile --target test -t junin-api-test:local .
docker run --rm --network "$NET" \
  -e JUNIN_TEST_DATABASE_URL="$DB" -e JUNIN_TEST_REDIS_URL="$REDIS" \
  junin-api-test:local pytest -q -p no:cacheprovider -rs "$@"
