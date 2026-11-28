# Product contract and acceptance gates

| Area | Initial state | Release gate |
|---|---|---|
| Browser screen viewing | WebRTC screen viewing with configurable STUN/TURN and selected-route diagnostics; physical device testing pending | two separate devices, consent, media/audio where supported |
| Adaptation | browser policy + independent Rust controller | loss, jitter, bandwidth and recovery simulation; real packet impairment |
| Windows native host | explicit FFmpeg screen capture adapter added; real screen and native integration verification pending | DXGI/WGC capture, NVENC/AMF/QSV, native input with permission |
| Native transport | QUIC loopback and separate-process direct session tests passed; bounded packetization, interleaved multi-shard XOR recovery and frame-wide queue deadlines and sender-side adaptive frame pacing and opt-in H.264 quality ladder and best-effort receiver frame-gap feedback and experimental bounded automatic recovery and opt-in Windows control recovery; latest CI pending | encrypted QUIC datagrams, control streams, FEC, migration, pacing, bounded queues |
| Native audio | experimental opt-in 48 kHz stereo Opus, bounded datagram audio and PLC, explicit loopback source, recoverable view-only playback; real-device latency and A/V clock synchronization pending | low-latency synchronized audio, adaptive jitter and audio/control integration |
| Accounts and devices | Supabase account client and owner-scoped device fingerprint registration/list/revocation, live SQL isolation verified; private-key proof and browser end-to-end testing pending | verified device keys, MFA, per-session grants, revocation enforcement in signaling |
| Native clients | planned | Windows, macOS, Linux, Android, iOS/iPadOS, Steam Deck, TV, Raspberry Pi where supported |
| Codec pipeline | experimental independent-frame H.264 capture/transport with hardware probe and software fallback; experimental view-only mpv GPU presentation and hardware decoder selection with CPU/ffplay fallback; physical GPU verification and integrated zero-copy/control renderer pending | AV1/HEVC/H264 negotiation, Opus, GPU zero-copy, D3D/Vulkan/Metal |
| Connectivity | direct QUIC host/viewer with pinned certificate + one-time token; browser STUN/TURN configurable and same-account cloud invitation discovery/automatic offer-answer exchange with five-minute expiry; experimental self-hosted single-pair authenticated UDP relay with end-to-end QUIC; automatic native NAT traversal and managed relay allocation pending | authenticated signaling, Supabase accounts, trusted devices, encrypted relay, self-hosting, NAT traversal |
| Desktop | direct screen viewing; experimental opt-in Windows keyboard/mouse and integrated experimental Tk video/control viewer; experimental negotiated relative mouse and wheel input and optional single XInput controller forwarding with a legacy virtual-pad adapter; physical testing, modern controller backends, multi-monitor, clipboard/files and unattended access pending | unattended access with consent, wake, multi/virtual monitors, files, clipboard, print, USB, mic/camera, privacy, app sharing, reboot |
| Gaming | planned | guests, controller remap/haptics, wheels/HOTAS, touch/gyro, HDR/VRR, upscaling, rooms, game library, chat, spectators |
| Creative | planned | 4:4:4, 10-bit/HDR, tablet pressure/tilt, crisp text, recording, annotations, collaboration |
| Distribution | planned | Tauri/Svelte native shell, portable signed releases, GitHub Actions, rollback, no mandatory subscription for core features |

Targets, not achieved metrics: 3–7 ms added LAN latency on compatible hardware, up to 8K/240 FPS separately where supported, idle native client under 100 MB excluding GPU, basic desktop usability at 0.5 Mbps, recovery under 1 second after network returns where feasible.

Benchmark identical hardware, resolution, fidelity, codecs where possible, and network conditions against Parsec, Moonlight/Sunshine and RustDesk. Record p50/p95/p99 glass-to-glass and input-to-display latency, frame pacing, freezes, recovery, bitrate, RAM, CPU/GPU, power and quality. Test 0/1/3/5/10/20% loss, burst loss, jitter, bandwidth changes, path migration and relay. Never label a feature verified until its acceptance test passes.

Security: device keys, MFA, revocable grants, visible access indicator, default-deny remote input/file/clipboard permissions, signed updates, threat model, no public exposure of unprotected host services. Relay must not decrypt media. Browser pairing is not a substitute for authenticated device identities.

Free core: personal access, gaming, LAN/P2P, monitors, virtual displays, file transfers, self-hosted relays, customization; optional paid managed infrastructure/enterprise.
