-- Run with psql as an admin, once per database. Safe to repeat.
-- Reads DB_OWNER_PASSWORD, DB_APP_PASSWORD and DB_WORKER_PASSWORD from the environment.
\set ON_ERROR_STOP on
\getenv owner_password DB_OWNER_PASSWORD
\getenv app_password DB_APP_PASSWORD
\getenv worker_password DB_WORKER_PASSWORD

-- A new role is neither superuser nor allowed past row security. Naming those options here would
-- need a superuser, which hosted databases don't give, so they are checked instead.
SELECT format('CREATE ROLE %I LOGIN', name)
FROM unnest(ARRAY['knowledgeos_owner', 'knowledgeos_app', 'knowledgeos_worker']) AS name
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = name)
\gexec

ALTER ROLE knowledgeos_owner PASSWORD :'owner_password';
ALTER ROLE knowledgeos_app PASSWORD :'app_password';
ALTER ROLE knowledgeos_worker PASSWORD :'worker_password';

DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM pg_roles r
    WHERE r.rolname IN ('knowledgeos_owner', 'knowledgeos_app', 'knowledgeos_worker')
      AND (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole OR r.rolcreatedb OR NOT r.rolcanlogin
           OR EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member = r.oid))
  ) THEN
    RAISE EXCEPTION 'A KnowledgeOS role has more rights than it may have';
  END IF;
END $$;

CREATE EXTENSION IF NOT EXISTS vector;
GRANT USAGE, CREATE ON SCHEMA public TO knowledgeos_owner;
GRANT USAGE ON SCHEMA public TO knowledgeos_app, knowledgeos_worker;
