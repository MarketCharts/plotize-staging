-- Hosted Free accounts retain saved research, but cannot run new searches.
UPDATE plotize.plan_policy
SET limits = jsonb_set(limits, '{ai_research}', '0'), version = version + 1
WHERE plan = 'free' AND limits->>'ai_research' <> '0';
