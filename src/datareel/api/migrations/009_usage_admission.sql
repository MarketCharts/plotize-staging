-- Idempotency for repeated AI submissions against the same saved revision.
ALTER TABLE plotize.usage_reservations ADD COLUMN request_key text;
CREATE UNIQUE INDEX usage_ai_request ON plotize.usage_reservations(owner_id,request_key)
 WHERE request_key IS NOT NULL AND state<>'released';
ALTER FUNCTION plotize.reserve_ai(text,text,boolean) RENAME TO reserve_ai_phase7;
REVOKE EXECUTE ON FUNCTION plotize.reserve_ai_phase7(text,text,boolean) FROM plotize_app;

CREATE FUNCTION plotize.reserve_ai(op text, kind text, recovery boolean,
  project text, revision integer, action_key text) RETURNS void
 SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 DECLARE uid uuid:=plotize.entitlement_owner(); key text;
 BEGIN
 PERFORM pg_advisory_xact_lock(724681008);
 PERFORM plotize.lock_entitlement(uid);
 PERFORM plotize.require_active(uid);
 IF NOT EXISTS(SELECT 1 FROM plotize.projects WHERE owner_id=uid AND project_id=project
   AND current_revision=revision) THEN
   RAISE EXCEPTION 'project_revision_conflict' USING ERRCODE='PZ409';
 END IF;
 PERFORM plotize.reconcile_usage(25);
 key:=encode(sha256(convert_to(jsonb_build_array(project,revision,kind,recovery,action_key)::text,'UTF8')),'hex');
 IF EXISTS(SELECT 1 FROM plotize.usage_reservations
   WHERE owner_id=uid AND request_key=key AND state<>'released') THEN
   RAISE EXCEPTION 'ai_duplicate' USING ERRCODE='PZ409';
 END IF;
 PERFORM plotize.reserve_ai_phase7(op,kind,recovery);
 UPDATE plotize.usage_reservations SET request_key=key WHERE operation_id=op
 AND owner_id=uid AND request_key IS NULL AND state='reserved';
 END $$;
REVOKE ALL ON FUNCTION plotize.reserve_ai(text,text,boolean,text,integer,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION plotize.reserve_ai(text,text,boolean,text,integer,text) TO plotize_app;

-- These ledgers are not directly readable or writable by application roles.
ALTER TABLE plotize.account_entitlements ENABLE ROW LEVEL SECURITY;
ALTER TABLE plotize.account_entitlements FORCE ROW LEVEL SECURITY;
ALTER TABLE plotize.usage_periods ENABLE ROW LEVEL SECURITY;
ALTER TABLE plotize.usage_periods FORCE ROW LEVEL SECURITY;
ALTER TABLE plotize.usage_reservations ENABLE ROW LEVEL SECURITY;
ALTER TABLE plotize.usage_reservations FORCE ROW LEVEL SECURITY;
ALTER TABLE plotize.usage_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE plotize.usage_events FORCE ROW LEVEL SECURITY;

-- Bound expensive connector/parser requests independently of provider spend.
ALTER TABLE plotize.usage_policy ADD COLUMN import_rate integer NOT NULL DEFAULT 100 CHECK(import_rate>0),
 ADD COLUMN import_active integer NOT NULL DEFAULT 10 CHECK(import_active>0),
 ADD COLUMN import_account_rate integer NOT NULL DEFAULT 15 CHECK(import_account_rate>0),
 ADD COLUMN import_account_active integer NOT NULL DEFAULT 2 CHECK(import_account_active>0);
CREATE TABLE plotize.import_admissions (
 id uuid PRIMARY KEY,
 owner_id uuid NOT NULL,
 created_at timestamptz NOT NULL,
 expires_at timestamptz NOT NULL,
 finished boolean NOT NULL DEFAULT false
);
CREATE INDEX import_admissions_age ON plotize.import_admissions(created_at);
REVOKE ALL ON plotize.import_admissions FROM PUBLIC;
CREATE FUNCTION plotize.admit_import(op uuid) RETURNS void
 SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 DECLARE uid uuid:=plotize.entitlement_owner(); now_at timestamptz; cfg plotize.usage_policy;
   counters record;
 BEGIN
 PERFORM pg_advisory_xact_lock(724681009);
 PERFORM plotize.require_active(uid);
 now_at:=clock_timestamp();
 DELETE FROM plotize.import_admissions WHERE id IN (SELECT id FROM plotize.import_admissions
 WHERE expires_at<now_at ORDER BY expires_at LIMIT 100);
 SELECT * INTO cfg FROM plotize.usage_policy;
 SELECT count(*) FILTER(WHERE created_at>=now_at-interval '1 minute') AS recent,
  count(*) FILTER(WHERE created_at>=now_at-interval '1 minute' AND owner_id=uid) AS own_recent,
  count(*) FILTER(WHERE NOT finished) AS active,
  count(*) FILTER(WHERE NOT finished AND owner_id=uid) AS own_active
 INTO counters FROM plotize.import_admissions WHERE expires_at>now_at;
 IF counters.recent>=cfg.import_rate OR counters.own_recent>=cfg.import_account_rate OR
    counters.active>=cfg.import_active OR counters.own_active>=cfg.import_account_active THEN
   RAISE EXCEPTION 'import_busy' USING ERRCODE='PZ429';
 END IF;
 INSERT INTO plotize.import_admissions VALUES(op,uid,now_at,now_at+interval '15 minutes',false);
 END $$;
CREATE FUNCTION plotize.finish_import(op uuid) RETURNS void
 SECURITY DEFINER LANGUAGE sql SET search_path=pg_catalog,plotize AS $$
 UPDATE plotize.import_admissions SET finished=true
 WHERE id=op AND owner_id=plotize.entitlement_owner()
$$;
REVOKE ALL ON FUNCTION plotize.admit_import(uuid),plotize.finish_import(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION plotize.admit_import(uuid),plotize.finish_import(uuid) TO plotize_app;

-- Take the owner lock before parent/job locks on all quota-changing writes.
CREATE FUNCTION plotize.lock_my_entitlement() RETURNS void
 SECURITY DEFINER LANGUAGE sql SET search_path=pg_catalog,plotize AS $$
 SELECT plotize.lock_entitlement(plotize.entitlement_owner())
$$;
REVOKE ALL ON FUNCTION plotize.lock_my_entitlement() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION plotize.lock_my_entitlement() TO plotize_app;

ALTER FUNCTION plotize.stage_render(text,uuid,uuid,text,bigint,text) RENAME TO stage_render_phase6;
REVOKE EXECUTE ON FUNCTION plotize.stage_render_phase6(text,uuid,uuid,text,bigint,text) FROM plotize_worker;
CREATE FUNCTION plotize.stage_render(p_job text,p_worker uuid,p_fence uuid,p_artifact text,p_size bigint,p_sha text)
 RETURNS text SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 DECLARE uid uuid;
 BEGIN
 SELECT owner_id INTO uid FROM plotize.render_jobs
 WHERE job_id=p_job AND worker_id=p_worker AND fence=p_fence;
 IF NOT FOUND THEN RETURN NULL; END IF;
 PERFORM plotize.lock_entitlement(uid);
 RETURN plotize.stage_render_phase6(p_job,p_worker,p_fence,p_artifact,p_size,p_sha);
 END $$;
REVOKE ALL ON FUNCTION plotize.stage_render(text,uuid,uuid,text,bigint,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION plotize.stage_render(text,uuid,uuid,text,bigint,text) TO plotize_worker;
