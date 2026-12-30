#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
pw=$(grep '^AGENT_DB_PASSWORD=' .env | cut -d= -f2)
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U shop -d shop << SQL
SELECT 'CREATE ROLE agent_ro LOGIN' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='agent_ro')\gexec
ALTER ROLE agent_ro PASSWORD '$pw';
ALTER ROLE agent_ro SET default_transaction_read_only = on;
GRANT pg_monitor TO agent_ro;
SQL
