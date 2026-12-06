CREATE TABLE plotize.import_sessions (
    session_id uuid PRIMARY KEY,
    owner_id uuid NOT NULL REFERENCES plotize.profiles(user_id),
    kind text NOT NULL CHECK (kind IN ('csv','csv-files','table')),
    status text NOT NULL DEFAULT 'staging'
        CHECK (status IN ('staging','ready','completed','rejected')),
    review jsonb,
    selection jsonb,
    project_id text,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL DEFAULT now() + interval '24 hours',
    UNIQUE (session_id,owner_id),
    FOREIGN KEY (project_id,owner_id) REFERENCES plotize.projects(project_id,owner_id)
        ON DELETE SET NULL (project_id)
);
CREATE TABLE plotize.uploaded_files (
    file_id uuid PRIMARY KEY,
    session_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    object_key text NOT NULL UNIQUE,
    filename text NOT NULL,
    ordinal integer NOT NULL,
    content_type text NOT NULL,
    size_bytes bigint NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 20971520),
    sha256 text NOT NULL CHECK (sha256 ~ '^[a-f0-9]{64}$'),
    status text NOT NULL DEFAULT 'staging' CHECK (status IN ('staging','ready','deleted')),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (session_id,owner_id)
        REFERENCES plotize.import_sessions(session_id,owner_id) ON DELETE CASCADE,
    CHECK (object_key = owner_id::text || '/imports/' || session_id::text || '/' || file_id::text)
);
CREATE INDEX uploaded_files_session ON plotize.uploaded_files(owner_id,session_id);
ALTER TABLE plotize.import_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE plotize.import_sessions FORCE ROW LEVEL SECURITY;
ALTER TABLE plotize.uploaded_files ENABLE ROW LEVEL SECURITY;
ALTER TABLE plotize.uploaded_files FORCE ROW LEVEL SECURITY;
CREATE POLICY own_session ON plotize.import_sessions TO plotize_app
    USING (owner_id = nullif(current_setting('plotize.user_id',true),'')::uuid)
    WITH CHECK (owner_id = nullif(current_setting('plotize.user_id',true),'')::uuid);
CREATE POLICY own_upload ON plotize.uploaded_files TO plotize_app
    USING (owner_id = nullif(current_setting('plotize.user_id',true),'')::uuid)
    WITH CHECK (owner_id = nullif(current_setting('plotize.user_id',true),'')::uuid);
REVOKE ALL ON plotize.import_sessions,plotize.uploaded_files FROM PUBLIC;
GRANT SELECT,INSERT ON plotize.import_sessions,plotize.uploaded_files TO plotize_app;
GRANT UPDATE(status,review,selection,project_id) ON plotize.import_sessions TO plotize_app;
GRANT UPDATE(status) ON plotize.uploaded_files TO plotize_app;
