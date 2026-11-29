begin;
create table app_confluence.profiles (
 user_id uuid primary key references auth.users(id) on delete cascade default auth.uid(),
 handle text not null unique check(handle ~ '^[a-z0-9_]{3,24}$'),
 display_name text not null check(length(btrim(display_name)) between 1 and 60),
 discoverable boolean not null default false
);
create table app_confluence.contacts (
 id uuid primary key default gen_random_uuid(),
 sender uuid not null references app_confluence.profiles(user_id) on delete cascade default auth.uid(),
 recipient uuid not null references app_confluence.profiles(user_id) on delete cascade,
 state text not null default 'pending' check(state in ('pending','accepted')),
 created_at timestamptz not null default now(),
 check(sender<>recipient)
);
create unique index confluence_contact_pair on app_confluence.contacts(least(sender,recipient),greatest(sender,recipient));
create index confluence_contacts_recipient on app_confluence.contacts(recipient);
create index confluence_contacts_sender on app_confluence.contacts(sender);
create table app_confluence.contact_permissions (
 contact_id uuid not null references app_confluence.contacts(id) on delete cascade,
 owner_id uuid not null references app_confluence.profiles(user_id) on delete cascade default auth.uid(),
 keyboard boolean not null default false, mouse boolean not null default false, gamepad boolean not null default false,
 primary key(contact_id,owner_id)
);
create table app_confluence.friend_invites (
 id uuid primary key default gen_random_uuid(),
 contact_id uuid not null references app_confluence.contacts(id) on delete cascade,
 host_id uuid not null references app_confluence.profiles(user_id) on delete cascade default auth.uid(),
 guest_id uuid not null references app_confluence.profiles(user_id) on delete cascade,
 label text not null check(length(btrim(label)) between 1 and 80),
 offer text not null check(octet_length(offer) between 3 and 200000 and left(offer,3)='v=0'),
 answer text check(answer is null or (octet_length(answer) between 3 and 200000 and left(answer,3)='v=0')),
 expires_at timestamptz not null default (now()+interval '30 minutes'),
 check(host_id<>guest_id)
);
create index confluence_friend_invites_contact on app_confluence.friend_invites(contact_id);
create index confluence_friend_invites_host on app_confluence.friend_invites(host_id);
create index confluence_friend_invites_guest on app_confluence.friend_invites(guest_id);
alter table app_confluence.profiles enable row level security;
alter table app_confluence.contacts enable row level security;
alter table app_confluence.contact_permissions enable row level security;
alter table app_confluence.friend_invites enable row level security;
revoke all on app_confluence.profiles,app_confluence.contacts,app_confluence.contact_permissions,app_confluence.friend_invites from public,anon,authenticated;
grant select on app_confluence.profiles,app_confluence.contacts,app_confluence.contact_permissions,app_confluence.friend_invites to authenticated;
grant insert(handle,display_name,discoverable), update(handle,display_name,discoverable) on app_confluence.profiles to authenticated;
grant insert(recipient), update(state) on app_confluence.contacts to authenticated;
grant delete on app_confluence.contacts to authenticated;
grant insert(contact_id,keyboard,mouse,gamepad), update(keyboard,mouse,gamepad) on app_confluence.contact_permissions to authenticated;
grant insert(contact_id,guest_id,label,offer), update(answer) on app_confluence.friend_invites to authenticated;
grant delete on app_confluence.friend_invites to authenticated;
create policy profiles_read on app_confluence.profiles for select to authenticated using ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and (user_id=(select auth.uid()) or discoverable or exists(select 1 from app_confluence.contacts c where (c.sender=user_id and c.recipient=(select auth.uid())) or (c.recipient=user_id and c.sender=(select auth.uid())))));
create policy profiles_insert on app_confluence.profiles for insert to authenticated with check ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and user_id=(select auth.uid()));
create policy profiles_update on app_confluence.profiles for update to authenticated using ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and user_id=(select auth.uid())) with check ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and user_id=(select auth.uid()));
create policy contacts_read on app_confluence.contacts for select to authenticated using ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and (select auth.uid()) in (sender,recipient));
create policy contacts_insert on app_confluence.contacts for insert to authenticated with check ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and sender=(select auth.uid()) and state='pending' and exists(select 1 from app_confluence.profiles p where p.user_id=recipient and p.discoverable));
create policy contacts_accept on app_confluence.contacts for update to authenticated using ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and recipient=(select auth.uid()) and state='pending') with check ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and recipient=(select auth.uid()) and state='accepted');
create policy contacts_delete on app_confluence.contacts for delete to authenticated using ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and (select auth.uid()) in (sender,recipient));
create policy permissions_read on app_confluence.contact_permissions for select to authenticated using ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and owner_id=(select auth.uid()) and exists(select 1 from app_confluence.contacts c where c.id=contact_id and c.state='accepted' and (select auth.uid()) in(c.sender,c.recipient)));
create policy permissions_insert on app_confluence.contact_permissions for insert to authenticated with check ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and owner_id=(select auth.uid()) and exists(select 1 from app_confluence.contacts c where c.id=contact_id and c.state='accepted' and (select auth.uid()) in(c.sender,c.recipient)));
create policy permissions_update on app_confluence.contact_permissions for update to authenticated using ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and owner_id=(select auth.uid()) and exists(select 1 from app_confluence.contacts c where c.id=contact_id and c.state='accepted' and (select auth.uid()) in(c.sender,c.recipient))) with check ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and owner_id=(select auth.uid()) and exists(select 1 from app_confluence.contacts c where c.id=contact_id and c.state='accepted' and (select auth.uid()) in(c.sender,c.recipient)));
create policy friend_invites_read on app_confluence.friend_invites for select to authenticated using ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and (select auth.uid()) in(host_id,guest_id) and expires_at>now() and exists(select 1 from app_confluence.contacts c where c.id=contact_id and c.state='accepted' and (select auth.uid()) in(c.sender,c.recipient)));
create policy friend_invites_insert on app_confluence.friend_invites for insert to authenticated with check ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and host_id=(select auth.uid()) and answer is null and exists(select 1 from app_confluence.contacts c where c.id=contact_id and c.state='accepted' and ((c.sender=host_id and c.recipient=guest_id) or (c.sender=guest_id and c.recipient=host_id))));
create policy friend_invites_answer on app_confluence.friend_invites for update to authenticated using ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and guest_id=(select auth.uid()) and answer is null and expires_at>now()) with check ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and guest_id=(select auth.uid()) and answer is not null and expires_at>now());
create policy friend_invites_delete on app_confluence.friend_invites for delete to authenticated using ((select auth.uid()) is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false' and host_id=(select auth.uid()));
create function public.confluence_profile() returns table(handle text,display_name text,discoverable boolean) language sql stable security invoker set search_path='' as $$select p.handle,p.display_name,p.discoverable from app_confluence.profiles p where p.user_id=(select auth.uid())$$;
create function public.confluence_save_profile(p_handle text,p_name text,p_discoverable boolean) returns void language sql security invoker set search_path='' as $$insert into app_confluence.profiles(handle,display_name,discoverable) values(lower(btrim(p_handle)),btrim(p_name),p_discoverable) on conflict(user_id) do update set handle=excluded.handle,display_name=excluded.display_name,discoverable=excluded.discoverable$$;
create function public.confluence_find_contact(p_handle text) returns table(user_id uuid,handle text,display_name text) language sql stable security invoker set search_path='' as $$select p.user_id,p.handle,p.display_name from app_confluence.profiles p where p.discoverable and p.handle=lower(btrim(p_handle)) and p.user_id<>(select auth.uid()) limit 1$$;
create function public.confluence_contacts() returns table(id uuid,handle text,display_name text,state text,incoming boolean,keyboard boolean,mouse boolean,gamepad boolean) language sql stable security invoker set search_path='' as $$select c.id,p.handle,p.display_name,c.state,c.recipient=(select auth.uid()),coalesce(g.keyboard,false),coalesce(g.mouse,false),coalesce(g.gamepad,false) from app_confluence.contacts c join app_confluence.profiles p on p.user_id=case when c.sender=(select auth.uid()) then c.recipient else c.sender end left join app_confluence.contact_permissions g on g.contact_id=c.id and g.owner_id=(select auth.uid()) order by c.created_at desc limit 200$$;
create function public.confluence_request_contact(p_user uuid) returns uuid language sql security invoker set search_path='' as $$insert into app_confluence.contacts(recipient) values(p_user) returning id$$;
create function public.confluence_accept_contact(p_id uuid) returns boolean language plpgsql security invoker set search_path='' as $$begin update app_confluence.contacts set state='accepted' where id=p_id and recipient=(select auth.uid()) and state='pending'; return found; end$$;
create function public.confluence_remove_contact(p_id uuid) returns boolean language plpgsql security invoker set search_path='' as $$begin delete from app_confluence.contacts where id=p_id; return found; end$$;
create function public.confluence_save_permissions(p_id uuid,p_keyboard boolean,p_mouse boolean,p_gamepad boolean) returns void language sql security invoker set search_path='' as $$insert into app_confluence.contact_permissions(contact_id,keyboard,mouse,gamepad) values(p_id,p_keyboard,p_mouse,p_gamepad) on conflict(contact_id,owner_id) do update set keyboard=excluded.keyboard,mouse=excluded.mouse,gamepad=excluded.gamepad$$;
create function public.confluence_friend_invite_create(p_contact uuid,p_label text,p_offer text) returns uuid language plpgsql security invoker set search_path='' as $$declare result uuid; guest uuid; begin select case when sender=(select auth.uid()) then recipient else sender end into guest from app_confluence.contacts where id=p_contact and state='accepted'; if guest is null then raise exception 'Accepted contact required' using errcode='42501'; end if; delete from app_confluence.friend_invites where host_id=(select auth.uid()) and contact_id=p_contact; insert into app_confluence.friend_invites(contact_id,guest_id,label,offer) values(p_contact,guest,btrim(p_label),p_offer) returning id into result; return result; end$$;
create function public.confluence_friend_invite_list() returns table(id uuid,label text,expires_at timestamptz) language sql stable security invoker set search_path='' as $$select i.id,i.label||' · @'||p.handle,i.expires_at from app_confluence.friend_invites i join app_confluence.profiles p on p.user_id=i.host_id where i.guest_id=(select auth.uid()) and i.answer is null order by i.expires_at desc limit 20$$;
create function public.confluence_friend_invite_read(p_id uuid) returns table(offer text,answer text) language sql stable security invoker set search_path='' as $$select i.offer,i.answer from app_confluence.friend_invites i where i.id=p_id$$;
create function public.confluence_friend_invite_answer(p_id uuid,p_answer text) returns boolean language plpgsql security invoker set search_path='' as $$begin update app_confluence.friend_invites set answer=p_answer where id=p_id and guest_id=(select auth.uid()) and answer is null; return found; end$$;
create function public.confluence_friend_invite_cancel(p_id uuid) returns boolean language plpgsql security invoker set search_path='' as $$begin delete from app_confluence.friend_invites where id=p_id and host_id=(select auth.uid()); return found; end$$;
revoke all on function public.confluence_profile() from public,anon,service_role;
grant execute on function public.confluence_profile() to authenticated;
revoke all on function public.confluence_save_profile(text,text,boolean) from public,anon,service_role;
grant execute on function public.confluence_save_profile(text,text,boolean) to authenticated;
revoke all on function public.confluence_find_contact(text) from public,anon,service_role;
grant execute on function public.confluence_find_contact(text) to authenticated;
revoke all on function public.confluence_contacts() from public,anon,service_role;
grant execute on function public.confluence_contacts() to authenticated;
revoke all on function public.confluence_request_contact(uuid) from public,anon,service_role;
grant execute on function public.confluence_request_contact(uuid) to authenticated;
revoke all on function public.confluence_accept_contact(uuid) from public,anon,service_role;
grant execute on function public.confluence_accept_contact(uuid) to authenticated;
revoke all on function public.confluence_remove_contact(uuid) from public,anon,service_role;
grant execute on function public.confluence_remove_contact(uuid) to authenticated;
revoke all on function public.confluence_save_permissions(uuid,boolean,boolean,boolean) from public,anon,service_role;
grant execute on function public.confluence_save_permissions(uuid,boolean,boolean,boolean) to authenticated;
revoke all on function public.confluence_friend_invite_create(uuid,text,text) from public,anon,service_role;
grant execute on function public.confluence_friend_invite_create(uuid,text,text) to authenticated;
revoke all on function public.confluence_friend_invite_list() from public,anon,service_role;
grant execute on function public.confluence_friend_invite_list() to authenticated;
revoke all on function public.confluence_friend_invite_read(uuid) from public,anon,service_role;
grant execute on function public.confluence_friend_invite_read(uuid) to authenticated;
revoke all on function public.confluence_friend_invite_answer(uuid,text) from public,anon,service_role;
grant execute on function public.confluence_friend_invite_answer(uuid,text) to authenticated;
revoke all on function public.confluence_friend_invite_cancel(uuid) from public,anon,service_role;
grant execute on function public.confluence_friend_invite_cancel(uuid) to authenticated;
notify pgrst,'reload schema';
commit;