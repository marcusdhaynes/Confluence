# Authenticated native UDP rendezvous preview
Generate fresh keys on a trusted operator machine: python native/relay.py generate keys --punch.
Run the single-pair relay server on a mutually reachable UDP endpoint; transfer
host.json and viewer.json securely to their respective devices. The separate
peer_key is not included in relay.json. Use existing Routing settings, enable
host relay, select Auto on viewer and use pinned mutual TLS and fresh pairing
token. Auto first attempts supplied direct host address, then the adapter.
The adapter uses the same UDP socket for authenticated rendezvous, peer probes,
direct data and relay fallback. No router changes. Relay-only never advertises
viewer punching. Candidate lease 3 seconds; recent challenge acknowledgement
required for direct sends, otherwise relay fallback. Both peers must support
punching. Inner QUIC stays encrypted and authenticated end-to-end.
Single-pair self-hosted preview, not managed public service. Endpoint-dependent
NAT, CGNAT, UDP blocks and firewalls can prevent direct paths. Relay also needs
reachable UDP. No TCP fallback, mobile punching, ICE/STUN interoperability or
physical WAN test. Do not expose experimental relay publicly without review.
Fresh configs for each session; replay counters reset on adapter restart.
Legacy relay configs remain supported. Remote control not supported via adapter.
