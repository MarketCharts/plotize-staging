-- Read only images referenced by a currently leased, immutable snapshot.
CREATE FUNCTION plotize.render_design_image(
 p_job text,p_worker uuid,p_fence uuid,p_asset text
) RETURNS jsonb LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,plotize AS $$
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
 AND replace(f.file_id::text,'-','')=p_asset
 AND (
   (
     r.spec#>>'{design_profile,background_image,asset,asset_id}'=p_asset
     AND r.spec#>>'{design_profile,background_image,asset,sha256}'=f.sha256
   ) OR (
     r.spec#>>'{chart_spec,chart_type}'='line' AND EXISTS (
       SELECT 1 FROM jsonb_each(coalesce(r.spec#>'{design_profile,series_styles}','{}'))
       WHERE value#>>'{icon,asset,asset_id}'=p_asset
       AND value#>>'{icon,asset,sha256}'=f.sha256
       AND value#>>'{icon,visible}' IS DISTINCT FROM 'false'
     )
   )
 )
$$;
REVOKE ALL ON FUNCTION plotize.render_design_image(text,uuid,uuid,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION plotize.render_design_image(text,uuid,uuid,text) TO plotize_worker;
