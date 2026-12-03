create table if not exists confluence_internal.account_presence (owner_uid uuid primary key references auth.users(id) on delete cascade,seen_until timestamptz not null);
alter table confluence_internal.account_presence enable row level security;
revoke all on confluence_internal.account_presence from public,anon,authenticated;
create or replace function confluence_internal.quick_presence() returns jsonb language plpgsql security definer set search_path='' as $$
declare u uuid:=auth.uid();
begin
 if u is null or coalesce(auth.jwt()->>'is_anonymous','false')<>'false' then raise exception 'Sign in required' using errcode='42501';end if;
 insert into confluence_internal.account_presence(owner_uid,seen_until) values(u,now()+interval '90 seconds') on conflict(owner_uid) do update set seen_until=excluded.seen_until;
 return coalesce((select jsonb_agg(jsonb_build_object('id',c.id,'online',exists(select 1 from confluence_internal.account_presence a where a.owner_uid=case when c.sender=u then c.recipient else c.sender end and a.seen_until>now()) or exists(select 1 from app_confluence.devices d join confluence_internal.device_keys k on k.device_id=d.id where d.owner_uid=case when c.sender=u then c.recipient else c.sender end and d.revoked_at is null and (k.online_until>now() or k.browser_seen_until>now())))) from app_confluence.contacts c where c.state='accepted' and u in(c.sender,c.recipient)),'[]'::jsonb);
end $$;
revoke all on function confluence_internal.quick_presence() from public,anon,service_role;
grant execute on function confluence_internal.quick_presence() to authenticated;
create or replace function public.confluence_quick_presence() returns jsonb language sql security invoker set search_path='' as $$ select confluence_internal.quick_presence() $$;
revoke all on function public.confluence_quick_presence() from public,anon,service_role;
grant execute on function public.confluence_quick_presence() to authenticated;
notify pgrst,'reload schema';