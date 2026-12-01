-- Each explicit Access attempt gets a fresh browser session, never a stale SDP.
-- Standing friend privileges remain untouched; native transport is untouched.
create or replace function public.confluence_browser_request_create(p_contact uuid)
returns uuid language plpgsql security invoker set search_path = '' as $function$
declare result uuid; host uuid; requester uuid := auth.uid();
begin
 if requester is null or coalesce(auth.jwt()->>'is_anonymous','false')='true' then
  raise exception 'Authenticated account required' using errcode='42501';
 end if;
 select case when sender=requester then recipient else sender end into host
 from app_confluence.contacts where id=p_contact and state='accepted' and requester in(sender,recipient);
 if host is null or not public.confluence_access_granted(p_contact,host) then
  raise exception 'Accepted contact with access permission required' using errcode='42501';
 end if;
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(requester::text || ':' || p_contact::text,0));
 delete from app_confluence.screen_requests
 where contact_id=p_contact and requester_id=requester and transport='browser';
 insert into app_confluence.screen_requests(contact_id,host_id,transport)
 values(p_contact,host,'browser') returning id into result;
 return result;
end
$function$;
notify pgrst,'reload schema';
