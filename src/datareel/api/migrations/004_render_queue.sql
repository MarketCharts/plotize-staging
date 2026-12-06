-- The migration owner is the trusted SECURITY DEFINER boundary, never app/worker.
DO $$ BEGIN
 IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname=current_user AND (rolsuper OR rolbypassrls)) THEN
  RAISE EXCEPTION 'Queue migration requires a trusted BYPASSRLS migration owner';
 END IF;
 IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname='plotize_worker') THEN
  CREATE ROLE plotize_worker NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;
 END IF;
 IF EXISTS(SELECT FROM pg_roles WHERE rolname='plotize_worker' AND
   (rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
   OR EXISTS(SELECT FROM pg_auth_members WHERE member=(SELECT oid FROM pg_roles WHERE rolname='plotize_worker')) THEN
  RAISE EXCEPTION 'Unsafe existing worker role';
 END IF;
END $$;
CREATE TABLE plotize.render_jobs (
 job_id text PRIMARY KEY, owner_id uuid NOT NULL,
 project_id text NOT NULL, project_revision int NOT NULL,
 export_format text NOT NULL CHECK(export_format IN ('png','html','mp4')),
 status text NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','running','succeeded','failed','cancelled')),
 input_digest text NOT NULL, renderer_version text NOT NULL, options jsonb NOT NULL DEFAULT '{}',
 created_at timestamptz NOT NULL DEFAULT now(), started_at timestamptz, finished_at timestamptz,
 attempts int NOT NULL DEFAULT 0 CHECK(attempts BETWEEN 0 AND 3),
 worker_id uuid, fence uuid, lease_until timestamptz, deadline timestamptz,
 stdout text NOT NULL DEFAULT '', stderr text NOT NULL DEFAULT '', exit_code int,
 duration_seconds double precision, artifact_id text, error_code text, error_message text,
 UNIQUE(job_id,owner_id),
 FOREIGN KEY(project_id,project_revision) REFERENCES plotize.project_revisions(project_id,revision) ON DELETE CASCADE,
 FOREIGN KEY(project_id,owner_id) REFERENCES plotize.projects(project_id,owner_id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX render_dedup ON plotize.render_jobs(owner_id,project_id,project_revision,input_digest,renderer_version)
 WHERE status IN ('queued','running','succeeded');
CREATE INDEX render_claim ON plotize.render_jobs(status,created_at);
CREATE TABLE plotize.render_artifacts (
 artifact_id text PRIMARY KEY, job_id text NOT NULL, owner_id uuid NOT NULL,
 object_key text NOT NULL UNIQUE, size_bytes bigint NOT NULL CHECK(size_bytes BETWEEN 1 AND 268435456),
 sha256 text NOT NULL CHECK(sha256 ~ '^[a-f0-9]{64}$'),
 fence uuid NOT NULL, status text NOT NULL DEFAULT 'staging' CHECK(status IN ('staging','ready')),
 created_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY(job_id,owner_id) REFERENCES plotize.render_jobs(job_id,owner_id) ON DELETE CASCADE
);
CREATE TABLE plotize.render_garbage (
 object_key text PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE FUNCTION plotize.render_gc_trigger() RETURNS trigger LANGUAGE plpgsql
 SECURITY DEFINER SET search_path=pg_catalog,plotize AS $$ BEGIN
 INSERT INTO plotize.render_garbage(object_key) VALUES(OLD.object_key) ON CONFLICT DO NOTHING;
 RETURN OLD; END $$;
CREATE TRIGGER retain_deleted_object BEFORE DELETE ON plotize.render_artifacts
 FOR EACH ROW EXECUTE FUNCTION plotize.render_gc_trigger();
ALTER TABLE plotize.render_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE plotize.render_jobs FORCE ROW LEVEL SECURITY;
ALTER TABLE plotize.render_artifacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE plotize.render_artifacts FORCE ROW LEVEL SECURITY;
CREATE POLICY own_render_job ON plotize.render_jobs TO plotize_app
 USING(owner_id=nullif(current_setting('plotize.user_id',true),'')::uuid);
CREATE POLICY own_render_artifact ON plotize.render_artifacts TO plotize_app
 USING(owner_id=nullif(current_setting('plotize.user_id',true),'')::uuid AND status='ready');
REVOKE ALL ON plotize.render_jobs,plotize.render_artifacts,plotize.render_garbage FROM PUBLIC;
GRANT SELECT ON plotize.render_jobs,plotize.render_artifacts TO plotize_app;
GRANT USAGE ON SCHEMA plotize TO plotize_worker;

CREATE FUNCTION plotize.enqueue_render(p_job text,p_project text,p_revision int,p_format text,p_version text)
 RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,plotize AS $$
DECLARE uid uuid := nullif(current_setting('plotize.user_id',true),'')::uuid;
 digest text; found_id text;
BEGIN
 PERFORM pg_advisory_xact_lock(724681003);
 SELECT r.sha256 INTO digest FROM plotize.project_revisions r
 WHERE r.project_id=p_project AND r.revision=p_revision AND r.owner_id=uid;
 IF digest IS NULL THEN RAISE EXCEPTION 'Project unavailable' USING ERRCODE='P0002'; END IF;
 digest:=encode(sha256(convert_to(digest||':'||p_format||':'||p_version,'UTF8')),'hex');
 SELECT job_id INTO found_id FROM plotize.render_jobs
 WHERE owner_id=uid AND project_id=p_project AND project_revision=p_revision AND input_digest=digest
 AND renderer_version=p_version AND status IN ('queued','running','succeeded');
 IF found_id IS NOT NULL THEN RETURN found_id; END IF;
 IF (SELECT count(*) FROM plotize.render_jobs WHERE status IN ('queued','running'))>=100
 OR (SELECT count(*) FROM plotize.render_jobs WHERE owner_id=uid AND status IN ('queued','running'))>=5 THEN
  RAISE EXCEPTION 'Render queue capacity reached' USING ERRCODE='53300'; END IF;
 INSERT INTO plotize.render_jobs(job_id,owner_id,project_id,project_revision,export_format,input_digest,renderer_version)
 VALUES(p_job,uid,p_project,p_revision,p_format,digest,p_version);
 RETURN p_job;
END $$;

CREATE FUNCTION plotize.cancel_render(p_job text) RETURNS boolean LANGUAGE plpgsql
 SECURITY DEFINER SET search_path=pg_catalog,plotize AS $$ BEGIN
 UPDATE plotize.render_jobs SET status='cancelled',finished_at=clock_timestamp(),fence=NULL,lease_until=NULL
 WHERE job_id=p_job AND owner_id=nullif(current_setting('plotize.user_id',true),'')::uuid
 AND status IN ('queued','running');
 RETURN FOUND; END $$;

CREATE FUNCTION plotize.claim_render(p_worker uuid,p_fence uuid,p_lane text,p_version text,p_timeout int)
 RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,plotize AS $$
DECLARE job plotize.render_jobs; document jsonb;
BEGIN
 IF p_timeout NOT BETWEEN 10 AND 1800 OR p_lane NOT IN ('preview','export','all') THEN
  RAISE EXCEPTION 'Invalid worker bounds'; END IF;
 PERFORM pg_advisory_xact_lock(724681004);
 UPDATE plotize.render_jobs SET status=CASE WHEN attempts>=3 THEN 'failed' ELSE 'queued' END,
 fence=NULL,worker_id=NULL,lease_until=NULL,error_code='lease_expired',error_message='Worker interrupted; retrying.'
 WHERE status='running' AND (lease_until<clock_timestamp() OR deadline<clock_timestamp());
 UPDATE plotize.render_jobs SET finished_at=coalesce(finished_at,clock_timestamp()) WHERE status='failed' AND finished_at IS NULL;
 IF (SELECT count(*) FROM plotize.render_jobs WHERE status='running')>=4 THEN RETURN NULL; END IF;
 SELECT j.* INTO job FROM plotize.render_jobs j WHERE status='queued' AND renderer_version=p_version
 AND (p_lane='all' OR (p_lane='preview' AND export_format='png') OR (p_lane='export' AND export_format<>'png'))
 ORDER BY (SELECT count(*) FROM plotize.render_jobs running WHERE running.owner_id=j.owner_id AND running.status='running'),
 (export_format='png') DESC,created_at,job_id FOR UPDATE OF j SKIP LOCKED LIMIT 1;
 IF NOT FOUND THEN RETURN NULL; END IF;
 UPDATE plotize.render_jobs SET status='running',attempts=attempts+1,worker_id=p_worker,fence=p_fence,
 started_at=clock_timestamp(),lease_until=clock_timestamp()+interval '30 seconds',
 deadline=clock_timestamp()+make_interval(secs=>p_timeout) WHERE job_id=job.job_id RETURNING * INTO job;
 SELECT spec INTO document FROM plotize.project_revisions WHERE project_id=job.project_id AND revision=job.project_revision AND owner_id=job.owner_id;
 RETURN to_jsonb(job)||jsonb_build_object('spec',document);
END $$;

CREATE FUNCTION plotize.renew_render(p_job text,p_worker uuid,p_fence uuid) RETURNS boolean
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,plotize AS $$ BEGIN
 UPDATE plotize.render_jobs SET lease_until=least(deadline,clock_timestamp()+interval '30 seconds')
 WHERE job_id=p_job AND worker_id=p_worker AND fence=p_fence AND status='running'
 AND lease_until>clock_timestamp() AND deadline>clock_timestamp(); RETURN FOUND; END $$;

CREATE FUNCTION plotize.stage_render(p_job text,p_worker uuid,p_fence uuid,p_artifact text,p_size bigint,p_sha text)
 RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,plotize AS $$
DECLARE job plotize.render_jobs; key text;
BEGIN
 SELECT * INTO job FROM plotize.render_jobs WHERE job_id=p_job AND worker_id=p_worker AND fence=p_fence
 AND status='running' AND lease_until>clock_timestamp() AND deadline>clock_timestamp() FOR UPDATE;
 IF NOT FOUND THEN RETURN NULL; END IF;
 key:=job.owner_id::text||'/renders/'||job.job_id||'/'||p_fence::text||'/'||p_artifact;
 INSERT INTO plotize.render_artifacts(artifact_id,job_id,owner_id,object_key,size_bytes,sha256,fence)
 VALUES(p_artifact,p_job,job.owner_id,key,p_size,p_sha,p_fence);
 RETURN key;
END $$;

CREATE FUNCTION plotize.finish_render(p_job text,p_worker uuid,p_fence uuid,p_artifact text,p_success boolean,p_duration float8)
 RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,plotize AS $$
DECLARE job plotize.render_jobs;
BEGIN
 SELECT * INTO job FROM plotize.render_jobs WHERE job_id=p_job AND worker_id=p_worker AND fence=p_fence
 AND status='running' AND lease_until>clock_timestamp() AND deadline>clock_timestamp() FOR UPDATE;
 IF NOT FOUND THEN RETURN FALSE; END IF;
 IF p_success THEN
  UPDATE plotize.render_artifacts SET status='ready' WHERE artifact_id=p_artifact AND job_id=p_job AND fence=p_fence;
  IF NOT FOUND THEN RAISE EXCEPTION 'Artifact was not staged'; END IF;
 END IF;
 UPDATE plotize.render_jobs SET status=CASE WHEN p_success THEN 'succeeded' WHEN attempts<3 THEN 'queued' ELSE 'failed' END,
 artifact_id=CASE WHEN p_success THEN p_artifact END,duration_seconds=p_duration,
 exit_code=CASE WHEN p_success THEN 0 ELSE 1 END,finished_at=CASE WHEN p_success OR attempts>=3 THEN clock_timestamp() END,
 error_code=CASE WHEN NOT p_success THEN 'render_failed' END,
 error_message=CASE WHEN NOT p_success THEN 'Rendering failed. Retry or review worker diagnostics.' END,
 lease_until=NULL,fence=NULL WHERE job_id=p_job;
 RETURN TRUE;
END $$;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA plotize FROM PUBLIC;
GRANT EXECUTE ON FUNCTION plotize.enqueue_render(text,text,int,text,text),plotize.cancel_render(text) TO plotize_app;
GRANT EXECUTE ON FUNCTION plotize.claim_render(uuid,uuid,text,text,int),plotize.renew_render(text,uuid,uuid),
 plotize.stage_render(text,uuid,uuid,text,bigint,text),plotize.finish_render(text,uuid,uuid,text,boolean,float8) TO plotize_worker;
