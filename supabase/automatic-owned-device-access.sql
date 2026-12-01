-- Automatic browser device registration and targeted same-account signaling.
-- Device secrets are separate from public certificate fingerprints and never returned.
create table if not exists confluence_internal.device_keys (
 device_id uuid primary key references app_confluence.devices(id) on delete cascade,
 secret_hash bytea not null,
 online_until timestamptz
);
create table if not exists confluence_internal.device_requests (
 id uuid primary key default gen_random_uuid(),
 owner_uid uuid not null references auth.users(id) on delete cascade,
 requester uuid not null references app_confluence.devices(id) on delete cascade,
 host uuid not null references app_confluence.devices(id) on delete cascade,
 offer text, answer text,
 expires_at timestamptz not null default now()+interval '30 minutes',
 created_at timestamptz not null default now(),
 check (requester<>host),
 check (offer is null or length(offer) between 3 and 200000),
 check (answer is null or length(answer) between 3 and 200000)
);
create index if not exists device_requests_host_idx on confluence_internal.device_requests(host,expires_at);
alter table confluence_internal.device_keys enable row level security;
alter table confluence_internal.device_requests enable row level security;
revoke all on confluence_internal.device_keys,confluence_internal.device_requests from public,anon,authenticated;
create or replace function confluence_internal.owned_device(p_action text,p_device uuid,p_secret text,p_target uuid,p_request uuid,p_sdp text,p_name text,p_fingerprint text,p_offset integer)
returns jsonb language plpgsql security definer set search_path='' as $$
declare u uuid:=auth.uid(); d uuid; fp text; outv jsonb; ok boolean; hash bytea;
begin
 if u is null or coalesce(auth.jwt()->>'is_anonymous','false')<>'false' then raise exception 'Sign in required' using errcode='42501'; end if;
 if p_action='list' then
  return coalesce((select jsonb_agg(to_jsonb(x)) from (select d.id,d.display_name,d.public_key_fingerprint,d.created_at,d.revoked_at,k.device_id is not null as automatic,(d.revoked_at is null and coalesce(k.online_until>now(),false)) as online from app_confluence.devices d left join confluence_internal.device_keys k on k.device_id=d.id where d.owner_uid=u order by d.created_at desc,d.id limit 200 offset greatest(coalesce(p_offset,0),0)) x),'[]'::jsonb);
 end if;
 if p_secret is null or p_secret !~ '^[a-f0-9]{64}$' then raise exception 'Device credential required' using errcode='42501'; end if;
 hash:=pg_catalog.sha256(pg_catalog.decode(p_secret,'hex'));
 if p_action='register' then
  if p_name is null or length(btrim(p_name)) not between 1 and 120 or p_fingerprint is null or p_fingerprint !~ '^[a-f0-9]{64}$' then raise exception 'Invalid device' using errcode='22023';end if;
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(u::text||p_fingerprint,0));
  select x.id into d from app_confluence.devices x join confluence_internal.device_keys k on k.device_id=x.id where x.owner_uid=u and x.public_key_fingerprint=p_fingerprint and x.revoked_at is null and k.secret_hash=hash;
  if d is null then
   insert into app_confluence.devices(owner_uid,display_name,public_key_fingerprint) values(u,btrim(p_name),p_fingerprint) returning id into d;
   insert into confluence_internal.device_keys(device_id,secret_hash) values(d,hash);
  end if;
  return to_jsonb(d);
 end if;
 select x.public_key_fingerprint into fp from app_confluence.devices x join confluence_internal.device_keys k on k.device_id=x.id where x.id=p_device and x.owner_uid=u and x.revoked_at is null and k.secret_hash=hash;
 if fp is null then raise exception 'Device registration unavailable or revoked' using errcode='42501'; end if;
 if p_action='online' then update confluence_internal.device_keys set online_until=now()+interval '20 seconds' where device_id=p_device; return 'true'::jsonb; end if;
 if p_action='offline' then
  update confluence_internal.device_keys set online_until=null where device_id=p_device;
  delete from confluence_internal.device_requests where owner_uid=u and host=p_device;
  return 'true'::jsonb;
 end if;
 if p_action='pending' then
  return coalesce((select jsonb_agg(to_jsonb(x)) from (select r.id,d.display_name as name from confluence_internal.device_requests r join app_confluence.devices d on d.id=r.requester join confluence_internal.device_keys k on k.device_id=r.host where r.owner_uid=u and r.host=p_device and r.offer is null and r.expires_at>now() and d.owner_uid=u and d.revoked_at is null and k.online_until>now() order by r.created_at desc limit 20) x),'[]'::jsonb);
 end if;
 if p_action='create' then
  if p_target is null or p_target=p_device or not exists(select 1 from app_confluence.devices x join confluence_internal.device_keys k on k.device_id=x.id where x.id=p_target and x.owner_uid=u and x.revoked_at is null and k.online_until>now()) then raise exception 'Target device is offline or unavailable' using errcode='42501';end if;
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(p_device::text||p_target::text,0));
  delete from confluence_internal.device_requests where owner_uid=u and requester=p_device and (host=p_target or expires_at<=now());
  insert into confluence_internal.device_requests(owner_uid,requester,host) values(u,p_device,p_target) returning id into d;
  return to_jsonb(d);
 end if;
 if p_action='cancel' then delete from confluence_internal.device_requests where id=p_request and owner_uid=u and p_device in(requester,host);return to_jsonb(found);end if;
 -- All other request operations require two active registrations of the same owner.
 if not exists(select 1 from confluence_internal.device_requests r join app_confluence.devices a on a.id=r.requester join app_confluence.devices b on b.id=r.host where r.id=p_request and r.owner_uid=u and p_device in(r.requester,r.host) and r.expires_at>now() and a.owner_uid=u and b.owner_uid=u and a.revoked_at is null and b.revoked_at is null) then
  if p_action='read' then return 'null'::jsonb;else return 'false'::jsonb;end if;
 end if;
 if p_action='read' then select jsonb_build_object('offer',r.offer,'answer',r.answer) into outv from confluence_internal.device_requests r where r.id=p_request;return outv;end if;
 if p_action in('offer','answer') then
  if p_sdp is null or length(p_sdp)>200000 or p_sdp not like 'v=0%' or coalesce(replace(lower((regexp_match(p_sdp,'a=fingerprint:sha-256 ([0-9A-Fa-f:]+)'))[1]),':',''),'')<>fp then raise exception 'Device certificate fingerprint mismatch' using errcode='42501';end if;
  if p_action='offer' then update confluence_internal.device_requests set offer=p_sdp where id=p_request and host=p_device and offer is null;
  else update confluence_internal.device_requests set answer=p_sdp where id=p_request and requester=p_device and offer is not null and answer is null;end if;
  return to_jsonb(found);
 end if;
 if p_action='renew' then update confluence_internal.device_requests set expires_at=now()+interval '30 minutes' where id=p_request and host=p_device and offer is not null and answer is not null and exists(select 1 from confluence_internal.device_keys where device_id=p_device and online_until>now());return to_jsonb(found);end if;
 raise exception 'Unsupported device operation' using errcode='22023';
end $$;
revoke all on function confluence_internal.owned_device(text,uuid,text,uuid,uuid,text,text,text,integer) from public,anon,service_role;
grant execute on function confluence_internal.owned_device(text,uuid,text,uuid,uuid,text,text,text,integer) to authenticated;
create or replace function public.confluence_owned_device(p_action text,p_device uuid default null,p_secret text default null,p_target uuid default null,p_request uuid default null,p_sdp text default null,p_name text default null,p_fingerprint text default null,p_offset integer default 0)
returns jsonb language sql security invoker set search_path='' as $$
 select confluence_internal.owned_device(p_action,p_device,p_secret,p_target,p_request,p_sdp,p_name,p_fingerprint,p_offset)
$$;
revoke all on function public.confluence_owned_device(text,uuid,text,uuid,uuid,text,text,text,integer) from public,anon,service_role;
grant execute on function public.confluence_owned_device(text,uuid,text,uuid,uuid,text,text,text,integer) to authenticated;
notify pgrst,'reload schema';
