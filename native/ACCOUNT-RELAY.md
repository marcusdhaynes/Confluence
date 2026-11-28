# Account-based relay preview
Operator starts relay_service.py with --accounts, valid TLS, and existing
admin secret. The operator must be trusted: the desktop sends its short-lived
Supabase access token to that server, which verifies it against the fixed
Confluence Auth project and reads owner-scoped registered certificates. No
service-role key, database migration, or password is needed. Account endpoint
disabled by default. Host and viewer must be distinct devices in the same
permanent account. Select local identity and independently pinned peer cert in
Cloud Devices; Routing: trusted HTTPS origin, Allocate for approved viewer or
Claim approved relay invitation. Each device signs a fresh 30-second challenge
using its existing P-256 private key locally. Server checks exact registered
certificate and verifies signature with OpenSSL. Only matching viewer proof
can retrieve its one-use ticket; ticket is loaded into the existing launch
path, not displayed or written to disk. Discovery expires after 60 seconds,
allocation after 15 minutes; one active allocation per account. Pairing token
and mutual TLS are still required, and relay sessions remain view-only.
No live deployed server, no live-user end-to-end test, no cross-account
invitations, no mobile account relay client, no immediate account revocation of
already claimed UDP keys, and no public deployment. The service retains
ephemeral offers in memory. Lost HTTP responses require a fresh allocation
after expiry or operator revocation. Requires server OpenSSL and system CA.

Desktop account-granted tickets are bound to the approved HTTPS origin and both certificate fingerprints, checked again at connection consent, and cleared after 45 seconds or logout. Dedicated CI also exercises actual native P-256 signing and account ticket allocation/claim over TLS using a mocked registry; no real account credentials in CI.
