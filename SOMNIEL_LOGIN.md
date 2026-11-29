# Somniel Login
Canonical source: https://github.com/marcusdhaynes/Somniel/tree/main/public/somniel-login
Runtime: https://marcusdhaynes.github.io/Somniel/somniel-login/v1/panel.mjs
"Add Somniel Login" means use the shared runtime panel. Confluence loads it before binding its existing secure account adapter. The local snapshot is recovery only. OAuth providers remain disabled unless enabled in the backend. Existing authorization is unchanged.

## Universal accounts
Confluence uses the canonical Somniel Identity client (pinned source from Somniel/public/somniel-login/v1/identity.mjs) and the same Supabase Auth project. Existing Confluence session keys and user UUIDs are preserved. The app-specific RPC allowlist is separate. Cross-origin SSO is pending server configuration. See https://github.com/marcusdhaynes/Somniel/blob/main/SOMNIEL_IDENTITY.md.
