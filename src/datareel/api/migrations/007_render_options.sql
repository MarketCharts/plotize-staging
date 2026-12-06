-- Correct JSONB operator precedence without editing an applied migration.
CREATE OR REPLACE FUNCTION plotize.enqueue_render(p_job text,p_project text,p_revision int,p_format text,p_version text)
 RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,plotize AS $$
DECLARE uid uuid := nullif(current_setting('plotize.user_id',true),'')::uuid;
 digest text; found_id text; approved_options jsonb; limits plotize.render_limits;
BEGIN
 PERFORM pg_advisory_xact_lock(724681003);
 SELECT * INTO limits FROM plotize.render_limits;
 SELECT r.sha256,(r.spec->'export_settings') - 'renderer_path' INTO digest,approved_options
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
