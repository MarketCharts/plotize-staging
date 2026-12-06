-- Marketing may read only the customer-facing subset of the plan policy.
CREATE FUNCTION plotize.public_plan_catalog() RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,plotize AS $$
 SELECT coalesce(jsonb_object_agg(p.plan, (
   SELECT jsonb_object_agg(entry.key, entry.value) FROM jsonb_each(p.limits) entry
   WHERE entry.key IN ('projects','storage','mp4','png','html','short_edge','long_edge',
                       'duration','fps','watermark','ai_title','ai_research')
 )), '{}'::jsonb)
 FROM plotize.plan_policy p
$$;
REVOKE ALL ON FUNCTION plotize.public_plan_catalog() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION plotize.public_plan_catalog() TO plotize_app;
