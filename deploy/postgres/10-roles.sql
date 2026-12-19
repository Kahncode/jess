-- Jess's two accounts, with the passwords of the secret files Compose mounts (config/secrets/). Run by the postgres
-- image on its first start only, as the superuser, over the container's socket.
-- The owner runs the migrations and owns the tables; the app account (the API and the worker) only reads and writes
-- rows. Neither is a superuser.
\set owner_password `cat /run/secrets/db_owner_password`
\set app_password `cat /run/secrets/db_app_password`

-- An empty or short password file stops the first start, instead of creating an account anyone can guess
SELECT set_config('jess.passwords_ok', (length(:'owner_password') >= 16 AND length(:'app_password') >= 16)::text, false);
DO $$ BEGIN
    IF NOT current_setting('jess.passwords_ok')::boolean THEN
        RAISE EXCEPTION 'The passwords in config/secrets/db_owner_password and db_app_password must be 16 characters or more';
    END IF;
END $$;

CREATE ROLE jess_owner LOGIN PASSWORD :'owner_password';
CREATE ROLE jess_app LOGIN PASSWORD :'app_password';
