-- A new setup code (jess.access.setup_codes), stored as its hash: it replaces the one before, used or not, and starts
-- with no wrong try. Only through this function: the app account can't read or write setup_codes itself.
CREATE FUNCTION jess_new_setup_code(p_code_hash bytea, p_valid interval) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    INSERT INTO setup_codes (id, code_hash, created_at, expires_at, wrong_tries, used_at)
    VALUES (true, p_code_hash, now(), now() + p_valid, 0, NULL)
    ON CONFLICT (id) DO UPDATE SET code_hash = excluded.code_hash, created_at = excluded.created_at,
        expires_at = excluded.expires_at, wrong_tries = 0, used_at = NULL;
$$;
REVOKE ALL ON FUNCTION jess_new_setup_code(bytea, interval) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION jess_new_setup_code(bytea, interval) TO jess_app;

-- Try a setup code. The row is locked, so tries sent together count one after the other. `refused`: no code, a used
-- or expired one, or a wrong guess, which counts; `locked`: max_wrong wrong guesses, the last one included, so even the
-- right code is refused until a new one; `ok`: it is now used, and user_id is the instance's user, null before the
-- first passkey. Knowing the code is what gives it.
CREATE FUNCTION jess_redeem_setup_code(p_code_hash bytea, p_max_wrong integer, OUT outcome text, OUT user_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE
    code setup_codes%ROWTYPE;
BEGIN
    SELECT * INTO code FROM setup_codes WHERE id FOR UPDATE;
    IF NOT FOUND OR code.used_at IS NOT NULL OR code.expires_at <= now() THEN
        outcome := 'refused';
    ELSIF code.wrong_tries >= p_max_wrong THEN
        outcome := 'locked';
    ELSIF code.code_hash <> p_code_hash THEN
        UPDATE setup_codes SET wrong_tries = wrong_tries + 1 WHERE id RETURNING wrong_tries INTO code.wrong_tries;
        outcome := CASE WHEN code.wrong_tries >= p_max_wrong THEN 'locked' ELSE 'refused' END;
    ELSE
        UPDATE setup_codes SET used_at = now() WHERE id;
        outcome := 'ok';
        user_id := (SELECT id FROM users);
    END IF;
END $$;
REVOKE ALL ON FUNCTION jess_redeem_setup_code(bytea, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION jess_redeem_setup_code(bytea, integer) TO jess_app;

-- The user a passkey belongs to, by its credential id, before any user is set: the signature, checked next against
-- the passkey's public key, is what signs in.
CREATE FUNCTION jess_passkey_user(p_credential_id bytea) RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
RETURN (SELECT user_id FROM passkeys WHERE credential_id = p_credential_id);
REVOKE ALL ON FUNCTION jess_passkey_user(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION jess_passkey_user(bytea) TO jess_app;

-- The last passkey can't be removed. Removals of one user's passkeys take a lock in turn, so of two sent together the
-- second counts what the first left once it committed: both can't remove the last two.
CREATE FUNCTION jess_keep_one_passkey() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended('jess.passkeys:' || OLD.user_id::text, 0));
    IF NOT EXISTS (SELECT 1 FROM passkeys WHERE user_id = OLD.user_id) THEN
        RAISE EXCEPTION 'The last passkey can''t be removed' USING ERRCODE = 'JS002';
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER keep_one_passkey AFTER DELETE ON passkeys FOR EACH ROW EXECUTE FUNCTION jess_keep_one_passkey();
