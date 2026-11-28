# Confluence backend routing

- Shared project: Somniel Holdings LLC, project ref `tbrqqjrzknhdnwcpkqro`.
- Schema: `app_confluence`.
- Isolated no-login role: `app_confluence_executor`.
- Directory entry: `Confluence` in `app_directory.app_routes`.
- Repository: `marcusdhaynes/Confluence`.

Provisioned using the existing app-directory convention, with RLS on all seven tables. No anonymous or authenticated table grants; executor metadata read only. Device registry and release catalog are private scaffolding, not live APIs. Do not put service-role keys or database credentials in the client. No Supabase dependency in direct LAN transport. Future authenticated signaling, device registration, and signed update distribution require narrowly scoped authorization and integration tests.

## Account and registered-device API
Three public-schema, SECURITY INVOKER RPCs expose only Confluence owner-scoped device rows: `confluence_list_devices`, `confluence_register_device`, `confluence_revoke_device`. The private app schema is not added to exposed API schemas. RLS and column privileges prevent cross-owner access, owner changes, deletion and revocation reversal. Anonymous identities cannot register or list. The browser uses the project publishable key and memory-only user tokens; existing shared-project Auth settings remain unchanged. Existing accounts may sign in; signup uses existing email confirmation settings. Registration is an unverified certificate fingerprint, not proof of private-key ownership. Do not use registry data as a connection grant until proof-of-possession and authorization checks are implemented. Live SQL regression tested two temporary accounts in a rolled-back transaction. HTTP/user confirmation still requires a real browser smoke test.
