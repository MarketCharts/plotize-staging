-- Design originals share private object lifecycle and storage accounting.
ALTER TABLE plotize.import_sessions DROP CONSTRAINT import_sessions_kind_check;
ALTER TABLE plotize.import_sessions ADD CONSTRAINT import_sessions_kind_check
 CHECK (kind IN ('csv','csv-files','table','design-image'));

CREATE FUNCTION plotize.render_background_image(p_job text,p_worker uuid,p_fence uuid)
 RETURNS jsonb LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,plotize AS $$
 SELECT jsonb_build_object('key',f.object_key,'size',f.size_bytes,'sha256',f.sha256)
 FROM plotize.render_jobs j
 JOIN plotize.project_revisions r
   ON r.project_id=j.project_id AND r.revision=j.project_revision AND r.owner_id=j.owner_id
 JOIN plotize.import_sessions s ON s.project_id=j.project_id AND s.owner_id=j.owner_id
 JOIN plotize.uploaded_files f USING(session_id)
 WHERE j.job_id=p_job AND j.worker_id=p_worker AND j.fence=p_fence
 AND j.status='running' AND j.lease_until>clock_timestamp() AND j.deadline>clock_timestamp()
 AND s.kind='design-image' AND s.status='completed' AND f.status='ready'
 AND f.owner_id=j.owner_id AND f.content_type='image/png'
 AND replace(f.file_id::text,'-','')=r.spec#>>'{design_profile,background_image,asset,asset_id}'
 AND f.sha256=r.spec#>>'{design_profile,background_image,asset,sha256}'
$$;
REVOKE ALL ON FUNCTION plotize.render_background_image(text,uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION plotize.render_background_image(text,uuid,uuid) TO plotize_worker;
