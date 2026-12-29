#!/bin/bash
# Runs once, when the database volume is first created.
set -euo pipefail
for database in knowledgeos knowledgeos_test; do
  createdb -U postgres "$database"
  psql -U postgres -d "$database" -v ON_ERROR_STOP=1 -f /bootstrap.sql
done
