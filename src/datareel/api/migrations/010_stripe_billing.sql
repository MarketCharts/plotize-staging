CREATE TABLE plotize.billing_authority (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
 mode text NOT NULL CHECK(mode IN ('off','test','live'))
);
INSERT INTO plotize.billing_authority VALUES(true,'off');

CREATE TABLE plotize.billing_customers (
 mode text NOT NULL CHECK(mode IN ('test','live')),
 owner_id uuid NOT NULL,
 customer_id text CHECK(customer_id ~ '^cus_[A-Za-z0-9]{1,100}$'),
 customer_key uuid NOT NULL DEFAULT gen_random_uuid(),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 checkout_key uuid,
 checkout_end timestamptz,
 checkout_session text CHECK(checkout_session ~ '^cs_(test|live)_[A-Za-z0-9]{1,160}$'),
 checkout_lease uuid,
 checkout_until timestamptz,
 reconcile_fence uuid,
 reconcile_until timestamptz,
 next_check timestamptz NOT NULL DEFAULT now(),
 failures int NOT NULL DEFAULT 0,
 PRIMARY KEY(mode,owner_id),
 UNIQUE(mode,customer_id)
);
CREATE INDEX billing_due ON plotize.billing_customers(mode,next_check);
CREATE TABLE plotize.billing_subscriptions (
 mode text NOT NULL,
 owner_id uuid NOT NULL,
 subscription_id text CHECK(subscription_id ~ '^sub_[A-Za-z0-9]{1,100}$'),
 status text NOT NULL CHECK(status IN ('none','active','past_due','trialing','unpaid',
   'incomplete','incomplete_expired','canceled','paused','unexpected')),
 eligible boolean NOT NULL,
 period_start timestamptz,
 period_end timestamptz,
 cancel_at_end boolean NOT NULL,
 verified_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 CHECK(NOT eligible OR (status='active' AND subscription_id IS NOT NULL
   AND period_start IS NOT NULL AND period_end IS NOT NULL AND period_end>period_start)),
 PRIMARY KEY(mode,owner_id),
 UNIQUE(mode,subscription_id),
 FOREIGN KEY(mode,owner_id) REFERENCES plotize.billing_customers(mode,owner_id)
);
CREATE TABLE plotize.billing_inbox (
 mode text NOT NULL CHECK(mode IN ('test','live')),
 event_id text NOT NULL CHECK(event_id ~ '^evt_[A-Za-z0-9]{1,120}$'),
 event_type text NOT NULL CHECK(length(event_type)<=80),
 customer_id text NOT NULL CHECK(customer_id ~ '^cus_[A-Za-z0-9]{1,100}$'),
 received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 fence uuid,
 attempts integer NOT NULL DEFAULT 0,
 processed_at timestamptz,
 last_error text,
 PRIMARY KEY(mode,event_id)
);
CREATE INDEX billing_pending ON plotize.billing_inbox(mode,customer_id,received_at)
 WHERE processed_at IS NULL;
REVOKE ALL ON plotize.billing_authority,plotize.billing_customers,
 plotize.billing_subscriptions,plotize.billing_inbox FROM PUBLIC;
ALTER TABLE plotize.billing_customers ENABLE ROW LEVEL SECURITY;
ALTER TABLE plotize.billing_customers FORCE ROW LEVEL SECURITY;
ALTER TABLE plotize.billing_subscriptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE plotize.billing_subscriptions FORCE ROW LEVEL SECURITY;
ALTER TABLE plotize.billing_inbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE plotize.billing_inbox FORCE ROW LEVEL SECURITY;

DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='plotize_billing') THEN
  CREATE ROLE plotize_billing NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;
 END IF;
 IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='plotize_billing'
  AND (rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
 OR EXISTS(SELECT 1 FROM pg_auth_members
  WHERE member=(SELECT oid FROM pg_roles WHERE rolname='plotize_billing')) THEN
  RAISE EXCEPTION 'Unsafe billing role';
 END IF;
END $$;
GRANT USAGE ON SCHEMA plotize TO plotize_billing;
CREATE FUNCTION plotize.billing_mode() RETURNS text
 SECURITY DEFINER LANGUAGE sql STABLE SET search_path=pg_catalog,plotize AS $$
 SELECT mode FROM plotize.billing_authority
$$;

CREATE FUNCTION plotize.billing_account() RETURNS jsonb
 SECURITY DEFINER LANGUAGE sql STABLE SET search_path=pg_catalog,plotize AS $$
 SELECT jsonb_build_object('mapped',c.customer_id IS NOT NULL,
   'status',coalesce(s.status,'none'),'period_end',s.period_end,
   'cancel_at_end',coalesce(s.cancel_at_end,false),
   'stale',coalesce(s.verified_at<statement_timestamp()-interval '24 hours',false))
 FROM plotize.billing_authority a
 LEFT JOIN plotize.billing_customers c ON c.mode=a.mode AND c.owner_id=plotize.entitlement_owner()
 LEFT JOIN plotize.billing_subscriptions s ON (s.mode,s.owner_id)=(c.mode,c.owner_id)
$$;
CREATE FUNCTION plotize.billing_customer() RETURNS text
 SECURITY DEFINER LANGUAGE sql STABLE SET search_path=pg_catalog,plotize AS $$
 SELECT customer_id FROM plotize.billing_customers c
 WHERE c.mode=plotize.billing_mode() AND c.owner_id=plotize.entitlement_owner()
$$;

CREATE FUNCTION plotize.billing_begin_checkout(p_mode text,p_lease uuid) RETURNS jsonb
 SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 DECLARE uid uuid:=plotize.entitlement_owner(); c plotize.billing_customers;
 BEGIN
 IF p_mode NOT IN ('test','live') OR plotize.billing_mode()<>p_mode THEN
   RAISE EXCEPTION 'Billing mode mismatch' USING ERRCODE='PZ503';
 END IF;
 PERFORM plotize.lock_entitlement(uid);
 PERFORM plotize.require_active(uid);
 INSERT INTO plotize.billing_customers(mode,owner_id) VALUES(p_mode,uid) ON CONFLICT DO NOTHING;
 SELECT * INTO c FROM plotize.billing_customers WHERE mode=p_mode AND owner_id=uid FOR UPDATE;
 IF c.checkout_until>clock_timestamp() THEN RETURN NULL; END IF;
 IF c.checkout_end IS NULL OR c.checkout_end<=clock_timestamp() THEN
   c.checkout_end:=date_trunc('second',clock_timestamp())+interval '60 minutes';
   c.checkout_key:=gen_random_uuid();
   c.checkout_session:=NULL;
 END IF;
 UPDATE plotize.billing_customers SET checkout_key=c.checkout_key, checkout_end=c.checkout_end,
   checkout_session=c.checkout_session,checkout_lease=p_lease,
   checkout_until=clock_timestamp()+interval '180 seconds'
 WHERE mode=p_mode AND owner_id=uid RETURNING * INTO c;
 RETURN to_jsonb(c);
 END $$;
CREATE FUNCTION plotize.billing_save_checkout(p_mode text,p_lease uuid,p_customer text,p_session text)
 RETURNS boolean SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 BEGIN
 UPDATE plotize.billing_customers SET customer_id=coalesce(customer_id,p_customer),
   checkout_session=coalesce(checkout_session,p_session),
   next_check=CASE WHEN customer_id IS NULL THEN clock_timestamp() ELSE next_check END
 WHERE mode=p_mode AND p_mode=plotize.billing_mode() AND owner_id=plotize.entitlement_owner()
   AND checkout_lease=p_lease AND checkout_until>clock_timestamp()
   AND (customer_id IS NULL OR p_customer IS NULL OR customer_id=p_customer)
   AND (checkout_session IS NULL OR p_session IS NULL OR checkout_session=p_session);
 RETURN FOUND;
 END $$;
CREATE FUNCTION plotize.billing_end_checkout(p_mode text,p_lease uuid) RETURNS void
 SECURITY DEFINER LANGUAGE sql SET search_path=pg_catalog,plotize AS $$
 UPDATE plotize.billing_customers SET checkout_lease=NULL,checkout_until=NULL
 WHERE mode=p_mode AND owner_id=plotize.entitlement_owner() AND checkout_lease=p_lease
$$;

CREATE FUNCTION plotize.billing_receive(p_mode text,p_event text,p_type text,p_customer text)
 RETURNS boolean SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 BEGIN
 IF p_mode NOT IN ('test','live') OR plotize.billing_mode()<>p_mode THEN
   RAISE EXCEPTION 'Billing mode mismatch' USING ERRCODE='PZ503';
 END IF;
 INSERT INTO plotize.billing_inbox(mode,event_id,event_type,customer_id)
 VALUES(p_mode,p_event,p_type,p_customer) ON CONFLICT DO NOTHING;
 IF NOT FOUND THEN RETURN false; END IF;
 UPDATE plotize.billing_customers SET next_check=least(next_check,clock_timestamp())
 WHERE mode=p_mode AND customer_id=p_customer;
 RETURN true;
 END $$;

CREATE FUNCTION plotize.billing_claim(p_mode text,p_fence uuid,p_owner uuid DEFAULT NULL)
 RETURNS jsonb SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 DECLARE c plotize.billing_customers;
 BEGIN
 IF p_mode NOT IN ('test','live') OR plotize.billing_mode()<>p_mode THEN
   RAISE EXCEPTION 'Billing mode mismatch';
 END IF;
 SELECT * INTO c FROM plotize.billing_customers WHERE mode=p_mode AND customer_id IS NOT NULL
 AND (reconcile_until IS NULL OR reconcile_until<=clock_timestamp())
 AND ((p_owner IS NULL AND next_check<=clock_timestamp()) OR owner_id=p_owner)
 ORDER BY next_check,owner_id FOR UPDATE SKIP LOCKED LIMIT 1;
 IF NOT FOUND THEN RETURN NULL; END IF;
 UPDATE plotize.billing_customers SET reconcile_fence=p_fence,
   reconcile_until=clock_timestamp()+interval '180 seconds' WHERE (mode,owner_id)=(c.mode,c.owner_id);
 UPDATE plotize.billing_inbox SET fence=p_fence,attempts=attempts+1
 WHERE (mode,event_id) IN (SELECT mode,event_id FROM plotize.billing_inbox
   WHERE mode=p_mode AND customer_id=c.customer_id AND processed_at IS NULL
   ORDER BY received_at,event_id LIMIT 100);
 RETURN jsonb_build_object('owner_id',c.owner_id,'customer_id',c.customer_id);
 END $$;
CREATE FUNCTION plotize.billing_finish(p_mode text,p_owner uuid,p_fence uuid,result jsonb)
 RETURNS boolean SECURITY DEFINER LANGUAGE plpgsql SET search_path=pg_catalog,plotize AS $$
 DECLARE c plotize.billing_customers; horizon timestamptz;
 BEGIN
 PERFORM plotize.lock_entitlement(p_owner);
 SELECT * INTO c FROM plotize.billing_customers WHERE mode=p_mode AND owner_id=p_owner
 AND reconcile_fence=p_fence AND reconcile_until>clock_timestamp() FOR UPDATE;
 IF NOT FOUND OR plotize.billing_mode()<>p_mode THEN RETURN false; END IF;
 IF result IS NULL THEN
   UPDATE plotize.billing_inbox SET last_error='stripe_reconcile_failed',fence=NULL
   WHERE mode=c.mode AND customer_id=c.customer_id AND fence=p_fence;
   UPDATE plotize.billing_customers SET reconcile_fence=NULL,reconcile_until=NULL,
     failures=least(failures+1,20),
     next_check=clock_timestamp()+make_interval(secs=>least(3600,30*(2^least(failures,7))::int))
   WHERE (mode,owner_id)=(c.mode,c.owner_id);
   RETURN true;
 END IF;
 INSERT INTO plotize.billing_subscriptions
 (mode,owner_id,subscription_id,status,eligible,period_start,period_end,cancel_at_end)
 VALUES(c.mode,c.owner_id,result->>'subscription_id',result->>'status',
   (result->>'eligible')::boolean,(result->>'period_start')::timestamptz,
   (result->>'period_end')::timestamptz,(result->>'cancel_at_end')::boolean)
 ON CONFLICT(mode,owner_id) DO UPDATE SET subscription_id=excluded.subscription_id,
   status=excluded.status,eligible=excluded.eligible,period_start=excluded.period_start,
   period_end=excluded.period_end,cancel_at_end=excluded.cancel_at_end,verified_at=clock_timestamp();
 UPDATE plotize.billing_inbox SET processed_at=clock_timestamp(),last_error=NULL,fence=NULL
 WHERE mode=c.mode AND customer_id=c.customer_id AND fence=p_fence;
 horizon:=clock_timestamp()+interval '30 minutes';
 IF (result->>'period_end')::timestamptz > clock_timestamp() THEN
   horizon:=least(horizon,(result->>'period_end')::timestamptz);
 END IF;
 UPDATE plotize.billing_customers SET reconcile_fence=NULL,reconcile_until=NULL,failures=0,
  next_check=CASE WHEN EXISTS(SELECT 1 FROM plotize.billing_inbox WHERE mode=c.mode
    AND customer_id=c.customer_id AND processed_at IS NULL) THEN clock_timestamp() ELSE horizon END
 WHERE (mode,owner_id)=(c.mode,c.owner_id);
 RETURN true;
 END $$;
CREATE FUNCTION plotize.billing_failures(p_mode text,p_limit int)
 RETURNS TABLE(event_id text,event_type text,attempts int,received_at timestamptz,reason text)
 SECURITY DEFINER LANGUAGE sql STABLE SET search_path=pg_catalog,plotize AS $$
 SELECT i.event_id,i.event_type,i.attempts,i.received_at,
   coalesce(i.last_error,CASE WHEN c.customer_id IS NULL THEN 'unmapped_customer' END)
 FROM plotize.billing_inbox i LEFT JOIN plotize.billing_customers c USING(mode,customer_id)
 WHERE i.mode=p_mode AND p_mode=plotize.billing_mode() AND i.processed_at IS NULL
   AND (i.last_error IS NOT NULL OR c.customer_id IS NULL)
 ORDER BY i.received_at LIMIT greatest(1,least(p_limit,100))
$$;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA plotize FROM PUBLIC;
GRANT EXECUTE ON FUNCTION plotize.billing_mode(),plotize.billing_account(),plotize.billing_customer(),
 plotize.billing_begin_checkout(text,uuid),plotize.billing_save_checkout(text,uuid,text,text),
 plotize.billing_end_checkout(text,uuid),plotize.billing_receive(text,text,text,text) TO plotize_app;
GRANT EXECUTE ON FUNCTION plotize.billing_mode(),plotize.billing_claim(text,uuid,uuid),
 plotize.billing_finish(text,uuid,uuid,jsonb),plotize.billing_failures(text,int) TO plotize_billing;
