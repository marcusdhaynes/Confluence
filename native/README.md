# Native transport checkpoint
Run `cargo run --manifest-path native/Cargo.toml` to execute a real encrypted QUIC loopback diagnostic with certificate validation, reliable bidirectional control, datagram exchange, and single-erasure recovery. The executable is intentionally loopback-only and does not implement remote control or video. CI builds it on three desktop operating systems.

The engine packet format uses a fixed 19-byte header, a maximum 1,000-byte payload, a bounded 2,048,000-byte frame, one optional XOR parity shard, frame sequence IDs, stale-frame rejection and deadline eviction. A single XOR shard can recover only one missing data shard per frame; multi-loss recovery, larger frames, adaptive FEC and inter-frame decoder resynchronization remain pending. This is not a GPU or end-to-end latency benchmark.

Next: native capture/encode adapters, authenticated device identities, input permissions, network path MTU negotiation, pacing, adaptive congestion feedback, and a real host/client session.

## Media adapter (experimental)
Python 3 and FFmpeg are required; build the Rust probe first:
```
cargo build --release --manifest-path native/Cargo.toml
python native/media.py --native native/target/release/confluence-native-probe --output recovered.mjpeg --count 30
ffplay -f mjpeg recovered.mjpeg
python native/media.py --probe
```
On Windows append .exe to the executable path. To capture your own screen, explicitly add --source screen --allow-screen-capture. On macOS add --device with the AVFoundation screen index and grant OS screen recording permission; Linux currently requires X11. Output is a new local file and may contain sensitive screen content; it is never uploaded by the adapter. CI uses synthetic images only.

The media adapter uses software MJPEG independent frames (not AV1/H.265/H.264 or a zero-copy GPU path) to exercise QUIC reconstruction and decoding without inter-frame dependencies. Each frame loses one shard deliberately. All exchanges are loopback-only, sequential and diagnostic. There is no interactive viewer, audio, remote access, or real-time performance guarantee. Hardware detection attempts a real one-frame encode for each listed GPU codec; a successful probe does not mean hardware is integrated into the media transport. Four Python tests passed locally on synthetic FFmpeg frames; native compilation and integrated loopback remain CI verification gates.

## Direct encrypted host/view prototype
Build the native binary and create a host identity once:
```sh
cargo build --release --manifest-path native/Cargo.toml
cargo run --manifest-path native/Cargo.toml -- --generate-identity --cert host-cert.der --key host-key.der
```
On the host, start an explicitly bound stream (use loopback for local tests; a LAN interface or 0.0.0.0 is needed for remote devices):
```sh
python native/media.py --serve --native native/target/release/confluence-native-probe --cert host-cert.der --key host-key.der --bind 0.0.0.0:45455 --source screen --allow-screen-capture
```
The host prints a one-time pairing token. Transfer the public certificate file and token to the viewer through a trusted private channel. Then run:
```sh
python native/media.py --view --native native/target/release/confluence-native-probe --address HOST_IP:45455 --trust-cert host-cert.der --token YOUR_PRIVATE_TOKEN
```
Allow UDP 45455 through the host firewall. Internet connections may require UDP port forwarding. This prototype has no NAT traversal, rendezvous service or relay. It accepts one viewer per host process. The viewer verifies the pinned certificate and the host verifies a random 256-bit one-session token. Never publish the private key or pairing token. Private key files are created with owner-only permissions on Unix; on Windows keep them in a user-only directory. Use a VPN or trusted LAN until public-network hardening, rate limits and denial-of-service protections are complete.

The viewer renders through FFplay. This is an experimental one-way screen-view path using independent software-MJPEG frames, single-shard XOR recovery, and direct QUIC. It has no audio, remote keyboard/mouse/controller input, hardware encoder integration, adaptive congestion controller, multi-viewer support or relay. It is not yet a complete remote desktop/gaming application.

## Direct encrypted host/view prototype
Build the native binary and create a host identity once:
```sh
cargo build --release --manifest-path native/Cargo.toml
cargo run --manifest-path native/Cargo.toml -- --generate-identity --cert host-cert.der --key host-key.der
```
On the host, start an explicitly bound stream (use loopback for local tests; a LAN interface or 0.0.0.0 is needed for remote devices):
```sh
python native/media.py --serve --native native/target/release/confluence-native-probe --cert host-cert.der --key host-key.der --bind 0.0.0.0:45455 --source screen --allow-screen-capture
```
The host prints a one-time pairing token. Transfer the public certificate file and token to the viewer through a trusted private channel. Then run:
```sh
python native/media.py --view --native native/target/release/confluence-native-probe --address HOST_IP:45455 --trust-cert host-cert.der --token YOUR_PRIVATE_TOKEN
```
Allow UDP 45455 through the host firewall. Internet connections may require UDP port forwarding. This prototype has no NAT traversal, rendezvous service or relay. It accepts one viewer per host process. The viewer verifies the pinned certificate and the host verifies a random 256-bit one-session token. Never publish the private key or pairing token. Private key files are created with owner-only permissions on Unix; on Windows keep them in a user-only directory. Use a VPN or trusted LAN until public-network hardening, rate limits and denial-of-service protections are complete.

The viewer renders through FFplay. This is an experimental one-way screen-view path using independent software-MJPEG frames, single-shard XOR recovery, and direct QUIC. It has no audio, remote keyboard/mouse/controller input, hardware encoder integration, adaptive congestion controller, multi-viewer support or relay. It is not yet a complete remote desktop/gaming application.
