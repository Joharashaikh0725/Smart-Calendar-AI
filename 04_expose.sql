-- =====================================================================================
-- 04_expose.sql - run LAST. Lets the Supabase API (PostgREST) see the three mode schemas.
-- (Same as Dashboard -> Project Settings -> API -> "Exposed schemas": add student, teacher, general.)
-- =====================================================================================
alter role authenticator set pgrst.db_schemas = 'public, storage, graphql_public, student, teacher, general';
notify pgrst, 'reload config';
notify pgrst, 'reload schema';
