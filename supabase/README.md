# Confluence backend routing

- Shared project: Somniel Holdings LLC, project ref `tbrqqjrzknhdnwcpkqro`.
- Schema: `app_confluence`.
- Isolated no-login role: `app_confluence_executor`.
- Directory entry: `Confluence` in `app_directory.app_routes`.
- Repository: `marcusdhaynes/Confluence`.

Provisioned using the existing app-directory convention, with RLS on all seven tables. No anonymous or authenticated table grants; executor metadata read only. Device registry and release catalog are private scaffolding, not live APIs. Do not put service-role keys or database credentials in the client. No Supabase dependency in direct LAN transport. Future authenticated signaling, device registration, and signed update distribution require narrowly scoped authorization and integration tests.
