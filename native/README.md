# Native transport checkpoint
Run `cargo run --manifest-path native/Cargo.toml` to execute a real encrypted QUIC loopback diagnostic with certificate validation, reliable bidirectional control, datagram exchange, and single-erasure recovery. The executable is intentionally loopback-only and does not implement remote control or video. CI builds it on three desktop operating systems.

The engine packet format uses a fixed 19-byte header, a maximum 1,000-byte payload, a bounded 256,000-byte frame, one optional XOR parity shard, frame sequence IDs, stale-frame rejection and deadline eviction. A single XOR shard can recover only one missing data shard per frame; multi-loss recovery, larger frames, adaptive FEC and inter-frame decoder resynchronization remain pending. This is not a GPU or end-to-end latency benchmark.

Next: native capture/encode adapters, authenticated device identities, input permissions, network path MTU negotiation, pacing, adaptive congestion feedback, and a real host/client session.
