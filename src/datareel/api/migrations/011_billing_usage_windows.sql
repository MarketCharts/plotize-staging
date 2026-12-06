-- Freeze the original window on each charge; never duplicate or reparent usage.
ALTER TABLE plotize.usage_reservations ADD COLUMN original_period_end timestamptz;
UPDATE plotize.usage_reservations r SET original_period_end=w.ends_at
FROM plotize.usage_periods w WHERE (w.owner_id,w.starts_at)=(r.owner_id,r.period_start);
ALTER TABLE plotize.usage_reservations ALTER COLUMN original_period_end SET NOT NULL;

CREATE FUNCTION plotize.active_paid_window(uid uuid, instant timestamptz)
 RETURNS TABLE(period_start timestamptz,period_end timestamptz)
 LANGUAGE sql STABLE SET search_path=pg_catalog,plotize AS $$
 SELECT s.period_start,s.period_end FROM plotize.billing_subscriptions s
 WHERE s.owner_id=uid AND s.mode=plotize.billing_mode() AND s.eligible
 AND s.status='active' AND instant>=s.period_start AND instant<s.period_end
 AND s.verified_at>instant-interval '24 hours'
$$;
REVOKE ALL ON FUNCTION plotize.active_paid_window(uuid,timestamptz) FROM PUBLIC;

CREATE OR REPLACE FUNCTION plotize.account_policy(uid uuid) RETURNS jsonb
 LANGUAGE sql STABLE SET search_path=pg_catalog,plotize AS $$
 SELECT p.limits || jsonb_build_object('plan',p.plan,'version',p.version,
   'suspended',coalesce(a.suspended,false))
 FROM plotize.plan_policy p LEFT JOIN plotize.account_entitlements a ON a.owner_id=uid
 WHERE p.plan=CASE
   WHEN plotize.billing_mode()='off' THEN coalesce(a.plan,'free')
   WHEN EXISTS(SELECT 1 FROM plotize.active_paid_window(uid,statement_timestamp())) THEN 'pro'
   ELSE 'free' END
$$;

CREATE OR REPLACE FUNCTION plotize.usage_window(uid uuid, at_time timestamptz)
 RETURNS TABLE(starts_at timestamptz, ends_at timestamptz)
 LANGUAGE sql STABLE SET search_path=pg_catalog,plotize AS $$
 SELECT coalesce(s.period_start,a.billing_start,m.start AT TIME ZONE 'UTC'),
        coalesce(s.period_end,a.billing_end,(m.start + interval '1 month') AT TIME ZONE 'UTC')
 FROM (SELECT date_trunc('month',at_time AT TIME ZONE 'UTC') AS start) m
 LEFT JOIN plotize.account_entitlements a ON a.owner_id=uid AND plotize.billing_mode()='off'
 AND at_time>=a.billing_start AND at_time<a.billing_end
 LEFT JOIN LATERAL plotize.active_paid_window(uid,at_time) s ON true
$$;

CREATE OR REPLACE FUNCTION plotize.reserve_unit(uid uuid, op text, kind text, count_units integer,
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
 SELECT * INTO w FROM plotize.usage_window(uid,statement_timestamp());
 IF count_units > 0 AND (SELECT coalesce(sum(units),0) FROM plotize.usage_reservations
     WHERE owner_id=uid AND original_period_end>w.starts_at AND period_start<w.ends_at
     AND created_at<w.ends_at AND resource=kind AND state<>'released')
       + count_units > (p->>kind)::bigint THEN
   RAISE EXCEPTION '%',kind || '_quota' USING ERRCODE='PZ429';
 END IF;
 INSERT INTO plotize.usage_periods VALUES(uid,w.starts_at,w.ends_at)
 ON CONFLICT(owner_id,starts_at) DO UPDATE SET ends_at=excluded.ends_at;
 INSERT INTO plotize.usage_reservations
 (operation_id,owner_id,period_start,resource,units,estimated_usd_micros,expires_at,original_period_end)
 VALUES(op,uid,w.starts_at,kind,count_units,estimate,expiry,w.ends_at);
 INSERT INTO plotize.usage_events(operation_id,state) VALUES(op,'reserved');
 END $$;

CREATE OR REPLACE FUNCTION plotize.my_usage() RETURNS jsonb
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
   LEFT JOIN plotize.usage_reservations r ON r.resource=k AND r.owner_id=uid AND r.original_period_end>w.starts_at AND r.period_start<w.ends_at
     AND r.created_at<w.ends_at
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
