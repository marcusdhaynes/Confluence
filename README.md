# Confluence

Low-latency remote computing, gaming and collaboration.

## First milestone (experimental)
The browser client shares a screen or window using WebRTC with explicit consent. Manual offer/answer pairing needs a trusted out-of-band channel; no account or signaling server is needed. DTLS-SRTP encrypts media. No public STUN or TURN service is configured by default; Internet connections may fail behind NAT. Remote OS input is not implemented yet.

Run `python -m http.server 8000 --directory web` and open http://localhost:8000 on the two machines (each machine can serve its own local copy), or use an HTTPS static host. Capture requires a secure context and browser support. Host selects Start sharing, sends the offer to the viewer, viewer pastes it and creates an answer, host pastes answer. Verify peer identity through your trusted exchange channel. Stop ends capture. Never post pairing data publicly.

Run `cargo test` for the independent Rust adaptation controller and `node --test web/adaptive.test.mjs` for browser policy tests.

See ROADMAP.md for planned features and verification gates. No superiority over Parsec is claimed until comparative benchmarks pass. This is not yet a native remote-control app.


## Direct native viewing prototype
See `native/README.md` for the experimental encrypted QUIC host/view commands. This build does not yet include remote input, audio, relays, NAT traversal or production GPU encoding.


## Direct native viewing prototype
See `native/README.md` for the experimental encrypted QUIC host/view commands. This build does not yet include remote input, audio, relays, NAT traversal or production GPU encoding.


## Publish the browser preview
In repository Settings → Pages, set the build and deployment source to **GitHub Actions**. The workflow then deploys the `web/` directory to `https://marcusdhaynes.github.io/Confluence/`. The workflow cannot enable Pages automatically when the GitHub Actions token lacks repository Pages-administration permission.
