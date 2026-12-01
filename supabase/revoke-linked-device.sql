create or replace function confluence_host_link.revoke_device(p_id uuid)
returns boolean language plpgsql security definer set search_path='' as $$
declare u uuid:=auth.uid(); ids uuid[]; changed boolean;
begin
 if u is null or coalesce(auth.jwt()->>'is_anonymous','false')<>'false' then return false;end if;
 if not exists(select 1 from app_confluence.devices where id=p_id and owner_uid=u and revoked_at is null) then return false;end if;
 select array_agg(distinct x) into ids from (select p_id as x union all select native_id from confluence_host_link.device_aliases where browser_id=p_id and owner_uid=u union all select browser_id from confluence_host_link.device_aliases where native_id=p_id and owner_uid=u) q;
 update app_confluence.devices set revoked_at=now() where id=any(ids) and owner_uid=u and revoked_at is null;
 changed:=found;
 update confluence_internal.device_keys set online_until=null where device_id=any(ids);
 delete from confluence_internal.device_requests where owner_uid=u and (requester=any(ids) or host=any(ids));
 return changed;
end $$;
revoke all on function confluence_host_link.revoke_device(uuid) from public,anon,service_role;
grant execute on function confluence_host_link.revoke_device(uuid) to authenticated;
create or replace function public.confluence_revoke_device(p_id uuid)
returns boolean language sql security invoker set search_path='' as $$ select confluence_host_link.revoke_device(p_id) $$;
revoke all on function public.confluence_revoke_device(uuid) from public,anon,service_role;
grant execute on function public.confluence_revoke_device(uuid) to authenticated;
notify pgrst,'reload schema';