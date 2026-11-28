# Operator-managed relay allocation preview
Run on a trusted test server with a valid TLS certificate/key and fresh random
CONFLUENCE_RELAY_ADMIN (64 lowercase hex). Example:
  python native/relay_service.py --cert tls.pem --key tls-key.pem --advertise relay.example.net
Defaults listen only on loopback; explicitly configure HTTPS/UDP interfaces
and firewall for an authorized lab. Allocate from a trusted operator terminal:
  python native/relay_client.py --service https://relay.example.net:8443 allocate --ttl 900
Keep returned role tickets private; give one to each approved peer. Operator
output contains secrets. The GUI Routing tab uses the HTTPS origin and role
ticket instead of manual keys; host Enable relay, viewer Auto or Relay only.
Use independent pinned host/viewer identities and host pairing token as before.
Only view-only sessions; no managed account auth yet. Ticket redemption is
single-use even on lost response; allocate fresh credentials on failure.
The service allocates distinct UDP ports, role keys, bounded workers and
session lifetimes; admin revoke closes relay socket. Direct supplied host
routes are independent and cannot be revoked by this service. No P2P punching
inside allocated relay yet (existing manual rendezvous still available).
Default 8 simultaneous pairs, 10 Mbps per sending role, max 32 pairs and
30 Mbps per role; these are caps, not throughput or capacity benchmarks.
No persistent database, multi-region deployment, DDoS protection, mobile
allocation client, automatic Supabase authorization or production SLA.
TLS verification uses the system trust store; no redirects or proxy.
Use the --ca option for operator CLI lab CA, not untrusted public certificates.
Never expose the preview service to untrusted networks without security review.
