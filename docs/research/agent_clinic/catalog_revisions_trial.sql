-- The history of agents and skills (docs/agent_clinic.md, package 2) as it was tried, not used by the app.
-- For schema.sql: no semicolons in comments, and the first revisions stay as they are (they run at every start)
CREATE TABLE IF NOT EXISTS catalog_revisions (
    id BIGSERIAL PRIMARY KEY,
    kind TEXT NOT NULL,                      -- 'persona' | 'skill'
    item_id INTEGER NOT NULL,                -- no FK: kept when the agent or skill is deleted
    action TEXT NOT NULL,                    -- 'first' | 'create' | 'update' | 'delete'
    state JSONB NOT NULL,                    -- the row, without its id, dates and place in the list
    changed JSONB,                           -- the names of the changed fields of an update
    user_id INTEGER,                         -- who, if the writer said so (app.user_id)
    reason TEXT,                             -- why, if the writer said so (app.reason)
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE OR REPLACE FUNCTION catalog_state(item JSONB)
RETURNS JSONB AS $$
    SELECT item - ARRAY['id', 'created_at', 'updated_at', 'sort_order']
$$ LANGUAGE sql IMMUTABLE;

CREATE OR REPLACE FUNCTION keep_catalog_revision()
RETURNS TRIGGER AS $$
DECLARE
    before JSONB := CASE WHEN TG_OP = 'INSERT' THEN NULL ELSE catalog_state(to_jsonb(OLD)) END;
    after JSONB := CASE WHEN TG_OP = 'DELETE' THEN NULL ELSE catalog_state(to_jsonb(NEW)) END;
    fields JSONB;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        SELECT jsonb_agg(n.key ORDER BY n.key) INTO fields FROM jsonb_each(after) n
        WHERE n.value IS DISTINCT FROM before -> n.key;
        IF fields IS NULL THEN
            RETURN NULL;
        END IF;
    END IF;
    INSERT INTO catalog_revisions (kind, item_id, action, state, changed, user_id, reason)
    VALUES (TG_ARGV[0], CASE WHEN TG_OP = 'DELETE' THEN OLD.id ELSE NEW.id END,
            CASE TG_OP WHEN 'INSERT' THEN 'create' ELSE lower(TG_OP) END,
            coalesce(after, before), fields,
            nullif(current_setting('app.user_id', true), '')::integer,
            nullif(current_setting('app.reason', true), ''));
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS keep_persona_revision ON personas;
CREATE TRIGGER keep_persona_revision AFTER INSERT OR UPDATE OR DELETE ON personas
    FOR EACH ROW EXECUTE FUNCTION keep_catalog_revision('persona');

DROP TRIGGER IF EXISTS keep_skill_revision ON skills;
CREATE TRIGGER keep_skill_revision AFTER INSERT OR UPDATE OR DELETE ON skills
    FOR EACH ROW EXECUTE FUNCTION keep_catalog_revision('skill');

INSERT INTO catalog_revisions (kind, item_id, action, state)
SELECT 'persona', p.id, 'first', catalog_state(to_jsonb(p)) FROM personas p
WHERE NOT EXISTS (SELECT 1 FROM catalog_revisions r WHERE r.kind = 'persona' AND r.item_id = p.id);

INSERT INTO catalog_revisions (kind, item_id, action, state)
SELECT 'skill', s.id, 'first', catalog_state(to_jsonb(s)) FROM skills s
WHERE NOT EXISTS (SELECT 1 FROM catalog_revisions r WHERE r.kind = 'skill' AND r.item_id = s.id);
