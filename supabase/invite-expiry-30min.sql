-- Friend and self screen-share invitations lived only 5 minutes, which
-- silently killed sessions still being coordinated between people.
-- Extended to 30 minutes. Applied live to project tbrqqjrzknhdnwcpkqro
-- on 2026-11-29. Rollback: set the defaults back to interval '5 minutes'.
begin;
alter table app_confluence.friend_invites alter column expires_at set default (now()+interval '30 minutes');
alter table app_confluence.invitations alter column expires_at set default (now()+interval '30 minutes');
commit;
