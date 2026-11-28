# Measurement contract

Run `cargo build --release --manifest-path native/Cargo.toml`, then
`python native/benchmark.py --suite full --seconds 15 --output benchmark.json --gate`.
A quick suite runs clean, WAN, 5% packet loss, constrained bandwidth and a
seven-second blackout. Full runs 11 scenarios, including 0/1/3/5/10/20% loss,
burst drops and 0.5 Mbps. Each real native host/viewer process uses a fresh
pinned certificate and pairing token. A bounded user-space UDP proxy
applies independent directional serialization, delay, jitter and loss.
The report records the scenario, seed, executable SHA-256, environment,
frame delivery, transport p50/p95/p99/max, interarrival gaps, recovery
after network restoration, payload goodput, forwarded IP/UDP bytes and
sampled Linux CPU/RSS. Proxy counts include handshake and tail traffic;
RSS is a sampled peak, not a kernel high-water mark. Scheduling jitter,
loopback, Python pipes, synthetic independent payloads, CPU contention
and RNG order all limit repeatability. No physical GPU or display test.

## Regression gates vs product goals
CI clean path gate: at least 90% delivered, p95 transport <=250 ms.
Blackout gate: fresh submitted frame received within 12 s after restoration.
These deliberately loose sanity gates are not competitive latency goals.
Other scenarios report measured outcomes; improve before setting gates.
Never compare this transport measurement to a competitor's glass-to-glass number.

## Physical comparison protocol (not yet performed)
Use the same two machines and displays, 1080p60 SDR, fixed image quality,
codec/bitrate where supported, same wired LAN then shaped WAN, same game
and desktop workload. Record software version, OS, driver, encoder/decoder,
display refresh, power profile, topology, and direct/relay route. Run at
least 3 trials of 60 seconds per setting and keep all raw results.
Measure glass-to-glass with a high-speed camera or external photodiodes
and a timestamped changing source; measure input-to-display with an
external synchronized trigger. Record p50/p95/p99, FPS, frame time,
freeze duration, reconnect time, CPU/GPU/RAM/power and matched-quality
PSNR/SSIM or VMAF where capture permits. Repeat with Parsec,
Moonlight/Sunshine and RustDesk; do not fabricate unavailable metrics.
No competitor is ranked until matching real measurements are collected.
