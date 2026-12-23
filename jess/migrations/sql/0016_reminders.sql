-- The wakes of conditions and reminders (jess.db.reminder_models), kept by the database from the rows they come from,
-- so every command and every undo moves them. Wakes aren't recorded: they are the time engine's own schedule.

-- A condition is checked while it hasn't fired: its wake is due at once when it is new, and moved on by each check
CREATE FUNCTION jess_condition_wake() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
DECLARE
    reminded uuid;
BEGIN
    IF NEW.fired_at IS NULL THEN
        INSERT INTO wakes (id, user_id, kind, condition_id, due_at)
        VALUES (uuidv7(), NEW.user_id, 'condition', NEW.id, now())
        ON CONFLICT (condition_id) DO NOTHING;
    ELSE
        DELETE FROM wakes WHERE condition_id = NEW.id;
    END IF;
    IF TG_OP = 'UPDATE' THEN
        SELECT item_id INTO reminded FROM reminders WHERE condition_id = NEW.id;
        IF reminded IS NOT NULL THEN
            PERFORM jess_sync_reminder_wakes(reminded);
        END IF;
    END IF;
    RETURN NULL;
END $$;

-- When a reminder next arrives, or NULL when it has nothing to arrive for:
-- - snoozed (In an hour, Tomorrow): then;
-- - at a time, or on a condition: once, at its time or when the condition fired;
-- - before it's due: days before the due date of the item's oldest open occurrence, once per occurrence, or of the
--   item itself, once per moment, at its local time, in the series' fixed zone or the home zone.
CREATE FUNCTION jess_reminder_moment(p_reminder uuid) RETURNS timestamptz
LANGUAGE plpgsql STABLE SET search_path = pg_catalog, public AS $$
DECLARE
    r reminders;
    occurrence uuid;
    day date;
    zone text;
    moment timestamptz;
BEGIN
    SELECT * INTO r FROM reminders WHERE id = p_reminder;
    IF NOT FOUND THEN
        RETURN NULL;
    ELSIF r.snoozed_until IS NOT NULL THEN
        RETURN r.snoozed_until;
    ELSIF r.kind = 'at' THEN
        RETURN CASE WHEN r.last_for IS NULL THEN r.at END;
    ELSIF r.kind = 'condition' THEN
        RETURN CASE WHEN r.last_for IS NULL THEN (SELECT fired_for FROM conditions WHERE id = r.condition_id) END;
    END IF;
    SELECT o.id, o.due_on, s.time_zone INTO occurrence, day, zone
    FROM occurrences o JOIN series s ON s.id = o.series_id
    WHERE s.item_id = r.item_id AND s.stopped_at IS NULL AND o.status = 'open'
    ORDER BY o.due_at, o.id
    LIMIT 1;
    IF occurrence IS NOT NULL AND occurrence = r.occurrence_id THEN
        RETURN NULL;
    ELSIF occurrence IS NULL THEN
        SELECT due INTO day FROM items WHERE id = r.item_id;
    END IF;
    IF day IS NULL THEN
        RETURN NULL;
    END IF;
    zone := coalesce(zone, (SELECT coalesce(home_time_zone, time_zone) FROM settings), 'UTC');
    moment := ((day - r.days_before) + r.time_of_day) AT TIME ZONE zone;
    RETURN CASE WHEN occurrence IS NOT NULL OR moment IS DISTINCT FROM r.last_for THEN moment END;
END $$;

-- The wakes of an item's reminders: at each one's moment, never before now (one set in the past comes at once, and
-- isn't late), none while the item is done, dropped, or Jess is paused on it. A wake already due keeps its time
CREATE FUNCTION jess_sync_reminder_wakes(p_item uuid) RETURNS void
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
DECLARE
    held boolean;
    r record;
    moment timestamptz;
BEGIN
    SELECT status IN ('done', 'dropped') OR jess_paused INTO held FROM items WHERE id = p_item;
    FOR r IN SELECT id, user_id FROM reminders WHERE item_id = p_item LOOP
        moment := CASE WHEN held IS FALSE THEN jess_reminder_moment(r.id) END;
        IF moment IS NULL THEN
            DELETE FROM wakes WHERE reminder_id = r.id;
        ELSE
            INSERT INTO wakes (id, user_id, kind, reminder_id, due_at)
            VALUES (uuidv7(), r.user_id, 'reminder', r.id, greatest(moment, now()))
            ON CONFLICT (reminder_id) DO UPDATE SET due_at = CASE
                WHEN wakes.due_at <= now() AND excluded.due_at <= now() THEN wakes.due_at
                ELSE excluded.due_at
            END;
        END IF;
    END LOOP;
END $$;

CREATE FUNCTION jess_reminder_wake_reminders() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
BEGIN
    PERFORM jess_sync_reminder_wakes(NEW.item_id);
    RETURN NULL;
END $$;

CREATE FUNCTION jess_reminder_wake_items() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
BEGIN
    PERFORM jess_sync_reminder_wakes(NEW.id);
    RETURN NULL;
END $$;

CREATE FUNCTION jess_reminder_wake_occurrences() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
DECLARE
    item uuid;
BEGIN
    SELECT item_id INTO item FROM series WHERE id = coalesce(NEW.series_id, OLD.series_id);
    IF item IS NOT NULL THEN
        PERFORM jess_sync_reminder_wakes(item);
    END IF;
    RETURN NULL;
END $$;

CREATE FUNCTION jess_reminder_wake_series() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
BEGIN
    PERFORM jess_sync_reminder_wakes(NEW.item_id);
    RETURN NULL;
END $$;

-- The home zone moved: every reminder before a due date moves with it
CREATE FUNCTION jess_reminder_wake_settings() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
DECLARE
    item uuid;
BEGIN
    FOR item IN SELECT DISTINCT item_id FROM reminders WHERE kind = 'before_due' LOOP
        PERFORM jess_sync_reminder_wakes(item);
    END LOOP;
    RETURN NULL;
END $$;

REVOKE ALL ON FUNCTION jess_condition_wake() FROM PUBLIC;
REVOKE ALL ON FUNCTION jess_sync_reminder_wakes(uuid) FROM PUBLIC;
-- Called by the triggers, as the account that writes
GRANT EXECUTE ON FUNCTION jess_sync_reminder_wakes(uuid) TO jess_app;
REVOKE ALL ON FUNCTION jess_reminder_wake_reminders() FROM PUBLIC;
REVOKE ALL ON FUNCTION jess_reminder_wake_items() FROM PUBLIC;
REVOKE ALL ON FUNCTION jess_reminder_wake_occurrences() FROM PUBLIC;
REVOKE ALL ON FUNCTION jess_reminder_wake_series() FROM PUBLIC;
REVOKE ALL ON FUNCTION jess_reminder_wake_settings() FROM PUBLIC;
REVOKE ALL ON FUNCTION jess_reminder_moment(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION jess_reminder_moment(uuid) TO jess_app;

CREATE TRIGGER condition_wake AFTER INSERT OR UPDATE OF fired_at ON conditions
    FOR EACH ROW EXECUTE FUNCTION jess_condition_wake();
CREATE TRIGGER reminder_wake AFTER INSERT OR UPDATE ON reminders
    FOR EACH ROW EXECUTE FUNCTION jess_reminder_wake_reminders();
CREATE TRIGGER reminder_wake_items AFTER UPDATE OF due, status, jess_paused ON items
    FOR EACH ROW WHEN (
        OLD.due IS DISTINCT FROM NEW.due OR OLD.status IS DISTINCT FROM NEW.status
        OR OLD.jess_paused IS DISTINCT FROM NEW.jess_paused
    )
    EXECUTE FUNCTION jess_reminder_wake_items();
CREATE TRIGGER reminder_wake_occurrences AFTER INSERT OR UPDATE OF status, due_on, due_at OR DELETE ON occurrences
    FOR EACH ROW EXECUTE FUNCTION jess_reminder_wake_occurrences();
CREATE TRIGGER reminder_wake_series AFTER INSERT OR UPDATE OF stopped_at ON series
    FOR EACH ROW EXECUTE FUNCTION jess_reminder_wake_series();
CREATE TRIGGER reminder_wake_settings AFTER INSERT OR UPDATE OF home_time_zone, time_zone ON settings
    FOR EACH ROW EXECUTE FUNCTION jess_reminder_wake_settings();
