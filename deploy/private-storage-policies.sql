-- Operator-run only AFTER creating the private bucket in Dashboard.
-- Restrictive policies also block any existing broad permissive policies.
CREATE POLICY plotize_private_no_browser ON storage.objects
    AS RESTRICTIVE FOR ALL TO anon, authenticated
    USING (bucket_id <> 'plotize-private')
    WITH CHECK (bucket_id <> 'plotize-private');
-- Run once, inspect existing policies before applying. Service-role access is
-- server-only and bypasses RLS; Plotize performs independent owner checks first.
