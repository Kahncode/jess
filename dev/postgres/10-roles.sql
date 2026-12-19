-- The two accounts, with development-only passwords. Run once per PostgreSQL server: by the postgres image on its
-- first start (compose.dev.yaml), by the tests on their own server, or by hand on an installed PostgreSQL.
-- The owner runs the migrations and owns the tables; the app account (the API and the worker) only reads and writes
-- rows. Neither is a superuser.
DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'jess_owner') THEN
        CREATE ROLE jess_owner LOGIN PASSWORD 'jess_owner_dev';
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'jess_app') THEN
        CREATE ROLE jess_app LOGIN PASSWORD 'jess_app_dev';
    END IF;
END $$;
