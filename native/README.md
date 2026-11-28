# Confluence native transport and direct viewing

## Implemented prototype
- Encrypted QUIC host and viewer processes.
- Pinned host certificate and a random 256-bit one-session pairing token.
- Direct one-viewer screen streaming over UDP QUIC datagrams.
- Bounded frame packetization (up to 2,048,000 bytes), sequence IDs, expiry and single-shard XOR recovery.
- FFmpeg capture adapters for Windows desktop capture, macOS AVFoundation screen devices and Linux X11.
- FFplay viewer.
- Automated integration tests transfer frames between separate host and viewer processes and deliberately erase one shard.

This is an experimental one-way remote-view path, not yet a Parsec replacement. It has no audio, remote keyboard/mouse/controller input, native NAT traversal, signaling service, relay, multi-viewer support, production hardware encoding, adaptive native congestion control, virtual displays, file/clipboard transfer or unattended-access controls.

## Build and identity
Install Rust, Python 3 and FFmpeg:
```sh
cargo build --release --manifest-path native/Cargo.toml
```
Create a host identity. Certificate and private key are DER files; never share the private key:
```sh
cargo run --manifest-path native/Cargo.toml -- --generate-identity --cert host-cert.der --key host-key.der
```
The private key is created with owner-only permissions on Unix. On Windows, keep it in a user-only directory. The command prints the certificate SHA-256 fingerprint.

## Host
Use loopback for local tests. For another device on the same LAN, bind to the host's LAN address or 0.0.0.0 and allow the selected UDP port through the host firewall:
```sh
python native/media.py --serve --native native/target/release/confluence-native-probe --cert host-cert.der --key host-key.der --bind 0.0.0.0:45455 --source screen --allow-screen-capture
```
The host prints a one-time pairing token. Transfer the public certificate and token to the viewer using a trusted private channel.

## Viewer
```sh
python native/media.py --view --native native/target/release/confluence-native-probe --address HOST_IP:45455 --trust-cert host-cert.der --token YOUR_PRIVATE_TOKEN
```
The viewer renders through FFplay. On Windows, use the .exe binary path. macOS requires screen-recording permission and an AVFoundation screen-device index via `--device`; Linux currently requires X11. Wayland portal capture is not implemented.

## Network and security limits
The native prototype uses direct QUIC only. Internet connections may require UDP port forwarding; there is no native STUN/TURN, NAT hole punching, rendezvous service or relay. It accepts one viewer per host process. Use a VPN or trusted LAN until rate limits, denial-of-service protections and the public-network threat model are complete. Never publish the private key or pairing token.

The browser WebRTC client has configurable STUN/TURN settings. TURN relay credentials must be supplied by the operator; no shared relay service or credentials are bundled.

## Diagnostics
```sh
cargo test --all-targets
cargo test --manifest-path native/Cargo.toml
python native/media.py --probe
python -m unittest discover -s native -p test_media.py -v
```

## Live H.264 codec path
The host defaults to `--encoder auto`: it tests NVENC, AMF, Quick Sync and VideoToolbox, then libx264, and finally MJPEG. A candidate must emit three independent IDR access units with SPS/PPS and pass a decode smoke test. Specify `--encoder libx264` or `--encoder mjpeg` to force a path, and `--bitrate 3000` to set the H.264 target. The viewer detects H.264 or MJPEG from the first received frame; changing codec requires a new session. All-intra H.264 intentionally sacrifices compression efficiency to avoid reference-frame corruption after datagram loss. GPU zero-copy, hardware decoding and inter-frame GOP recovery are not implemented. Hardware support is conditional on the local FFmpeg/driver and smoke-test success. Keep the prototype on a trusted LAN/VPN. Omit `--token` to prompt privately instead of passing a secret on the command line.

## Experimental Windows remote input
Host: add `--allow-input` to the existing `--serve --source screen --allow-screen-capture` command. Only Windows hosts support injection. This explicitly grants the one paired viewer keyboard/mouse control; stop the host to revoke. Viewer: add `--control` to the existing `--view` command and install Python Tk. In control mode, a single Tk viewer displays decoded video and maps clicks within the displayed image to the virtual desktop. Focus loss releases keys and buttons; heartbeat expiry or closing the input stream releases held input on the host. No global input hooks, elevation, background input, gamepad, wheel or relative mouse support. This is an experimental integrated desktop viewer, not yet a production gaming renderer. Windows input injection is subject to OS integrity and desktop restrictions. Physical device tests are required; never expose this prototype directly to the public Internet.

Input transitions are ordered in a bounded client queue; if a critical transition cannot be queued, the client disconnects instead of silently dropping it. The 1.2-second host lease is a fallback for network loss; forced host-process termination or OS injection failure can still prevent cleanup. The input panel now displays video, and absolute coordinates map to the Windows virtual desktop.

The integrated `--control` viewer decodes H.264 or MJPEG through FFmpeg into bounded RGB images (up to 960×540) and displays the newest frame at roughly 30 UI updates per second. It is CPU-based and intentionally a prototype, not the planned zero-copy GPU renderer. Pointer mapping excludes letterbox margins. Physical Windows injection, multi-display alignment and GUI latency need device testing. The plain view-only mode still uses FFplay.

## Interleaved packet-loss recovery
Live native hosts now retain the legacy whole-frame XOR shard and add one parity shard for each interleaved group of up to eight data shards on frames larger than eight shards. For a 32,000-byte frame there are 32 data packets and five parity packets (15.625% extra packet count). Four consecutive missing data shards can be repaired if the corresponding group parity arrives. Two missing shards in the same group are not guaranteed recoverable. Incomplete or expired frames are discarded; this is not Reed-Solomon FEC or a measured real-world loss tolerance. Update both endpoints for full recovery; older viewers ignore the additional parity. CI deliberately drops four data shards in a direct session, and tests every four-shard burst position across a synthetic 32-shard frame.

## Congestion queue admission
The live QUIC host uses a bounded 128 KiB send buffer, waits for capacity instead of silently evicting older queued datagrams, and abandons the rest of a frame when its queue-admission deadline expires (default 100 ms, configurable with `--frame-budget-ms 10–250`). Previously queued datagrams may still arrive later; this is not an end-to-end latency guarantee. Diagnostics report cumulative fully queued and abandoned frames, RTT and free send-buffer bytes. These are local sender counters, not receiver frame delivery rates. This does not yet change encoder bitrate or resolution dynamically.

## Adaptive native frame pacing
The Python host now consumes local QUIC queue diagnostics and reduces the sending frame-rate target by 25% if at least 10% of the latest attempted frames were abandoned or the reported free datagram queue is below 16 KiB. After three non-idle reports with no abandonment and at least 64 KiB free, the target recovers gradually to the requested FPS. The floor is 5 FPS or the requested FPS if lower. The capture and encoder continue running, but independent frames are skipped before writing to the native host; no extra playback buffer or encoder restart is introduced. Use `--fixed-rate` to opt out. The controller reacts to local reports roughly every two seconds; it does not estimate receiver delivery, change bitrate/resolution, reduce encoder workload, or guarantee latency under packet loss. Full network impairment and hardware validation are pending.

## Experimental adaptive quality ladder
Opt in on an H.264 host with `--adaptive-quality` (incompatible with `--fixed-rate` or MJPEG). Two consecutive congested reports step down one of four bounded width/bitrate/capture-FPS profiles; five clean active reports step up one rung. The original limits are never exceeded. The capture/encoder subprocess restarts when the profile changes, dropping its old queue, but the authenticated QUIC session and its input stream stay open. Independent SPS/PPS/IDR frames permit resolution changes without negotiating a different codec. Restarting may briefly interrupt video and hardware encoder behavior varies. This is not seamless GPU rate reconfiguration, receiver feedback or a guarantee of recovery; the option remains experimental until impairment and device testing pass. Encoder startup failure ends the host rather than silently changing the negotiated codec.

## Receiver feedback
Updated viewers send a 20-byte authenticated QUIC datagram at most once every two seconds while completed frames are forwarded. The host validates monotonic cumulative sequence and completion counts against the attempted frame ID, rate-limits accepted reports, and uses the interval's missing completed-frame percentage for up to five seconds. Both pacing and opt-in quality adaptation react to a gap of at least 10%; a nonzero reported gap inhibits recovery. The gap includes sender-abandoned, lost or superseded frames, not raw packet loss or presentation FPS. Missing feedback falls back to sender-only adaptation; a completely stalled viewer is not yet detected by these reports. Old viewers remain compatible. No extra reliable stream or retransmission is needed.

## Experimental automatic recovery (view-only)
Add `--recover` to both the existing host and viewer commands. The host keeps capture running and retains only the newest encoded frame while disconnected. A viewer that has not forwarded a complete frame for four seconds closes the stalled connection and retries with bounded exponential backoff (250 ms to 2 s) for up to 30 seconds; the host waits 30 seconds after detecting disconnection, with a five-second QUIC idle timeout and one-second keepalive. Each new connection is certificate-pinned and authenticated using the same private pairing token; only one connection is served at a time. The token is therefore reusable for this explicitly opted-in host lifetime, not single-use. Stop the host to revoke it. A normal host shutdown ends the viewer. Remote control recovery is separately opt-in; see below. No NAT traversal, public-network exposure, or subsecond recovery guarantee. The UDP blackout test interrupts both directions for seven seconds and checks that the same host and viewer processes resume fresh frames. Real hardware and wide-area network tests remain required.

## Experimental recoverable Windows remote control
Use `--recover --allow-input` on an explicitly consented Windows screen host, and `--recover --control` on the Python viewer. This authorizes the paired token holder for the host lifetime, including reconnects. Each transport session requests a new input grant. The host aborts and joins the previous input task before accepting a replacement, releasing its held inputs. The Python viewer creates a fresh native process, decoder, queue and window per attempt. No old input is replayed; click the video to arm control after each connection. The first click only arms locally. Manual window close or queue saturation stops the supervisor. The retry budget is 30 seconds between attempts; an in-progress handshake may extend it. Windows input cleanup still depends on OS acceptance. Host shutdown revokes the pairing token. Physical Windows and network-impairment validation are outstanding.

## Extended mouse input (experimental)
Use `--control --extended-input` on an updated viewer with an updated Windows host that explicitly grants input. The CFI2 handshake adds bounded signed relative-motion and vertical/horizontal wheel impulses to the existing 40-byte snapshots; legacy CFI1 viewers continue to work. The Tk panel offers a local Relative Mouse button and Escape/focus-loss release. Movement is accumulated at approximately 60 UI ticks per second; wheel events are ordered, and critical queue saturation disconnects rather than dropping transitions. The viewer uses Tk cursor recentering, not raw HID capture; host SendInput is subject to Windows pointer acceleration and game restrictions. Shift+wheel sends horizontal scroll. A reconnect starts with relative capture disabled. Physical GUI, mouse fidelity, anti-cheat compatibility and high-polling-rate testing remain pending. Gamepad support is not included.

## Experimental controller forwarding (Windows to Windows)
The viewer uses Windows XInput, one selected slot (0–3), all standard Xbox buttons, analog triggers and signed stick axes. Start the consented Windows screen host with `--allow-input --gamepad-dll C:\\trusted\\ViGEmClient.dll`, and the Windows viewer with `--control --gamepad 0`. The DLL must be a trusted, existing local ViGEm-compatible client and the compatible virtual controller driver must already be installed. ViGEmBus is retired; this optional legacy adapter is not a production driver recommendation, and Confluence does not download or install it. Click Enable Controller and release all controls to arm (standard XInput center/trigger deadzones are used for the initial neutral check; subsequent samples preserve raw axes); focus loss, physical disconnect, reconnect, stale controller reports and host shutdown neutralize the state. CFI3 requires separate host authorization and fails closed if the backend is unavailable. The host owns one virtual device per authenticated input connection and removes it on teardown. The 500 ms controller lease also limits idle input-channel lifetime in CFI3. No vibration feedback, raw HID, multiple simultaneous controller slots, Linux/macOS controller capture or driver bundling. Real controller/driver and game testing remain outstanding.

## Experimental native audio
On both endpoints use `--recover --audio` (view-only). Host additionally requires `--allow-audio-capture`. Default audio source is a synthetic tone; use `--audio-source system --audio-device DEVICE` only for an explicitly selected monitor/loopback input (PulseAudio monitor on Linux, a configured DirectShow loopback device on Windows, AVFoundation audio input index on macOS). No automatic device selection, driver installation, or microphone permission escalation. Windows requires an absolute trusted `--opus-library` DLL path; Linux/macOS use local libopus or an explicit path. 48 kHz stereo Opus, 20 ms frames, 64 kbps default (24–128), independent QUIC datagrams with 10 ms admission deadline, one-packet host mailbox, bounded eight-packet receiver buffer, three-packet startup, short Opus PLC and silence during long interruptions. Audio sequence is maintained across recovery. Viewer `--audio-volume 0..100` configures independent playback volume. No sample-accurate A/V synchronization or adaptive jitter target yet; FFplay device latency and platform loopback capture require physical verification. Both audio and video use the authenticated QUIC connection, and legacy viewers ignore audio datagrams. Audio/control combination is not supported yet.

## Self-hosted encrypted UDP relay (experimental)
A single pair can connect through a reachable IPv4 UDP server without inbound port forwarding on either home network. Generate a new private config set with `python native/relay.py generate relay-keys`. Securely copy only `relay.json` to the server, `host.json` to the host, and `viewer.json` to the viewer. On the server run `python native/relay.py serve --bind 0.0.0.0:45456 --config relay.json`. On the host start native media with `--bind 127.0.0.1:45455` as usual, then `python native/relay.py adapter --bind 127.0.0.1:0 --relay SERVER_IP:45456 --target 127.0.0.1:45455 --config host.json`. On the viewer run `python native/relay.py adapter --bind 127.0.0.1:45455 --relay SERVER_IP:45456 --config viewer.json` and connect native media to `--address 127.0.0.1:45455` with the existing pinned certificate and separate pairing token. The relay only sees encrypted QUIC packets plus addresses/timing/size, never the pairing token or decoded media. It has independent 256-bit role keys, HMAC direction separation, sequence checks, authenticated address rebinding, bounded UDP datagrams, idle-peer expiration, per-direction bandwidth/packet budgets and a finite process lifetime. It does not accept caller-chosen forward targets. Start fresh server/adapters with new keys as a unit; process restarts reset sequence state, and a 128-packet replay window accepts bounded reordering once and discards duplicates and excessively stale packets; only a newer authenticated packet can update the current route. The relay is experimental, single-session, IPv4-only, UDP-only, with no hosted deployment, automatic route choice, multi-tenant allocation or TCP/TLS fallback. A public UDP port on the relay server is required. Outer framing adds 45 bytes and may reduce effective path MTU; real WAN loss/MTU and security tests remain necessary. Do not expose the host QUIC port publicly. Config files are secrets; protect them with OS permissions (Windows ACLs must be set by the operator).

## GPU-accelerated view-only renderer (experimental)
Install a compatible mpv build from https://mpv.io/installation/. `--renderer auto` prefers mpv GPU output when installed and otherwise retains ffplay. `--renderer gpu --hwdec auto-safe` requests a compatible hardware decoder with mpv's software-decoding fallback. Explicit decoder requests include D3D11VA, NVDEC, VA-API, VideoToolbox, DXVA2, Vulkan and QSV; actual support depends on the installed mpv/FFmpeg build, codec and driver. `--renderer software` uses mpv GPU presentation with CPU decoding; `--renderer legacy` uses ffplay. If mpv fails and ffplay is present, the renderer switches on a fresh independent encoded frame. `--fullscreen` starts the player fullscreen; set `--fps` to the host's nominal frame rate. The native receive loop feeds a single-frame latest-wins mailbox; a separate writer prevents a slow player pipe from blocking audio and network reads. A blocked writer is terminated on the next frame after two seconds of no progress. The path avoids the Tk PPM/RGB conversion in view-only mode. Hardware decode and zero-copy are not guaranteed; physical GPU presentation, measured latency, runtime recovery and native control overlay integration remain outstanding. Existing Tk control mode stays on its bounded software decoder. CI includes real mpv headless software decoding but does not establish GPU acceleration.
