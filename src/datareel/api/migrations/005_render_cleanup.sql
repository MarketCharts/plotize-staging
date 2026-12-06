CREATE FUNCTION plotize.render_cleanup_candidates(p_limit int) RETURNS SETOF text
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,plotize AS $$ BEGIN
 IF p_limit NOT BETWEEN 1 AND 25 THEN RAISE EXCEPTION 'Invalid cleanup bound'; END IF;
 DELETE FROM plotize.render_artifacts a WHERE a.artifact_id IN (
  SELECT old.artifact_id FROM plotize.render_artifacts old
  JOIN plotize.render_jobs j USING(job_id,owner_id)
  WHERE old.status='staging' AND old.created_at<now()-interval '1 hour'
  AND (j.status<>'running' OR j.fence IS DISTINCT FROM old.fence)
  LIMIT p_limit FOR UPDATE OF old SKIP LOCKED);
 RETURN QUERY SELECT g.object_key FROM plotize.render_garbage g
 ORDER BY g.created_at LIMIT p_limit;
END $$;
CREATE FUNCTION plotize.render_cleanup_ack(p_key text) RETURNS void
 LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,plotize AS $$
 DELETE FROM plotize.render_garbage WHERE object_key=p_key;
$$;
REVOKE ALL ON FUNCTION plotize.render_cleanup_candidates(int),plotize.render_cleanup_ack(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION plotize.render_cleanup_candidates(int),plotize.render_cleanup_ack(text) TO plotize_worker;
