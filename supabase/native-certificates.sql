-- Reference for live migration confluence_native_public_certificate_registry.
alter table app_confluence.devices add column public_certificate bytea;
alter table app_confluence.devices add constraint confluence_certificate_digest_check check (
 public_certificate is null or (octet_length(public_certificate) between 1 and 65536 and substring(public_certificate from 1 for 1)=decode('30','hex') and public_key_fingerprint=encode(pg_catalog.sha256(public_certificate),'hex')));
grant insert(public_certificate) on app_confluence.devices to authenticated;
create function public.confluence_register_native_certificate(p_name text,p_certificate_hex text)
returns uuid language plpgsql security invoker set search_path='' as $$
declare cert bytea; result uuid;
begin
 if auth.uid() is null or coalesce(auth.jwt()->>'is_anonymous','false')<>'false' then raise exception 'Sign in required' using errcode='42501'; end if;
 if p_name is null or length(btrim(p_name)) not between 1 and 120 or p_certificate_hex is null or length(p_certificate_hex) not between 2 and 131072 or length(p_certificate_hex)%2<>0 or p_certificate_hex !~ '^30[0-9a-f]*$' then raise exception 'Invalid public certificate' using errcode='22023'; end if;
 cert:=decode(p_certificate_hex,'hex');
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(auth.uid()::text,712));
 if (select count(*) from app_confluence.devices where owner_uid=auth.uid() and revoked_at is null)>=100 then raise exception 'Active device limit reached' using errcode='22023'; end if;
 insert into app_confluence.devices(owner_uid,display_name,public_key_fingerprint,public_certificate)
 values(auth.uid(),btrim(p_name),encode(pg_catalog.sha256(cert),'hex'),cert) returning id into result;
 return result;
end $$;
create function public.confluence_list_native_certificates()
returns table(id uuid,display_name text,public_key_fingerprint text,created_at timestamptz)
language sql stable security invoker set search_path='' as $$
 select d.id,d.display_name,d.public_key_fingerprint,d.created_at from app_confluence.devices d where d.owner_uid=(select auth.uid()) and d.revoked_at is null and d.public_certificate is not null order by d.created_at desc,d.id limit 100
$$;
create function public.confluence_read_native_certificate(p_id uuid)
returns table(id uuid,display_name text,public_key_fingerprint text,certificate_hex text)
language sql stable security invoker set search_path='' as $$
 select d.id,d.display_name,d.public_key_fingerprint,encode(d.public_certificate,'hex') from app_confluence.devices d where d.id=p_id and d.owner_uid=(select auth.uid()) and d.revoked_at is null and d.public_certificate is not null
$$;
revoke all on function public.confluence_register_native_certificate(text,text),public.confluence_list_native_certificates(),public.confluence_read_native_certificate(uuid) from public,anon,service_role;
grant execute on function public.confluence_register_native_certificate(text,text),public.confluence_list_native_certificates(),public.confluence_read_native_certificate(uuid) to authenticated;
notify pgrst,'reload schema';
