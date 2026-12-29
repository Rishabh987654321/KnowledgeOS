-- Run with psql as an admin, once per database. Safe to repeat.
-- Reads DB_OWNER_PASSWORD, DB_APP_PASSWORD and DB_WORKER_PASSWORD from the environment.
\set ON_ERROR_STOP on
\getenv owner_password DB_OWNER_PASSWORD
\getenv app_password DB_APP_PASSWORD
\getenv worker_password DB_WORKER_PASSWORD

SELECT format('CREATE ROLE %I', name)
FROM unnest(ARRAY['knowledgeos_owner', 'knowledgeos_app', 'knowledgeos_worker']) AS name
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = name)
\gexec

ALTER ROLE knowledgeos_owner LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :'owner_password';
ALTER ROLE knowledgeos_app LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :'app_password';
ALTER ROLE knowledgeos_worker LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :'worker_password';

CREATE EXTENSION IF NOT EXISTS vector;
GRANT USAGE, CREATE ON SCHEMA public TO knowledgeos_owner;
GRANT USAGE ON SCHEMA public TO knowledgeos_app, knowledgeos_worker;
