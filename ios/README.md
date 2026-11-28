# Confluence iOS / iPadOS native preview
SwiftUI viewer using a Rust static library with the existing CF1 resilient frame
assembler, QUIC/TLS, exact pinned host DER certificate and CONFLUENCE/1 pairing.
Optional mutual TLS uses an app-private device identity protected by iOS file
protection, excluded from backup; only the public certificate is exported.
The viewer retains at most one pending encoded frame and one pending decoded
image; ImageIO validates dimensions before decoding. Backgrounding stops the
session, the token stays in memory, and a stalled stream can reconnect for up to
30 seconds. The initial viewer supports independent MJPEG only, view-only, on
reachable IPv4 LAN/VPN. Use recovery-enabled host, MJPEG, no timestamped A/V.
Import the host public certificate, verify fingerprint independently, enter IP
and token, and if using mutual TLS approve the exported device cert on the host.

CI builds ARM64 iPhone/iPad and ARM64 simulator Rust libraries, uses XcodeGen to
generate the Xcode project, runs a native macOS mutual-TLS/token test and actual
simulator identity/JPEG/mailbox tests. The unsigned device app and simulator app
are uploaded only if these gates pass. No Apple Developer signing credentials
or provisioning profile are configured; device installation, TestFlight and
App Store publication require those. No live simulator-to-desktop stream test,
physical-device tests, audio, H.264 VideoToolbox, remote input, relay, cloud
discovery or ReplayKit hosting yet. iOS file protection is not Secure Enclave
key storage. The direct protocol implementation mirrors Android's existing
handshake and shares the Rust frame assembler, not the JNI UI.
