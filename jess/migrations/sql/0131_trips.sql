-- Where you are (jess.db.trip_models): the rule of `jess.commands.zones.YourClock`, in the database.

-- The time zone you are in at a moment: that of the trip that began last, else home's, else the device's
CREATE FUNCTION jess_zone_at(p_at timestamptz) RETURNS text
LANGUAGE sql STABLE SET search_path = pg_catalog, public AS $$
    SELECT coalesce(
        (
            SELECT time_zone FROM trips
            WHERE NOT home_time AND starts_at <= p_at AND (ends_at IS NULL OR ends_at > p_at)
            ORDER BY starts_at DESC, ends_at DESC NULLS FIRST, time_zone DESC
            LIMIT 1
        ),
        (SELECT coalesce(home_time_zone, time_zone) FROM settings),
        'UTC'
    );
$$;

-- The first moment your clock says a local time, or the jump over it when you travel past it
CREATE FUNCTION jess_your_moment(p_local timestamp) RETURNS timestamptz
LANGUAGE plpgsql STABLE SET search_path = pg_catalog, public AS $$
DECLARE
    begins timestamptz := '-infinity';
    turn timestamptz;
    moment timestamptz;
BEGIN
    FOR turn IN
        SELECT starts_at FROM trips WHERE NOT home_time
        UNION SELECT ends_at FROM trips WHERE NOT home_time AND ends_at IS NOT NULL
        UNION SELECT 'infinity'
        ORDER BY 1
    LOOP
        moment := p_local AT TIME ZONE jess_zone_at(begins);
        IF moment < turn THEN
            RETURN greatest(moment, begins);
        END IF;
        begins := turn;
    END LOOP;
    RETURN moment;
END $$;

-- The day a moment is on, where you are then
CREATE FUNCTION jess_your_day(p_at timestamptz) RETURNS date
LANGUAGE sql STABLE SET search_path = pg_catalog, public AS $$
    SELECT (p_at AT TIME ZONE jess_zone_at(p_at))::date;
$$;

-- As in 0016, but a reminder before a due date comes at its local time where you will be, and once for that time: a
-- trip that moves the moment never brings it again
CREATE OR REPLACE FUNCTION jess_reminder_moment(p_reminder uuid) RETURNS timestamptz
LANGUAGE plpgsql STABLE SET search_path = pg_catalog, public AS $$
DECLARE
    r reminders;
    occurrence uuid;
    day date;
    fixed text;
    local timestamp;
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
    SELECT o.id, o.due_on, s.time_zone INTO occurrence, day, fixed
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
    local := (day - r.days_before) + r.time_of_day;
    IF occurrence IS NULL AND local = r.last_local THEN
        RETURN NULL;
    END IF;
    RETURN CASE WHEN fixed IS NULL THEN jess_your_moment(local) ELSE local AT TIME ZONE fixed END;
END $$;

-- A trip began, ended or changed: every reminder before a due date moves with it
CREATE TRIGGER reminder_wake_trips AFTER INSERT OR UPDATE OR DELETE ON trips
    FOR EACH ROW EXECUTE FUNCTION jess_reminder_wake_settings();

REVOKE ALL ON FUNCTION jess_zone_at(timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION jess_your_moment(timestamp) FROM PUBLIC;
REVOKE ALL ON FUNCTION jess_your_day(timestamptz) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION jess_zone_at(timestamptz) TO jess_app;
GRANT EXECUTE ON FUNCTION jess_your_moment(timestamp) TO jess_app;
GRANT EXECUTE ON FUNCTION jess_your_day(timestamptz) TO jess_app;
