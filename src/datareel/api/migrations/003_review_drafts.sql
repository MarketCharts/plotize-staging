ALTER TABLE plotize.import_sessions ADD COLUMN draft_selection jsonb;
GRANT UPDATE(draft_selection) ON plotize.import_sessions TO plotize_app;
