-- Run only through the explicit administrator migration command.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'plotize_app') THEN
        CREATE ROLE plotize_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS;
    END IF;
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'plotize_app'
        AND (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication))
        OR EXISTS (SELECT FROM pg_auth_members
            WHERE member = (SELECT oid FROM pg_roles WHERE rolname = 'plotize_app')) THEN
        RAISE EXCEPTION 'plotize_app must be an unprivileged, independent role';
    END IF;
END $$;

CREATE TABLE plotize.profiles (
    user_id uuid PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE plotize.projects (
    project_id text PRIMARY KEY CHECK (project_id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$'),
    owner_id uuid NOT NULL REFERENCES plotize.profiles(user_id),
    title text NOT NULL,
    current_revision integer NOT NULL CHECK (current_revision > 0),
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    UNIQUE (project_id, owner_id)
);
CREATE INDEX projects_owner_updated ON plotize.projects(owner_id, updated_at DESC, project_id);
CREATE TABLE plotize.project_revisions (
    project_id text NOT NULL,
    owner_id uuid NOT NULL,
    revision integer NOT NULL CHECK (revision > 0),
    spec jsonb NOT NULL CHECK (jsonb_typeof(spec) = 'object'
        AND spec->>'project_id' = project_id),
    sha256 text NOT NULL CHECK (sha256 ~ '^[a-f0-9]{64}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, revision),
    FOREIGN KEY (project_id, owner_id) REFERENCES plotize.projects(project_id, owner_id)
        ON DELETE CASCADE
);
ALTER TABLE plotize.projects ADD CONSTRAINT current_snapshot_exists
    FOREIGN KEY (project_id, current_revision)
    REFERENCES plotize.project_revisions(project_id, revision)
    DEFERRABLE INITIALLY DEFERRED;

CREATE FUNCTION plotize.guard_project_identity() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NEW.project_id IS DISTINCT FROM OLD.project_id
        OR NEW.owner_id IS DISTINCT FROM OLD.owner_id
        OR NEW.created_at IS DISTINCT FROM OLD.created_at
        OR NEW.current_revision <> OLD.current_revision + 1 THEN
        RAISE EXCEPTION 'Project identity is immutable; revisions advance by one';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER immutable_project_identity BEFORE UPDATE ON plotize.projects
    FOR EACH ROW EXECUTE FUNCTION plotize.guard_project_identity();
CREATE FUNCTION plotize.guard_revision() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    RAISE EXCEPTION 'Revision snapshots are immutable';
END $$;
CREATE TRIGGER immutable_snapshot BEFORE UPDATE ON plotize.project_revisions
    FOR EACH ROW EXECUTE FUNCTION plotize.guard_revision();

ALTER TABLE plotize.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE plotize.profiles FORCE ROW LEVEL SECURITY;
ALTER TABLE plotize.projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE plotize.projects FORCE ROW LEVEL SECURITY;
ALTER TABLE plotize.project_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE plotize.project_revisions FORCE ROW LEVEL SECURITY;
CREATE POLICY own_profile ON plotize.profiles TO plotize_app
    USING (user_id = nullif(current_setting('plotize.user_id', true), '')::uuid)
    WITH CHECK (user_id = nullif(current_setting('plotize.user_id', true), '')::uuid);
CREATE POLICY own_project ON plotize.projects TO plotize_app
    USING (owner_id = nullif(current_setting('plotize.user_id', true), '')::uuid)
    WITH CHECK (owner_id = nullif(current_setting('plotize.user_id', true), '')::uuid);
CREATE POLICY own_revision ON plotize.project_revisions TO plotize_app
    USING (owner_id = nullif(current_setting('plotize.user_id', true), '')::uuid)
    WITH CHECK (owner_id = nullif(current_setting('plotize.user_id', true), '')::uuid);

REVOKE ALL ON SCHEMA plotize FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA plotize FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA plotize FROM PUBLIC;
GRANT USAGE ON SCHEMA plotize TO plotize_app;
GRANT SELECT, INSERT ON plotize.profiles TO plotize_app;
GRANT SELECT, INSERT, DELETE ON plotize.projects TO plotize_app;
GRANT UPDATE (title, current_revision, updated_at) ON plotize.projects TO plotize_app;
GRANT SELECT, INSERT ON plotize.project_revisions TO plotize_app;
