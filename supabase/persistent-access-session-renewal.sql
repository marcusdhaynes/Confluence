-- Persistent Access: renew an established browser-transport session only
-- for its authenticated host while its standing friend grant remains valid.
-- Pending requests keep their original expiry; expired/revoked sessions cannot revive.
create schema if not exists confluence_internal;
revoke all on schema confluence_internal from public, anon;
grant usage on schema confluence_internal to authenticated;

create or replace function confluence_internal.renew_browser_session(p_id uuid)
returns boolean language plpgsql security definer set search_path = '' as $function$
begin
 if auth.uid() is null or coalesce(auth.jwt()->>'is_anonymous','false')='true' then
  return false;
 end if;
 update app_confluence.screen_requests r
 set expires_at = greatest(r.expires_at, now() + interval '30 minutes')
 where r.id=p_id and r.host_id=auth.uid() and r.transport='browser'
 and r.offer is not null and r.answer is not null and r.expires_at>now()
 and public.confluence_access_granted(r.contact_id,r.host_id)
 and exists(select 1 from app_confluence.contact_permissions cp
  where cp.contact_id=r.contact_id and cp.owner_id=r.host_id and cp.screen_access is true);
 return found;
end
$function$;
revoke all on function confluence_internal.renew_browser_session(uuid) from public, anon, service_role;
grant execute on function confluence_internal.renew_browser_session(uuid) to authenticated;
create or replace function public.confluence_browser_session_renew(p_id uuid)
returns boolean language sql security invoker set search_path='' as $function$
 select confluence_internal.renew_browser_session(p_id)
$function$;
revoke all on function public.confluence_browser_session_renew(uuid) from public, anon, service_role;
grant execute on function public.confluence_browser_session_renew(uuid) to authenticated;
notify pgrst,'reload schema';
