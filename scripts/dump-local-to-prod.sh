#!/bin/bash
set -e

# Read local DATABASE_URL from backend/.env
if [ -f "backend/.env" ]; then
  export $(grep -v '^#' backend/.env | xargs)
fi

# Read prod DATABASE_URL from backend/.env.production
if [ -f "backend/.env.production" ]; then
  PROD_DATABASE_URL=$(grep '^DATABASE_URL' backend/.env.production | cut -d '=' -f2-)
else
  echo "Error: backend/.env.production not found"
  exit 1
fi

# Check if local DATABASE_URL is set
if [ -z "$DATABASE_URL" ]; then
  echo "Error: DATABASE_URL not found in backend/.env"
  exit 1
fi

# Check if prod DATABASE_URL is set
if [ -z "$PROD_DATABASE_URL" ]; then
  echo "Error: DATABASE_URL not found in backend/.env.production"
  exit 1
fi

# Convert asyncpg URL to regular postgres URL for pg_dump
LOCAL_PG_URL=$(echo $DATABASE_URL | sed 's/+asyncpg//')

# Refuse to run when "local" and "prod" are the same database (e.g. backend/.env pointed at prod):
# mirror mode would wipe prod's exercise bank + user progress, which it never reloads.
db_identity() { printf '%s' "$1" | sed -E 's#^[a-z+]+://([^:@/]+)(:[^@]*)?@#\1@#; s#:(5432|6543)/#/#; s#\?.*$##'; }
if [ "$(db_identity "$LOCAL_PG_URL")" = "$(db_identity "$PROD_DATABASE_URL")" ]; then
  echo "Error: backend/.env and backend/.env.production point at the same database — refusing." >&2
  exit 1
fi

echo "Dumping data from local database (excluding migration tables)..."

# Dump data excluding alembic_version table and other migration-related tables
pg_dump $LOCAL_PG_URL \
  --data-only \
  --exclude-table-data='alembic_version' \
  --exclude-table-data='alembic_version_*' \
  --no-owner \
  --no-acl \
  --format=plain \
  > /tmp/nihonjung_data_dump.sql

echo "Data dumped to /tmp/nihonjung_data_dump.sql"

echo "Restoring data to production database..."

# Restore to production
psql $PROD_DATABASE_URL < /tmp/nihonjung_data_dump.sql

echo "Data restored to production successfully!"

# Clean up
rm /tmp/nihonjung_data_dump.sql

echo "Done!"
