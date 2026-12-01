alter table confluence_host_link.hosts add column if not exists paused boolean not null default true;
-- Native host RPC allowlist. A host-link proof never yields an account JWT or viewer access.
create or replace function confluence_host_link.host(p_secret text,p_action text,p_args jsonb)
returns jsonb language plpgsql security definer set search_path='' as $$
declare u uuid; h bytea; bound uuid; did uuid; rid uuid; op text; result jsonb; device_secret text; is_paused boolean; browser_id uuid;
begin
 if p_secret is null or p_secret !~ '^[a-f0-9]{64}$' then raise exception 'Host credential required' using errcode='42501';end if;
 h:=pg_catalog.sha256(pg_catalog.decode(p_secret,'hex'));
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(p_secret,0));
 select l.owner_uid,l.device_id,l.paused,l.browser_device_id into u,bound,is_paused,browser_id from confluence_host_link.hosts l join auth.sessions s on s.id=l.session_id and s.user_id=l.owner_uid where l.hash=h and (s.not_after is null or s.not_after>now());
 if u is null then if p_action='claim' then return 'null'::jsonb;end if;raise exception 'Host link expired or disconnected' using errcode='42501';end if;
 if p_action in('disconnect','pause') then
  if bound is not null then update confluence_internal.device_keys set online_until=null where device_id=bound;delete from confluence_internal.device_requests where host=bound and owner_uid=u;end if;
  if p_action='disconnect' then delete from confluence_host_link.hosts where hash=h;else update confluence_host_link.hosts set paused=true where hash=h;end if;
  return 'true'::jsonb;
 end if;
 if bound is not null and not exists(select 1 from app_confluence.devices where id=bound and owner_uid=u and revoked_at is null) then raise exception 'Host device revoked' using errcode='42501';end if;
 if browser_id is not null and not exists(select 1 from app_confluence.devices d where d.id=browser_id and d.owner_uid=u and d.revoked_at is null) then raise exception 'Browser device revoked' using errcode='42501';end if;
 if p_action='claim' then return jsonb_build_object('user',jsonb_build_object('id',u));end if;
 if p_action='resume' then update confluence_host_link.hosts set paused=false where hash=h;return 'true'::jsonb;end if;
 if is_paused then raise exception 'Host is paused' using errcode='42501';end if;
 if p_action='confluence_owned_device' then
  op:=p_args->>'p_action';did:=(p_args->>'p_device')::uuid;rid:=(p_args->>'p_request')::uuid;device_secret:=p_args->>'p_secret';
  if op is null or op not in('register','online','offline','pending','read','offer','renew') then raise exception 'Host operation denied' using errcode='42501';end if;
  select device_id into bound from confluence_host_link.hosts where hash=h;
  if not found then raise exception 'Host disconnected' using errcode='42501';end if;
  if op='register' then
   if bound is not null then raise exception 'Host already registered' using errcode='42501';end if;
   result:=confluence_internal.owned_device_for_owner(u,op,null,device_secret,null,null,null,p_args->>'p_name',p_args->>'p_fingerprint',0);
   update confluence_host_link.hosts set device_id=(result#>>'{}')::uuid where hash=h and device_id is null;
   perform confluence_host_link.bind_native_alias(h,(result#>>'{}')::uuid);
   return result;
  end if;
  if bound is not null and did is distinct from bound then raise exception 'Wrong host device' using errcode='42501';end if;
  if op in('read','offer','renew') and not exists(select 1 from confluence_internal.device_requests r where r.id=rid and r.host=did and r.owner_uid=u) then return case when op='read' then 'null'::jsonb else 'false'::jsonb end;end if;
  result:=confluence_internal.owned_device_for_owner(u,op,did,device_secret,null,rid,p_args->>'p_sdp',null,null,0);
  if op='online' and result='true'::jsonb then update confluence_host_link.hosts set device_id=did where hash=h and device_id is null;perform confluence_host_link.bind_native_alias(h,did);end if;
  return result;
 end if;
 if p_action='confluence_contacts_v3' then
  return coalesce((select jsonb_agg(jsonb_build_object('id',c.id,'state',c.state,'screen_access',true)) from app_confluence.contacts c join app_confluence.contact_permissions cp on cp.contact_id=c.id and cp.owner_id=u where c.state='accepted' and u in(c.sender,c.recipient) and cp.screen_access is true),'[]'::jsonb);
 end if;
 if p_action='confluence_browser_request_list' then
  return coalesce((select jsonb_agg(to_jsonb(x)) from (select r.id,r.contact_id,true as incoming,coalesce(p.display_name,'Approved friend') as requester_name,r.offer is not null as has_offer,r.expires_at from app_confluence.screen_requests r join app_confluence.contacts c on c.id=r.contact_id join app_confluence.contact_permissions cp on cp.contact_id=c.id and cp.owner_id=u left join app_confluence.profiles p on p.user_id=r.requester_id where r.host_id=u and r.transport='browser' and r.expires_at>now() and r.answer is null and c.state='accepted' and ((c.sender=u and c.recipient=r.requester_id) or (c.recipient=u and c.sender=r.requester_id)) and cp.screen_access is true order by r.created_at desc limit 20) x),'[]'::jsonb);
 end if;
 rid:=(p_args->>'p_id')::uuid;
 if p_action in('confluence_screen_request_read','confluence_browser_request_offer','confluence_browser_session_renew') then
  if not exists(select 1 from app_confluence.screen_requests r join app_confluence.contacts c on c.id=r.contact_id join app_confluence.contact_permissions cp on cp.contact_id=c.id and cp.owner_id=u where r.id=rid and r.host_id=u and r.transport='browser' and r.expires_at>now() and c.state='accepted' and ((c.sender=u and c.recipient=r.requester_id) or (c.recipient=u and c.sender=r.requester_id)) and cp.screen_access is true) then return case when p_action='confluence_screen_request_read' then '[]'::jsonb else 'false'::jsonb end;end if;
  if p_action='confluence_screen_request_read' then return coalesce((select jsonb_agg(jsonb_build_object('offer',r.offer,'answer',r.answer)) from app_confluence.screen_requests r where r.id=rid),'[]'::jsonb);end if;
  if p_action='confluence_browser_request_offer' then
   if p_args->>'p_offer' is null or length(p_args->>'p_offer')>200000 or p_args->>'p_offer' not like 'v=0%' then return 'false'::jsonb;end if;
   update app_confluence.screen_requests set offer=p_args->>'p_offer' where id=rid and host_id=u and offer is null and expires_at>now();
  else update app_confluence.screen_requests set expires_at=greatest(expires_at,now()+interval '30 minutes') where id=rid and host_id=u and offer is not null and answer is not null and expires_at>now();end if;
  return to_jsonb(found);
 end if;
 raise exception 'Host operation denied' using errcode='42501';
end $$;
revoke all on function confluence_host_link.host(text,text,jsonb) from public,service_role;
grant execute on function confluence_host_link.host(text,text,jsonb) to anon,authenticated;
create or replace function public.confluence_native_host(p_secret text,p_action text,p_args jsonb default '{}'::jsonb)
returns jsonb language sql security invoker set search_path='' as $$ select confluence_host_link.host(p_secret,p_action,p_args) $$;
revoke all on function public.confluence_native_host(text,text,jsonb) from public,service_role;
grant execute on function public.confluence_native_host(text,text,jsonb) to anon,authenticated;
notify pgrst,'reload schema';
