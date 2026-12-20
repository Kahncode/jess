-- The user the transaction acts for (jess.db.user), or null: row-level security compares every user_id with it
CREATE FUNCTION jess_user_id() RETURNS uuid LANGUAGE sql STABLE
    RETURN nullif(current_setting('jess.user_id', true), '')::uuid;

-- The user of a sign-in session, by its token's hash, if it was used within max_idle; and the session marked used
-- now (at most once a minute, and never in a read-only transaction). It runs as the owner, so it finds the session
-- before any user is set: knowing the token is what signs in.
CREATE FUNCTION jess_signed_in_user(p_token_hash bytea, p_max_idle interval) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE
    found_user uuid;
    last_used timestamptz;
BEGIN
    SELECT user_id, last_used_at INTO found_user, last_used FROM sessions WHERE token_hash = p_token_hash;
    IF found_user IS NULL OR last_used <= now() - p_max_idle THEN
        RETURN NULL;
    END IF;
    IF last_used < now() - interval '1 minute' AND current_setting('transaction_read_only') = 'off' THEN
        UPDATE sessions SET last_used_at = now() WHERE token_hash = p_token_hash;
    END IF;
    RETURN found_user;
END $$;
REVOKE ALL ON FUNCTION jess_signed_in_user(bytea, interval) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION jess_signed_in_user(bytea, interval) TO jess_app;

-- The command layer's trigger (jess.commands), on every table commands write. Outside a command (no change set set in
-- jess.change_set_id), it refuses the write. Inside one, it records the row's values before and after the change set:
-- several writes to one row merge into one change, from the row as it was before the change set to the row as it is.
-- It runs as the owner, so changes stay append-only for the app account.
CREATE FUNCTION jess_record_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE
    change_set uuid := nullif(current_setting('jess.change_set_id', true), '')::uuid;
    old_row jsonb := CASE WHEN TG_OP <> 'INSERT' THEN to_jsonb(OLD) END;
    new_row jsonb := CASE WHEN TG_OP <> 'DELETE' THEN to_jsonb(NEW) END;
    row_key uuid := (coalesce(new_row, old_row) ->> TG_ARGV[0])::uuid;
    prior changes%ROWTYPE;
    original jsonb;
    before_values jsonb;
    after_values jsonb;
BEGIN
    IF change_set IS NULL THEN
        RAISE EXCEPTION 'A write to % outside the command layer', TG_TABLE_NAME USING ERRCODE = 'JS001';
    END IF;
    SELECT * INTO prior FROM changes
        WHERE change_set_id = change_set AND table_name = TG_TABLE_NAME AND row_id = row_key FOR UPDATE;
    IF NOT FOUND THEN
        original := old_row;
    ELSIF prior.before IS NULL THEN
        original := NULL;
    ELSIF prior.after IS NULL THEN
        original := prior.before;
    ELSE
        original := old_row || prior.before;
    END IF;

    IF original IS NULL THEN
        after_values := new_row;
    ELSIF new_row IS NULL THEN
        before_values := original;
    ELSE
        SELECT jsonb_object_agg(o.key, o.value), jsonb_object_agg(o.key, new_row -> o.key)
            INTO before_values, after_values
            FROM jsonb_each(original) o WHERE o.value IS DISTINCT FROM new_row -> o.key;
    END IF;

    IF prior.id IS NOT NULL THEN
        DELETE FROM changes WHERE id = prior.id;
    END IF;
    IF before_values IS NOT NULL OR after_values IS NOT NULL THEN
        INSERT INTO changes (id, change_set_id, user_id, table_name, row_id, before, after)
        VALUES (coalesce(prior.id, uuidv7()), change_set, jess_user_id(), TG_TABLE_NAME, row_key, before_values, after_values);
    END IF;
    RETURN NULL;
END $$;
