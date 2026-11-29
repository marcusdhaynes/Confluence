-- Fix: confluence_request_contact failed with HTTP 500 (Postgres 42P17:
-- infinite recursion detected in policy for relation "contacts").
-- Cause: policy contacts_insert checked discoverability by querying
-- app_confluence.profiles directly, while policy profiles_read queries
-- app_confluence.contacts — mutually referencing RLS policies recurse
-- on INSERT into contacts. Route the check through a SECURITY DEFINER
-- helper (runs as owner, bypasses RLS expansion) to break the cycle.
-- Applied live to project tbrqqjrzknhdnwcpkqro on 2026-11-29.
-- Rollback: drop function public.confluence_profile_discoverable(uuid);
-- and recreate contacts_insert with the original inline EXISTS check
-- from supabase/contacts.sql.
begin;
create or replace function public.confluence_profile_discoverable(p_user uuid) returns boolean language sql stable security definer set search_path='' as $$select exists(select 1 from app_confluence.profiles p where p.user_id=p_user and p.discoverable)$$;
revoke all on function public.confluence_profile_discoverable(uuid) from public,anon,service_role;
grant execute on function public.confluence_profile_discoverable(uuid) to authenticated;
drop policy contacts_insert on app_confluence.contacts;
create policy contacts_insert on app_confluence.contacts for insert to authenticated with check ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and sender=(select auth.uid()) and state='pending' and public.confluence_profile_discoverable(recipient));
notify pgrst,'reload schema';
commit;
