CREATE TABLE plotize.render_limits (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
 concurrency int NOT NULL DEFAULT 4 CHECK(concurrency BETWEEN 2 AND 8),
 per_user int NOT NULL DEFAULT 5 CHECK(per_user BETWEEN 1 AND 20),
 backlog int NOT NULL DEFAULT 100 CHECK(backlog BETWEEN 1 AND 1000)
);
INSERT INTO plotize.render_limits DEFAULT VALUES;
REVOKE ALL ON plotize.render_limits FROM PUBLIC;

CREATE OR REPLACE FUNCTION plotize.enqueue_render(p_job text,p_project text,p_revision int,p_format text,p_version text)
 RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,plotize AS $$
DECLARE uid uuid := nullif(current_setting('plotize.user_id',true),'')::uuid;
 digest text; found_id text; approved_options jsonb; limits plotize.render_limits;
BEGIN
 PERFORM pg_advisory_xact_lock(724681003);
 SELECT * INTO limits FROM plotize.render_limits;
 SELECT r.sha256,r.spec->'export_settings' - 'renderer_path' INTO digest,approved_options
 FROM plotize.project_revisions r
 WHERE r.project_id=p_project AND r.revision=p_revision AND r.owner_id=uid;
 IF digest IS NULL THEN RAISE EXCEPTION 'Project unavailable' USING ERRCODE='P0002'; END IF;
 digest:=encode(sha256(convert_to(digest||':'||p_format||':'||p_version,'UTF8')),'hex');
 SELECT job_id INTO found_id FROM plotize.render_jobs
 WHERE owner_id=uid AND project_id=p_project AND project_revision=p_revision AND input_digest=digest
 AND renderer_version=p_version AND status IN ('queued','running','succeeded');
 IF found_id IS NOT NULL THEN RETURN found_id; END IF;
 IF (SELECT count(*) FROM plotize.render_jobs WHERE status IN ('queued','running'))>=limits.backlog
 OR (SELECT count(*) FROM plotize.render_jobs WHERE owner_id=uid AND status IN ('queued','running'))>=limits.per_user THEN
  RAISE EXCEPTION 'Render queue capacity reached' USING ERRCODE='53300'; END IF;
 INSERT INTO plotize.render_jobs(job_id,owner_id,project_id,project_revision,export_format,input_digest,renderer_version,options)
 VALUES(p_job,uid,p_project,p_revision,p_format,digest,p_version,coalesce(approved_options,'{}'));
 RETURN p_job;
END $$;

CREATE OR REPLACE FUNCTION plotize.claim_render(p_worker uuid,p_fence uuid,p_lane text,p_version text,p_timeout int)
 RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,plotize AS $$
DECLARE job plotize.render_jobs; document jsonb; limits plotize.render_limits;
BEGIN
 IF p_timeout NOT BETWEEN 10 AND 1800 OR p_lane NOT IN ('preview','export','all') THEN
  RAISE EXCEPTION 'Invalid worker bounds'; END IF;
 PERFORM pg_advisory_xact_lock(724681004);
 SELECT * INTO limits FROM plotize.render_limits;
 UPDATE plotize.render_jobs SET status=CASE WHEN attempts>=3 THEN 'failed' ELSE 'queued' END,
 fence=NULL,worker_id=NULL,lease_until=NULL,error_code='lease_expired',error_message='Worker interrupted; retrying.'
 WHERE status='running' AND (lease_until<clock_timestamp() OR deadline<clock_timestamp());
 UPDATE plotize.render_jobs SET finished_at=coalesce(finished_at,clock_timestamp()) WHERE status='failed' AND finished_at IS NULL;
 IF (SELECT count(*) FROM plotize.render_jobs WHERE status='running')>=limits.concurrency THEN RETURN NULL; END IF;
 SELECT j.* INTO job FROM plotize.render_jobs j WHERE status='queued' AND renderer_version=p_version
 AND (p_lane='all' OR (p_lane='preview' AND export_format='png') OR (p_lane='export' AND export_format<>'png'))
 AND (export_format='png' OR (SELECT count(*) FROM plotize.render_jobs r
     WHERE r.status='running' AND r.export_format<>'png')<limits.concurrency-1)
 ORDER BY (SELECT count(*) FROM plotize.render_jobs running WHERE running.owner_id=j.owner_id AND running.status='running'),
 (export_format='png') DESC,created_at,job_id FOR UPDATE OF j SKIP LOCKED LIMIT 1;
 IF NOT FOUND THEN RETURN NULL; END IF;
 UPDATE plotize.render_jobs SET status='running',attempts=attempts+1,worker_id=p_worker,fence=p_fence,
 started_at=clock_timestamp(),lease_until=clock_timestamp()+interval '30 seconds',
 deadline=clock_timestamp()+make_interval(secs=>p_timeout) WHERE job_id=job.job_id RETURNING * INTO job;
 SELECT spec INTO document FROM plotize.project_revisions WHERE project_id=job.project_id AND revision=job.project_revision AND owner_id=job.owner_id;
 RETURN to_jsonb(job)||jsonb_build_object('spec',document);
END $$;
