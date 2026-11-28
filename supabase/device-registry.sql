-- Applied to the shared project as confluence_owner_device_registry_rpc.
-- Reference only: do not rerun on a database where already applied.
begin;
grant usage on schema app_confluence to authenticated;
grant select on app_confluence.devices to authenticated;
grant insert(owner_uid,display_name,public_key_fingerprint) on app_confluence.devices to authenticated;
grant update(revoked_at) on app_confluence.devices to authenticated;
create policy confluence_device_read on app_confluence.devices for select to authenticated using (owner_uid=(select auth.uid()) and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false');
create policy confluence_device_insert on app_confluence.devices for insert to authenticated with check (owner_uid=(select auth.uid()) and revoked_at is null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false');
create policy confluence_device_revoke on app_confluence.devices for update to authenticated using (owner_uid=(select auth.uid()) and revoked_at is null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false') with check (owner_uid=(select auth.uid()) and revoked_at is not null and coalesce((select auth.jwt()->>'is_anonymous'),'false')='false');
create function public.confluence_list_devices() returns table(id uuid,display_name text,public_key_fingerprint text,created_at timestamptz,revoked_at timestamptz)
language sql stable security invoker set search_path='' as $$
 select d.id,d.display_name,d.public_key_fingerprint,d.created_at,d.revoked_at from app_confluence.devices d where d.owner_uid=(select auth.uid()) order by d.created_at desc,d.id limit 200
$$;
create function public.confluence_register_device(p_name text,p_fingerprint text) returns uuid
language plpgsql security invoker set search_path='' as $$
declare result uuid;
begin
 if auth.uid() is null or coalesce(auth.jwt()->>'is_anonymous','false')<>'false' then raise exception 'Sign in required' using errcode='42501'; end if;
 if p_name is null or length(btrim(p_name)) not between 1 and 120 or p_fingerprint is null or p_fingerprint !~ '^[a-f0-9]{64}$' then raise exception 'Invalid device' using errcode='22023'; end if;
 insert into app_confluence.devices(owner_uid,display_name,public_key_fingerprint) values(auth.uid(),btrim(p_name),p_fingerprint) returning id into result;
 return result;
end $$;
create function public.confluence_revoke_device(p_id uuid) returns boolean
language plpgsql security invoker set search_path='' as $$
begin
 update app_confluence.devices set revoked_at=now() where id=p_id and owner_uid=(select auth.uid()) and revoked_at is null;
 return found;
end $$;
revoke all on function public.confluence_list_devices(),public.confluence_register_device(text,text),public.confluence_revoke_device(uuid) from public,anon,service_role;
grant execute on function public.confluence_list_devices(),public.confluence_register_device(text,text),public.confluence_revoke_device(uuid) to authenticated;
update app_directory.app_routes set integration_status='in_progress' where repository='Confluence';
notify pgrst,'reload schema';
commit;
