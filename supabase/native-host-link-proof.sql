-- Only a browser with a still-valid Somniel session can create a scoped host-link proof.
create schema if not exists confluence_host_link;
revoke all on schema confluence_host_link from public;
grant usage on schema confluence_host_link to anon,authenticated;
create table if not exists confluence_host_link.proofs(
 hash bytea primary key, owner_uid uuid not null references auth.users(id) on delete cascade,
 session_id uuid not null, expires_at timestamptz not null
);
create table if not exists confluence_host_link.hosts(
 hash bytea primary key, owner_uid uuid not null references auth.users(id) on delete cascade,
 session_id uuid not null, device_id uuid references app_confluence.devices(id) on delete cascade,
 created_at timestamptz not null default now()
);
alter table confluence_host_link.proofs enable row level security;
alter table confluence_host_link.hosts enable row level security;
revoke all on confluence_host_link.proofs,confluence_host_link.hosts from public,anon,authenticated;
create or replace function confluence_host_link.link(p_action text,p_proof text,p_challenge text)
returns boolean language plpgsql security definer set search_path='' as $$
declare u uuid; sid uuid; h bytea;
begin
 if p_proof is null or p_proof !~ '^[a-f0-9]{64}$' then return false;end if;
 h:=pg_catalog.sha256(pg_catalog.decode(p_proof,'hex'));
 if p_action='remember' then
  u:=auth.uid();
  if u is null or coalesce(auth.jwt()->>'is_anonymous','false')<>'false' then return false;end if;
  sid:=nullif(auth.jwt()->>'session_id','')::uuid;
  if not exists(select 1 from auth.sessions s where s.id=sid and s.user_id=u and (s.not_after is null or s.not_after>now())) then return false;end if;
  delete from confluence_host_link.proofs where session_id=sid and expires_at<=now();
  insert into confluence_host_link.proofs(hash,owner_uid,session_id,expires_at) values(h,u,sid,now()+interval '30 days') on conflict(hash) do update set expires_at=excluded.expires_at where confluence_host_link.proofs.owner_uid=u and confluence_host_link.proofs.session_id=sid;
  return found;
 elsif p_action='forget' then
  delete from confluence_host_link.proofs where hash=h and owner_uid=auth.uid();
  return found;
 elsif p_action='link' then
  if p_challenge is null or p_challenge !~ '^[a-f0-9]{64}$' then return false;end if;
  select p.owner_uid,p.session_id into u,sid from confluence_host_link.proofs p join auth.sessions s on s.id=p.session_id and s.user_id=p.owner_uid where p.hash=h and p.expires_at>now() and (s.not_after is null or s.not_after>now());
  if u is null then return false;end if;
  insert into confluence_host_link.hosts(hash,owner_uid,session_id) values(pg_catalog.decode(p_challenge,'hex'),u,sid) on conflict(hash) do nothing;
  return exists(select 1 from confluence_host_link.hosts l where l.hash=pg_catalog.decode(p_challenge,'hex') and l.owner_uid=u and l.session_id=sid);
 end if;
 return false;
end $$;
revoke all on function confluence_host_link.link(text,text,text) from public,service_role;
grant execute on function confluence_host_link.link(text,text,text) to anon,authenticated;
create or replace function public.confluence_native_link(p_action text,p_proof text,p_challenge text default null)
returns boolean language sql security invoker set search_path='' as $$ select confluence_host_link.link(p_action,p_proof,p_challenge) $$;
revoke all on function public.confluence_native_link(text,text,text) from public,service_role;
grant execute on function public.confluence_native_link(text,text,text) to anon,authenticated;
notify pgrst,'reload schema';
