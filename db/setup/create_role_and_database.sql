-- One-time setup, run as the PostgreSQL superuser (postgres) with psql:
--   & "C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -f db/setup/create_role_and_database.sql
-- Then set the password interactively (it is never written in a file):
--   & "C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -c "\password hw_app"
-- See docs/adr/0003-catalog-database-native-postgresql.md.

-- Login role used by the application; no superuser, no role or database creation rights.
CREATE ROLE hw_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;

-- UTF-8 is required for Arabic product descriptions.
-- hw_app owns the database, so the migration script can create tables in it.
CREATE DATABASE hw_store OWNER hw_app ENCODING 'UTF8' TEMPLATE template0;
