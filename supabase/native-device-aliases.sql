alter table confluence_host_link.proofs add column if not exists browser_device_id uuid references app_confluence.devices(id) on delete set null;
alter table confluence_host_link.hosts add column if not exists browser_device_id uuid references app_confluence.devices(id) on delete set null;
create table if not exists confluence_host_link.device_aliases(
 browser_id uuid primary key references app_confluence.devices(id) on delete cascade,
 native_id uuid not null unique references app_confluence.devices(id) on delete cascade,
 owner_uid uuid not null references auth.users(id) on delete cascade,
 check(browser_id<>native_id)
);
alter table confluence_host_link.device_aliases enable row level security;
revoke all on confluence_host_link.device_aliases from public,anon,authenticated;
create or replace function confluence_host_link.bind_browser(p_proof text,p_device uuid,p_device_secret text)
returns boolean language plpgsql security definer set search_path='' as $$
declare u uuid:=auth.uid(); sid uuid:=nullif(auth.jwt()->>'session_id','')::uuid;
begin
 if u is null or coalesce(auth.jwt()->>'is_anonymous','false')<>'false' or p_proof is null or p_proof !~ '^[a-f0-9]{64}$' or p_device_secret is null or p_device_secret !~ '^[a-f0-9]{64}$' then return false;end if;
 if not exists(select 1 from app_confluence.devices d join confluence_internal.device_keys k on k.device_id=d.id where d.id=p_device and d.owner_uid=u and d.revoked_at is null and k.secret_hash=pg_catalog.sha256(pg_catalog.decode(p_device_secret,'hex'))) then return false;end if;
 update confluence_host_link.proofs set browser_device_id=p_device where hash=pg_catalog.sha256(pg_catalog.decode(p_proof,'hex')) and owner_uid=u and session_id=sid and expires_at>now();
 return found;
end $$;
revoke all on function confluence_host_link.bind_browser(text,uuid,text) from public,anon,service_role;
grant execute on function confluence_host_link.bind_browser(text,uuid,text) to authenticated;
create or replace function public.confluence_native_link_device(p_proof text,p_device uuid,p_device_secret text)
returns boolean language sql security invoker set search_path='' as $$ select confluence_host_link.bind_browser(p_proof,p_device,p_device_secret) $$;
revoke all on function public.confluence_native_link_device(text,uuid,text) from public,anon,service_role;
grant execute on function public.confluence_native_link_device(text,uuid,text) to authenticated;
create or replace function confluence_host_link.bind_native_alias(p_hash bytea,p_native uuid)
returns void language plpgsql security definer set search_path='' as $$
begin
 insert into confluence_host_link.device_aliases(browser_id,native_id,owner_uid)
 select l.browser_device_id,p_native,l.owner_uid from confluence_host_link.hosts l join app_confluence.devices b on b.id=l.browser_device_id and b.owner_uid=l.owner_uid and b.revoked_at is null join app_confluence.devices n on n.id=p_native and n.owner_uid=l.owner_uid and n.revoked_at is null where l.hash=p_hash and l.browser_device_id<>p_native
 on conflict(browser_id) do update set native_id=excluded.native_id where confluence_host_link.device_aliases.owner_uid=excluded.owner_uid and not exists(select 1 from confluence_host_link.device_aliases x where x.native_id=excluded.native_id and x.browser_id<>excluded.browser_id);
 exception when unique_violation then null;
end $$;
revoke all on function confluence_host_link.bind_native_alias(bytea,uuid) from public,anon,authenticated,service_role;
notify pgrst,'reload schema';