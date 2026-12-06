-- Hosted policy lives outside portable project documents and browser claims.
CREATE TABLE plotize.plan_policy (
  plan text PRIMARY KEY CHECK (plan IN ('free','pro')),
  version integer NOT NULL CHECK (version > 0),
  limits jsonb NOT NULL
);
INSERT INTO plotize.plan_policy VALUES
 ('free',1,'{"projects":5,"mp4":3,"short_edge":720,"long_edge":1280,"duration":30,"fps":30,"watermark":true,"ai_research":3,"ai_title":10,"storage":100000000,"png":500,"html":50,"active_jobs":3,"render_attempts_day":100,"revision_count":2000,"revision_bytes":250000000,"upload_bytes":20971520,"ai_rate":6,"ai_active":1,"ai_day":500000,"ai_month":2000000}'),
 ('pro',1,'{"projects":100,"mp4":50,"short_edge":1080,"long_edge":1920,"duration":120,"fps":60,"watermark":false,"ai_research":30,"ai_title":200,"storage":2000000000,"png":3000,"html":500,"active_jobs":5,"render_attempts_day":400,"revision_count":10000,"revision_bytes":2000000000,"upload_bytes":20971520,"ai_rate":12,"ai_active":2,"ai_day":2000000,"ai_month":20000000}');
CREATE TABLE plotize.account_entitlements (
  owner_id uuid PRIMARY KEY,
  plan text NOT NULL DEFAULT 'free' REFERENCES plotize.plan_policy,
  suspended boolean NOT NULL DEFAULT false,
  billing_start timestamptz,
  billing_end timestamptz,
  CHECK ((billing_start IS NULL AND billing_end IS NULL) OR
         (billing_start IS NOT NULL AND billing_end > billing_start AND billing_end IS NOT NULL))
);
CREATE TABLE plotize.usage_policy (
  singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
  ai_enabled boolean NOT NULL DEFAULT true,
  render_enabled boolean NOT NULL DEFAULT true,
  ai_rate integer NOT NULL DEFAULT 60 CHECK(ai_rate > 0),
  ai_active integer NOT NULL DEFAULT 8 CHECK(ai_active > 0),
  ai_day bigint NOT NULL DEFAULT 10000000 CHECK(ai_day > 0),
  ai_month bigint NOT NULL DEFAULT 100000000 CHECK(ai_month > 0),
  title_estimate bigint NOT NULL DEFAULT 25000 CHECK(title_estimate > 0),
  research_estimate bigint NOT NULL DEFAULT 100000 CHECK(research_estimate > 0)
);
INSERT INTO plotize.usage_policy DEFAULT VALUES;
CREATE TABLE plotize.usage_periods (
  owner_id uuid NOT NULL,
  starts_at timestamptz NOT NULL,
  ends_at timestamptz NOT NULL CHECK (ends_at > starts_at),
  PRIMARY KEY(owner_id,starts_at)
);
CREATE TABLE plotize.usage_reservations (
  operation_id text PRIMARY KEY,
  owner_id uuid NOT NULL,
  period_start timestamptz NOT NULL,
  resource text NOT NULL CHECK(resource IN ('mp4','png','html','ai_title','ai_research')),
  units integer NOT NULL CHECK(units IN (0,1)),
  state text NOT NULL DEFAULT 'reserved' CHECK(state IN ('reserved','settled','released')),
  estimated_usd_micros bigint NOT NULL DEFAULT 0,
  actual_usd_micros bigint,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  expires_at timestamptz,
  FOREIGN KEY(owner_id,period_start) REFERENCES plotize.usage_periods(owner_id,starts_at)
);
CREATE INDEX usage_by_owner ON plotize.usage_reservations(owner_id,period_start,resource);
CREATE INDEX usage_by_time ON plotize.usage_reservations(created_at);
CREATE INDEX usage_expiry ON plotize.usage_reservations(expires_at) WHERE state='reserved';
CREATE TABLE plotize.usage_events (
  operation_id text NOT NULL REFERENCES plotize.usage_reservations,
  state text NOT NULL CHECK(state IN ('reserved','settled','released')),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(operation_id,state)
);
REVOKE ALL ON plotize.plan_policy,plotize.account_entitlements,plotize.usage_policy,
 plotize.usage_periods,plotize.usage_reservations,plotize.usage_events FROM PUBLIC;

CREATE FUNCTION plotize.entitlement_owner() RETURNS uuid
 LANGUAGE sql STABLE SET search_path=pg_catalog,plotize AS $$
 SELECT nullif(current_setting('plotize.user_id',true),'')::uuid
$$;
CREATE FUNCTION plotize.lock_entitlement(uid uuid) RETURNS void
 LANGUAGE sql SET search_path=pg_catalog,plotize AS $$
 SELECT pg_advisory_xact_lock(hashtextextended(uid::text,724681007))
$$;
CREATE FUNCTION plotize.account_policy(uid uuid) RETURNS jsonb
 LANGUAGE sql STABLE SET search_path=pg_catalog,plotize AS $$
 SELECT p.limits || jsonb_build_object('plan',p.plan,'version',p.version,
   'suspended',coalesce(a.suspended,false))
 FROM plotize.plan_policy p LEFT JOIN plotize.account_entitlements a ON a.owner_id=uid
 WHERE p.plan=coalesce(a.plan,'free')
$$;
CREATE FUNCTION plotize.usage_window(uid uuid, at_time timestamptz)
 RETURNS TABLE(starts_at timestamptz, ends_at timestamptz)
 LANGUAGE sql STABLE SET search_path=pg_catalog,plotize AS $$
 SELECT coalesce(a.billing_start,m.start AT TIME ZONE 'UTC'),
        coalesce(a.billing_end,(m.start + interval '1 month') AT TIME ZONE 'UTC')
 FROM (SELECT date_trunc('month',at_time AT TIME ZONE 'UTC') AS start) m
 LEFT JOIN plotize.account_entitlements a ON a.owner_id=uid
 AND at_time>=a.billing_start AND at_time<a.billing_end
$$;
CREATE FUNCTION plotize.require_active(uid uuid) RETURNS void
 LANGUAGE plpgsql STABLE SET search_path=pg_catalog,plotize AS $$
 BEGIN
 IF uid IS NULL OR (plotize.account_policy(uid)->>'suspended')::boolean THEN
   RAISE EXCEPTION 'account_suspended' USING ERRCODE='PZ403';
 END IF;
 END $$;

-- Staged bytes and deleted-but-not-yet-cleaned bytes still occupy the bucket.
ALTER TABLE plotize.render_garbage ADD COLUMN owner_id uuid,
 ADD COLUMN size_bytes bigint NOT NULL DEFAULT 0;
CREATE OR REPLACE FUNCTION plotize.render_gc_trigger() RETURNS trigger
 SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 BEGIN
 INSERT INTO plotize.render_garbage(object_key,owner_id,size_bytes)
 VALUES(OLD.object_key,OLD.owner_id,OLD.size_bytes) ON CONFLICT DO NOTHING;
 RETURN OLD;
 END $$;
CREATE FUNCTION plotize.storage_usage(uid uuid) RETURNS bigint
 LANGUAGE sql STABLE SET search_path=pg_catalog,plotize AS $$
 SELECT coalesce((SELECT sum(size_bytes) FROM plotize.uploaded_files
                  WHERE owner_id=uid AND status<>'deleted'),0)
      + coalesce((SELECT sum(size_bytes) FROM plotize.render_artifacts WHERE owner_id=uid),0)
      + coalesce((SELECT sum(size_bytes) FROM plotize.render_garbage WHERE owner_id=uid),0)
$$;
CREATE FUNCTION plotize.admit_owned_insert() RETURNS trigger
 SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 DECLARE p jsonb; existing_count bigint; existing_bytes bigint;
 BEGIN
 PERFORM plotize.lock_entitlement(NEW.owner_id);
 PERFORM plotize.require_active(NEW.owner_id);
 p := plotize.account_policy(NEW.owner_id);
 IF TG_TABLE_NAME='projects' THEN
   IF (SELECT count(*) FROM plotize.projects WHERE owner_id=NEW.owner_id)
      >= (p->>'projects')::bigint THEN
     RAISE EXCEPTION 'project_quota' USING ERRCODE='PZ429';
   END IF;
 ELSIF TG_TABLE_NAME='project_revisions' THEN
   SELECT count(*),coalesce(sum(pg_column_size(spec)),0)
     INTO existing_count,existing_bytes FROM plotize.project_revisions WHERE owner_id=NEW.owner_id;
   IF existing_count >= (p->>'revision_count')::bigint OR
      existing_bytes+pg_column_size(NEW.spec) > (p->>'revision_bytes')::bigint THEN
     RAISE EXCEPTION 'revision_quota' USING ERRCODE='PZ429';
   END IF;
 ELSE
   IF plotize.storage_usage(NEW.owner_id)+NEW.size_bytes > (p->>'storage')::bigint THEN
     RAISE EXCEPTION 'storage_quota' USING ERRCODE='PZ429';
   END IF;
   IF TG_TABLE_NAME='uploaded_files' THEN
     IF (SELECT coalesce(sum(size_bytes),0) FROM plotize.uploaded_files
         WHERE session_id=NEW.session_id)+NEW.size_bytes > (p->>'upload_bytes')::bigint THEN
       RAISE EXCEPTION 'upload_quota' USING ERRCODE='PZ429';
     END IF;
   END IF;
 END IF;
 RETURN NEW;
 END $$;
CREATE TRIGGER project_entitlement BEFORE INSERT ON plotize.projects
 FOR EACH ROW EXECUTE FUNCTION plotize.admit_owned_insert();
CREATE TRIGGER revision_entitlement BEFORE INSERT ON plotize.project_revisions
 FOR EACH ROW EXECUTE FUNCTION plotize.admit_owned_insert();
CREATE TRIGGER upload_entitlement BEFORE INSERT ON plotize.uploaded_files
 FOR EACH ROW EXECUTE FUNCTION plotize.admit_owned_insert();
CREATE TRIGGER artifact_entitlement BEFORE INSERT ON plotize.render_artifacts
 FOR EACH ROW EXECUTE FUNCTION plotize.admit_owned_insert();

CREATE FUNCTION plotize.reserve_unit(uid uuid, op text, kind text, count_units integer,
 estimate bigint DEFAULT 0, expiry timestamptz DEFAULT NULL) RETURNS void
 LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 DECLARE w record; p jsonb; prior plotize.usage_reservations;
 BEGIN
 PERFORM plotize.lock_entitlement(uid);
 PERFORM plotize.require_active(uid);
 p := plotize.account_policy(uid);
 SELECT * INTO prior FROM plotize.usage_reservations WHERE operation_id=op;
 IF FOUND THEN
   IF prior.owner_id=uid AND prior.resource=kind AND prior.units=count_units THEN RETURN; END IF;
   RAISE EXCEPTION 'Invalid usage operation';
 END IF;
 SELECT * INTO w FROM plotize.usage_window(uid,clock_timestamp());
 IF count_units > 0 AND (SELECT coalesce(sum(units),0) FROM plotize.usage_reservations
     WHERE owner_id=uid AND period_start=w.starts_at AND resource=kind AND state<>'released')
       + count_units > (p->>kind)::bigint THEN
   RAISE EXCEPTION '%',kind || '_quota' USING ERRCODE='PZ429';
 END IF;
 INSERT INTO plotize.usage_periods VALUES(uid,w.starts_at,w.ends_at)
 ON CONFLICT(owner_id,starts_at) DO UPDATE SET ends_at=excluded.ends_at;
 INSERT INTO plotize.usage_reservations
 (operation_id,owner_id,period_start,resource,units,estimated_usd_micros,expires_at)
 VALUES(op,uid,w.starts_at,kind,count_units,estimate,expiry);
 INSERT INTO plotize.usage_events(operation_id,state) VALUES(op,'reserved');
 END $$;
CREATE FUNCTION plotize.finish_unit(op text, ok boolean, actual bigint DEFAULT NULL) RETURNS void
 LANGUAGE sql SET search_path=pg_catalog,plotize AS $$
 WITH changed AS (
   UPDATE plotize.usage_reservations
   SET state=CASE WHEN ok THEN 'settled' ELSE 'released' END, actual_usd_micros=actual
   WHERE operation_id=op AND state='reserved' RETURNING operation_id,state
 )
 INSERT INTO plotize.usage_events(operation_id,state) SELECT operation_id,state FROM changed
$$;

CREATE FUNCTION plotize.reconcile_usage(batch integer) RETURNS integer
 SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 DECLARE op text; total integer:=0;
 BEGIN
 IF batch NOT BETWEEN 1 AND 100 THEN RAISE EXCEPTION 'Invalid reconciliation bound'; END IF;
 FOR op IN SELECT operation_id FROM plotize.usage_reservations
   WHERE state='reserved' AND expires_at<clock_timestamp()
   ORDER BY expires_at LIMIT batch FOR UPDATE SKIP LOCKED
 LOOP
   PERFORM plotize.finish_unit(op,false);
   total:=total+1;
 END LOOP;
 RETURN total;
 END $$;
CREATE FUNCTION plotize.reserve_ai(op text, kind text, recovery boolean) RETURNS void
 SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 DECLARE uid uuid:=plotize.entitlement_owner(); p jsonb; config plotize.usage_policy;
  stamp timestamptz; day_start timestamptz; month_start timestamptz; estimate bigint;
  counters record;
 BEGIN
 PERFORM pg_advisory_xact_lock(724681008);
 PERFORM plotize.lock_entitlement(uid);
 PERFORM plotize.require_active(uid);
 SELECT * INTO config FROM plotize.usage_policy;
 IF NOT config.ai_enabled THEN RAISE EXCEPTION 'ai_disabled' USING ERRCODE='PZ503'; END IF;
 IF kind NOT IN ('ai_title','ai_research') OR (recovery AND kind<>'ai_research')
    OR op !~ '^ai_[a-f0-9]{32}$' THEN RAISE EXCEPTION 'Invalid AI operation'; END IF;
 PERFORM plotize.reconcile_usage(25);
 p:=plotize.account_policy(uid);
 stamp:=clock_timestamp();
 day_start:=date_trunc('day',stamp AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';
 month_start:=date_trunc('month',stamp AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';
 estimate:=CASE kind WHEN 'ai_title' THEN config.title_estimate ELSE config.research_estimate END;
 SELECT
   count(*) FILTER(WHERE created_at>stamp-interval '1 minute') AS global_rate,
   count(*) FILTER(WHERE created_at>stamp-interval '1 minute' AND owner_id=uid) AS own_rate,
   count(*) FILTER(WHERE state='reserved') AS global_active,
   count(*) FILTER(WHERE state='reserved' AND owner_id=uid) AS own_active,
   coalesce(sum(coalesce(actual_usd_micros,estimated_usd_micros))
      FILTER(WHERE created_at>=day_start),0) AS global_day,
   coalesce(sum(coalesce(actual_usd_micros,estimated_usd_micros))
      FILTER(WHERE created_at>=day_start AND owner_id=uid),0) AS own_day,
   coalesce(sum(coalesce(actual_usd_micros,estimated_usd_micros))
      FILTER(WHERE created_at>=month_start),0) AS global_month,
   coalesce(sum(coalesce(actual_usd_micros,estimated_usd_micros))
      FILTER(WHERE created_at>=month_start AND owner_id=uid),0) AS own_month
 INTO counters FROM plotize.usage_reservations WHERE estimated_usd_micros>0
 AND (created_at>=month_start OR state='reserved' OR created_at>stamp-interval '1 minute');
 IF counters.global_rate>=config.ai_rate OR counters.own_rate>=(p->>'ai_rate')::integer OR
    counters.global_active>=config.ai_active OR counters.own_active>=(p->>'ai_active')::integer THEN
   RAISE EXCEPTION 'ai_busy' USING ERRCODE='PZ429';
 END IF;
 IF counters.global_day+estimate>config.ai_day OR counters.global_month+estimate>config.ai_month OR
    counters.own_day+estimate>(p->>'ai_day')::bigint OR
    counters.own_month+estimate>(p->>'ai_month')::bigint THEN
   RAISE EXCEPTION 'ai_budget' USING ERRCODE='PZ429';
 END IF;
 PERFORM plotize.reserve_unit(uid,op,kind,CASE WHEN recovery THEN 0 ELSE 1 END,
   estimate,stamp+interval '15 minutes');
 END $$;
CREATE FUNCTION plotize.finish_ai(op text, ok boolean, actual bigint) RETURNS void
 SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 BEGIN
 IF actual<0 OR NOT EXISTS(SELECT 1 FROM plotize.usage_reservations
 WHERE operation_id=op AND owner_id=plotize.entitlement_owner() AND estimated_usd_micros>0)
 THEN RAISE EXCEPTION 'Unknown AI operation'; END IF;
 -- A late provider receipt remains useful even if the user quota was released.
 UPDATE plotize.usage_reservations SET actual_usd_micros=actual
 WHERE operation_id=op AND state='released' AND actual_usd_micros IS NULL AND actual IS NOT NULL;
 PERFORM plotize.finish_unit(op,ok,actual);
 END $$;

-- Cancel old in-flight jobs: no trusted entitlement options exist for those.
UPDATE plotize.render_jobs SET status='cancelled', fence=NULL,lease_until=NULL,
 finished_at=clock_timestamp(),error_code='render_policy_changed',
 error_message='Render policy changed. Submit a new export.'
 WHERE status IN ('queued','running');
CREATE OR REPLACE FUNCTION plotize.enqueue_render(p_job text,p_project text,p_revision int,p_format text,p_version text)
 RETURNS text SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 DECLARE uid uuid:=plotize.entitlement_owner(); p jsonb; digest text; options jsonb;
 existing text; limits plotize.render_limits; w int; h int;
 BEGIN
 PERFORM pg_advisory_xact_lock(724681003);
 PERFORM plotize.lock_entitlement(uid);
 PERFORM plotize.require_active(uid);
 IF NOT (SELECT render_enabled FROM plotize.usage_policy) THEN
   RAISE EXCEPTION 'render_disabled' USING ERRCODE='PZ503';
 END IF;
 p:=plotize.account_policy(uid);
 SELECT sha256,(spec->'export_settings')-'renderer_path' INTO digest,options
 FROM plotize.project_revisions WHERE project_id=p_project AND revision=p_revision AND owner_id=uid;
 IF digest IS NULL THEN RAISE EXCEPTION 'Project unavailable' USING ERRCODE='P0002'; END IF;
 options:=coalesce(options,'{}') || jsonb_build_object('watermark',p_format='mp4' AND (p->>'watermark')::boolean);
 IF p_format='mp4' THEN
   w:=(options->>'width')::int; h:=(options->>'height')::int;
   IF w IS NULL OR h IS NULL OR least(w,h)>(p->>'short_edge')::int
      OR greatest(w,h)>(p->>'long_edge')::int
      OR (options->>'fps')::int>(p->>'fps')::int
      OR (options->>'video_duration_seconds')::numeric>(p->>'duration')::numeric THEN
     RAISE EXCEPTION 'mp4_options' USING ERRCODE='PZ403';
   END IF;
 ELSIF p_format='png' AND (options->>'png_width')::int>4096 THEN
   RAISE EXCEPTION 'png_options' USING ERRCODE='PZ403';
 END IF;
 digest:=encode(sha256(convert_to(jsonb_build_array(digest,p_format,p_version,options)::text,'UTF8')),'hex');
 SELECT job_id INTO existing FROM plotize.render_jobs WHERE owner_id=uid AND project_id=p_project
 AND project_revision=p_revision AND input_digest=digest AND renderer_version=p_version
 AND status IN ('queued','running','succeeded');
 IF existing IS NOT NULL THEN RETURN existing; END IF;
 IF plotize.storage_usage(uid)>=(p->>'storage')::bigint THEN
   RAISE EXCEPTION 'storage_quota' USING ERRCODE='PZ429';
 END IF;
 SELECT * INTO limits FROM plotize.render_limits;
 IF (SELECT count(*) FROM plotize.render_jobs WHERE status IN ('queued','running'))>=limits.backlog
 OR (SELECT count(*) FROM plotize.render_jobs WHERE owner_id=uid AND status IN ('queued','running'))
 >=least(limits.per_user,(p->>'active_jobs')::int) THEN
   RAISE EXCEPTION 'Render queue capacity reached' USING ERRCODE='53300';
 END IF;
 IF (SELECT count(*) FROM plotize.usage_reservations WHERE owner_id=uid AND resource IN ('png','html','mp4')
     AND created_at>clock_timestamp()-interval '24 hours') >= (p->>'render_attempts_day')::int THEN
   RAISE EXCEPTION 'render_attempts' USING ERRCODE='PZ429';
 END IF;
 PERFORM plotize.reserve_unit(uid,p_job,p_format,1);
 INSERT INTO plotize.render_jobs(job_id,owner_id,project_id,project_revision,export_format,input_digest,renderer_version,options)
 VALUES(p_job,uid,p_project,p_revision,p_format,digest,p_version,options);
 RETURN p_job;
 END $$;
CREATE FUNCTION plotize.render_usage_transition() RETURNS trigger
 SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 BEGIN
 IF TG_OP='DELETE' THEN
   PERFORM plotize.finish_unit(OLD.job_id,false);
   RETURN OLD;
 END IF;
 IF NEW.status='succeeded' THEN
   PERFORM plotize.require_active(NEW.owner_id);
   PERFORM plotize.finish_unit(NEW.job_id,true);
 ELSIF NEW.status IN ('failed','cancelled') THEN
   PERFORM plotize.finish_unit(NEW.job_id,false);
 END IF;
 RETURN NEW;
 END $$;
CREATE TRIGGER render_usage_update AFTER UPDATE OF status ON plotize.render_jobs
 FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status)
 EXECUTE FUNCTION plotize.render_usage_transition();
CREATE TRIGGER render_usage_delete AFTER DELETE ON plotize.render_jobs
 FOR EACH ROW EXECUTE FUNCTION plotize.render_usage_transition();

ALTER FUNCTION plotize.claim_render(uuid,uuid,text,text,int) RENAME TO claim_render_phase6;
REVOKE EXECUTE ON FUNCTION plotize.claim_render_phase6(uuid,uuid,text,text,int) FROM plotize_worker;
CREATE FUNCTION plotize.claim_render(p_worker uuid,p_fence uuid,p_lane text,p_version text,p_timeout int)
 RETURNS jsonb SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 BEGIN
 PERFORM pg_advisory_xact_lock(724681004);
 UPDATE plotize.render_jobs j SET status='cancelled',fence=NULL,lease_until=NULL,
 finished_at=clock_timestamp(),error_code='account_suspended',error_message='Account suspended.'
 WHERE status IN ('queued','running') AND EXISTS(SELECT 1 FROM plotize.account_entitlements a
 WHERE a.owner_id=j.owner_id AND a.suspended);
 IF NOT (SELECT render_enabled FROM plotize.usage_policy) THEN RETURN NULL; END IF;
 RETURN plotize.claim_render_phase6(p_worker,p_fence,p_lane,p_version,p_timeout);
 END $$;
CREATE OR REPLACE FUNCTION plotize.renew_render(p_job text,p_worker uuid,p_fence uuid)
 RETURNS boolean SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 BEGIN
 UPDATE plotize.render_jobs j SET lease_until=least(deadline,clock_timestamp()+interval '30 seconds')
 WHERE job_id=p_job AND worker_id=p_worker AND fence=p_fence AND status='running'
 AND lease_until>clock_timestamp() AND deadline>clock_timestamp()
 AND NOT EXISTS(SELECT 1 FROM plotize.account_entitlements a WHERE a.owner_id=j.owner_id AND a.suspended);
 RETURN FOUND;
 END $$;

CREATE FUNCTION plotize.my_usage() RETURNS jsonb
 SECURITY DEFINER LANGUAGE plpgsql STABLE SET search_path=pg_catalog,plotize AS $$
 DECLARE uid uuid:=plotize.entitlement_owner(); w record; p jsonb; totals jsonb;
 BEGIN
 IF uid IS NULL THEN RAISE EXCEPTION 'account_suspended' USING ERRCODE='PZ403'; END IF;
 p:=plotize.account_policy(uid);
 SELECT * INTO w FROM plotize.usage_window(uid,statement_timestamp());
 SELECT jsonb_object_agg(k, jsonb_build_object('limit',(p->>k)::bigint,
   'consumed',consumed,'reserved',reserved,'remaining',greatest(0,(p->>k)::bigint-consumed-reserved)))
 INTO totals FROM (
   SELECT k,coalesce(sum(units) FILTER(WHERE state='settled'),0) consumed,
       coalesce(sum(units) FILTER(WHERE state='reserved'),0) reserved
   FROM unnest(ARRAY['mp4','png','html','ai_title','ai_research']) AS k
   LEFT JOIN plotize.usage_reservations r ON r.resource=k AND r.owner_id=uid AND r.period_start=w.starts_at
   GROUP BY k
   UNION ALL SELECT 'projects',count(*),0 FROM plotize.projects WHERE owner_id=uid
   UNION ALL SELECT 'storage',
     coalesce((SELECT sum(size_bytes) FROM plotize.uploaded_files WHERE owner_id=uid AND status='ready'),0)
       +coalesce((SELECT sum(size_bytes) FROM plotize.render_artifacts WHERE owner_id=uid AND status='ready'),0),
     coalesce((SELECT sum(size_bytes) FROM plotize.uploaded_files WHERE owner_id=uid AND status='staging'),0)
       +coalesce((SELECT sum(size_bytes) FROM plotize.render_artifacts WHERE owner_id=uid AND status='staging'),0)
       +coalesce((SELECT sum(size_bytes) FROM plotize.render_garbage WHERE owner_id=uid),0)
 ) counts;
 RETURN jsonb_build_object('plan',p->>'plan','policy_version',(p->>'version')::int,
   'suspended',(p->>'suspended')::boolean,'period_start',w.starts_at,'reset_at',w.ends_at,
   'usage',totals,'video',jsonb_build_object('short_edge',p->'short_edge','long_edge',p->'long_edge',
     'duration',p->'duration','fps',p->'fps','watermark',p->'watermark'),
   'ai_enabled',(SELECT ai_enabled FROM plotize.usage_policy),
   'render_enabled',(SELECT render_enabled FROM plotize.usage_policy));
 END $$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA plotize FROM PUBLIC;
GRANT EXECUTE ON FUNCTION plotize.my_usage(),plotize.reserve_ai(text,text,boolean),
 plotize.finish_ai(text,boolean,bigint) TO plotize_app;
GRANT EXECUTE ON FUNCTION plotize.claim_render(uuid,uuid,text,text,int),plotize.reconcile_usage(integer)
 TO plotize_worker;
