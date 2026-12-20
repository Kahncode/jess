-- The item rules that span rows (jess.db.item_models). Constraint triggers, deferred: the command layer checks them
-- when each command ends (jess.commands.layer), so a command may pass through a broken state, never end in one.

-- Changes to the shape of a user's items, parents and blocks links, happen one transaction at a time: two requests
-- can't build a loop together, as the second one checks what the first committed.
CREATE FUNCTION jess_lock_item_tree() RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended('jess.item_tree:' || coalesce(jess_user_id()::text, ''), 0));
END $$;

-- An item has an open wait exactly while its status is waiting
CREATE FUNCTION jess_check_wait(p_item uuid) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    item_status text;
BEGIN
    SELECT status INTO item_status FROM items WHERE id = p_item;
    IF FOUND AND (item_status = 'waiting')
        <> EXISTS (SELECT FROM waiting_on WHERE item_id = p_item AND closed_at IS NULL) THEN
        RAISE EXCEPTION 'An item has an open wait exactly while it waits' USING ERRCODE = 'JS004', HINT = 'wait';
    END IF;
END $$;

-- An item is never inside itself, however deep. Checked, under the tree lock, only when its parent changed: a new
-- item can't be anyone's parent yet, and taking the lock here, after the command's row locks, on every write of an item
-- would wait in the reverse order of ChangeParent, which takes it first, and deadlock with it.
CREATE FUNCTION jess_check_item() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.parent_id IS DISTINCT FROM NEW.parent_id
        AND EXISTS (SELECT FROM items WHERE id = NEW.id AND parent_id IS NOT NULL) THEN
        PERFORM jess_lock_item_tree();
        IF EXISTS (
            WITH RECURSIVE up(id) AS (
                SELECT parent_id FROM items WHERE id = NEW.id
                UNION SELECT i.parent_id FROM items i JOIN up ON i.id = up.id
            )
            SELECT FROM up WHERE id = NEW.id
        ) THEN
            RAISE EXCEPTION 'An item can''t be inside itself' USING ERRCODE = 'JS002', HINT = 'parent_loop';
        END IF;
    END IF;
    PERFORM jess_check_wait(NEW.id);
    RETURN NULL;
END $$;

CREATE FUNCTION jess_check_wait_row() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM jess_check_wait(coalesce(NEW.item_id, OLD.item_id));
    RETURN NULL;
END $$;

-- An item never blocks itself, however long the chain
CREATE FUNCTION jess_check_blocks() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM jess_lock_item_tree();
    IF EXISTS (SELECT FROM item_links WHERE id = NEW.id) AND EXISTS (
        WITH RECURSIVE ahead(id) AS (
            SELECT NEW.to_item_id
            UNION SELECT l.to_item_id FROM item_links l JOIN ahead ON l.from_item_id = ahead.id WHERE l.kind = 'blocks'
        )
        SELECT FROM ahead WHERE id = NEW.from_item_id
    ) THEN
        RAISE EXCEPTION 'An item can''t block itself' USING ERRCODE = 'JS003', HINT = 'blocks_loop';
    END IF;
    RETURN NULL;
END $$;

-- Every status change goes to the update log, an undo's included, with the actor and change set of the command
CREATE FUNCTION jess_log_status() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO item_events (user_id, item_id, kind, actor, change_set_id, from_status, to_status)
    VALUES (NEW.user_id, NEW.id, 'status', current_setting('jess.actor'),
            current_setting('jess.change_set_id')::uuid, OLD.status, NEW.status);
    RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER check_item AFTER INSERT OR UPDATE OF parent_id, status ON items
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION jess_check_item();
CREATE CONSTRAINT TRIGGER check_wait AFTER INSERT OR UPDATE OR DELETE ON waiting_on
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION jess_check_wait_row();
CREATE CONSTRAINT TRIGGER check_blocks AFTER INSERT OR UPDATE ON item_links
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.kind = 'blocks') EXECUTE FUNCTION jess_check_blocks();
-- Named to run after record_change, which refuses a write outside the command layer first
CREATE TRIGGER status_event AFTER UPDATE OF status ON items
    FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status) EXECUTE FUNCTION jess_log_status();
