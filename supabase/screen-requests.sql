-- Permission-based screen access requests for Confluence.
-- A viewer who has been granted permissions by a friend (a contact_permissions
-- row owned by that friend with at least one of keyboard/mouse/gamepad on)
-- can send a screen request directly: no invitation needs to be created by
-- the host first. The host's open Confluence tab is prompted and, with one
-- Share click, publishes the WebRTC offer onto the request; the viewer then
-- answers and the session connects. Applied live to project
-- tbrqqjrzknhdnwcpkqro on 2026-11-29. Additive only: friend_invites and the
-- manual/self invitation flows are unchanged.
begin;
create table app_confluence.screen_requests (
 id uuid primary key default gen_random_uuid(),
 contact_id uuid not null references app_confluence.contacts(id) on delete cascade,
 requester_id uuid not null references app_confluence.profiles(user_id) on delete cascade default auth.uid(),
 host_id uuid not null references app_confluence.profiles(user_id) on delete cascade,
 offer text check(offer is null or (octet_length(offer) between 3 and 200000 and left(offer,3)='v=0')),
 answer text check(answer is null or (octet_length(answer) between 3 and 200000 and left(answer,3)='v=0')),
 created_at timestamptz not null default now(),
 expires_at timestamptz not null default (now()+interval '30 minutes'),
 check(requester_id<>host_id)
);
create index confluence_screen_requests_contact on app_confluence.screen_requests(contact_id);
create index confluence_screen_requests_host on app_confluence.screen_requests(host_id);
create index confluence_screen_requests_requester on app_confluence.screen_requests(requester_id);
alter table app_confluence.screen_requests enable row level security;
revoke all on app_confluence.screen_requests from public,anon,authenticated;
grant select on app_confluence.screen_requests to authenticated;
grant insert(contact_id,host_id) on app_confluence.screen_requests to authenticated;
grant update(offer,answer) on app_confluence.screen_requests to authenticated;
grant delete on app_confluence.screen_requests to authenticated;
create policy screen_requests_read on app_confluence.screen_requests for select to authenticated using ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and (select auth.uid()) in(requester_id,host_id) and expires_at>now() and exists(select 1 from app_confluence.contacts c where c.id=contact_id and c.state='accepted' and (select auth.uid()) in(c.sender,c.recipient)));
create policy screen_requests_insert on app_confluence.screen_requests for insert to authenticated with check ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and requester_id=(select auth.uid()) and offer is null and answer is null and exists(select 1 from app_confluence.contacts c where c.id=contact_id and c.state='accepted' and ((c.sender=requester_id and c.recipient=host_id) or (c.sender=host_id and c.recipient=requester_id))) and public.confluence_access_granted(contact_id,host_id));
create policy screen_requests_offer on app_confluence.screen_requests for update to authenticated using ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and host_id=(select auth.uid()) and offer is null and expires_at>now()) with check ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and host_id=(select auth.uid()) and offer is not null and expires_at>now());
create policy screen_requests_answer on app_confluence.screen_requests for update to authenticated using ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and requester_id=(select auth.uid()) and answer is null and offer is not null and expires_at>now()) with check ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and requester_id=(select auth.uid()) and answer is not null and expires_at>now());
create policy screen_requests_delete on app_confluence.screen_requests for delete to authenticated using ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and (select auth.uid()) in(requester_id,host_id));
create function public.confluence_access_granted(p_contact uuid,p_host uuid) returns boolean language sql stable security definer set search_path='' as $$select exists(select 1 from app_confluence.contact_permissions cp where cp.contact_id=p_contact and cp.owner_id=p_host and (cp.keyboard or cp.mouse or cp.gamepad))$$;
revoke all on function public.confluence_access_granted(uuid,uuid) from public,anon,service_role;
grant execute on function public.confluence_access_granted(uuid,uuid) to authenticated;
create function public.confluence_screen_request_create(p_contact uuid) returns uuid language plpgsql security invoker set search_path='' as $$declare result uuid; host uuid; begin select case when sender=(select auth.uid()) then recipient else sender end into host from app_confluence.contacts where id=p_contact and state='accepted' and (select auth.uid()) in(sender,recipient); if host is null then raise exception 'Accepted contact required' using errcode='42501'; end if; if not public.confluence_access_granted(p_contact,host) then raise exception 'This friend has not granted you access permissions' using errcode='42501'; end if; select id into result from app_confluence.screen_requests where contact_id=p_contact and requester_id=(select auth.uid()) and answer is null and expires_at>now() order by created_at desc limit 1; if result is not null then return result; end if; delete from app_confluence.screen_requests where contact_id=p_contact and requester_id=(select auth.uid()); insert into app_confluence.screen_requests(contact_id,host_id) values(p_contact,host) returning id into result; return result; end$$;
create function public.confluence_screen_request_list() returns table(id uuid,contact_id uuid,incoming boolean,requester_name text,has_offer boolean,expires_at timestamptz) language sql stable security invoker set search_path='' as $$select r.id,r.contact_id,r.host_id=(select auth.uid()),p.display_name||' · @'||p.handle,r.offer is not null,r.expires_at from app_confluence.screen_requests r join app_confluence.profiles p on p.user_id=r.requester_id where (select auth.uid()) in(r.requester_id,r.host_id) and r.answer is null and r.expires_at>now() order by r.created_at desc limit 20$$;
create function public.confluence_screen_request_read(p_id uuid) returns table(offer text,answer text) language sql stable security invoker set search_path='' as $$select r.offer,r.answer from app_confluence.screen_requests r where r.id=p_id$$;
create function public.confluence_screen_request_offer(p_id uuid,p_offer text) returns boolean language plpgsql security invoker set search_path='' as $$begin update app_confluence.screen_requests set offer=p_offer where id=p_id and host_id=(select auth.uid()) and offer is null and expires_at>now(); return found; end$$;
create function public.confluence_screen_request_answer(p_id uuid,p_answer text) returns boolean language plpgsql security invoker set search_path='' as $$begin update app_confluence.screen_requests set answer=p_answer where id=p_id and requester_id=(select auth.uid()) and answer is null and offer is not null and expires_at>now(); return found; end$$;
create function public.confluence_screen_request_cancel(p_id uuid) returns boolean language plpgsql security invoker set search_path='' as $$begin delete from app_confluence.screen_requests where id=p_id and (select auth.uid()) in(requester_id,host_id); return found; end$$;
revoke all on function public.confluence_screen_request_create(uuid) from public,anon,service_role;
grant execute on function public.confluence_screen_request_create(uuid) to authenticated;
revoke all on function public.confluence_screen_request_list() from public,anon,service_role;
grant execute on function public.confluence_screen_request_list() to authenticated;
revoke all on function public.confluence_screen_request_read(uuid) from public,anon,service_role;
grant execute on function public.confluence_screen_request_read(uuid) to authenticated;
revoke all on function public.confluence_screen_request_offer(uuid,text) from public,anon,service_role;
grant execute on function public.confluence_screen_request_offer(uuid,text) to authenticated;
revoke all on function public.confluence_screen_request_answer(uuid,text) from public,anon,service_role;
grant execute on function public.confluence_screen_request_answer(uuid,text) to authenticated;
revoke all on function public.confluence_screen_request_cancel(uuid) from public,anon,service_role;
grant execute on function public.confluence_screen_request_cancel(uuid) to authenticated;
commit;
notify pgrst,'reload schema';
