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

## H.264 and touch preview
Independent Annex-B AUD/SPS/PPS/IDR frames are now converted to bounded AVCC CMSampleBuffers and submitted to AVSampleBufferDisplayLayer, allowing Apple's system video decoder/display path without application RGB copies. Hardware acceleration is device-dependent, not verified or forced. The layer drops new samples when not ready and flushes on failure or reconnect. Optional CFI1 absolute touch input requires Windows host authorization and explicit local arming; latest displayed-media freshness, normalized letterbox mapping, bounded ordered transitions, reconnect/focus/layout release and host lease protections apply. No keyboard/controller/audio yet. SwiftUI property wrapper declarations corrected after first build failed. New tests cover actual H.264 sample construction and local touch states, not physical decoding latency or Windows input. Simulator/device builds pending.

## Audio and physical input preview
Optional CFA1 stereo Opus audio is decoded with AVAudioConverter and played through AVAudioEngine/AVAudioPlayerNode; the sequence mailbox trims backlog and limits scheduled audio to three buffers, and stalls/reconnects reset audio. System decoder availability and device latency remain to be verified. GameController physical keyboards and standard extended-profile controllers are sampled only during the active foreground session. Keyboard HID codes map to allowed Windows keys; CFI3 is requested for controller mode and needs a compatible authorized host driver. Controller changes release input, neutral state is required after arming, and bounded transition/heartbeat snapshots use existing host leases. Controller support is sampled at 60 Hz, with device-specific mappings and rapid between-sample transitions not guaranteed. Tests cover native validation, local state snapshots, audio queue and real libopus-encoded silence decoding. No on-screen keyboard or exact A/V timestamps. Actual simulator and physical tests pending.

## Account discovery and relay routes
The Apple viewer uses the existing owner-scoped native certificate/invitation RPCs and memory-only password sign-in/refresh. Register the public certificate after local private key validation, have the host approve it, choose a targeted invitation, independently verify the host fingerprint, and redeem once. Certificate digest is checked before redemption; the claim must match the host and private IPv4 endpoint. Loaded invites expire locally after 20 seconds or on leaving the foreground. HTTPS uses an ephemeral session with redirects blocked and bounded response size. Direct/Auto/Relay only routes reuse Android's CFR2 HMAC/replay adapter and pinned mutual TLS, with route rotation on reconnect; relay requires a manually configured operator endpoint and fresh viewer key and is view-only. No database changes or managed relay deployment. Native relay protocol tests and Swift validation tests added; live account and actual iOS relay interoperability remain unverified. Prior 7b92337 device/simulator workflow passed and uploaded unsigned previews.

## ReplayKit in-app hosting preview
Host Confluence screen uses RPScreenRecorder.startCapture after explicit viewer certificate confirmation and OS consent. It captures only the Confluence app; it cannot share other apps or the home screen. It stops on backgrounding or dismissal and exposes an active-sharing indicator and Stop button. Video-only capture uses a 960-pixel long edge, ~15 FPS ceiling, one pending JPEG, no recording to disk. Pairing details are hidden before the capture gate opens. Native host listens on explicit private IPv4, authenticates exactly one approved mutual-TLS viewer and fresh random token, denies remote input, permits a bounded 30-second reconnect and two-hour session ceiling. Desktop viewer uses MJPEG, recovery, mutual identity, no audio or remote input. Native unit test exercises a real QUIC host/peer with synthetic fragments, wrong token rejection and input denial. Swift simulator tests exercise synthetic pixel-buffer encoding and gating; actual ReplayKit consent/capture on signed physical hardware remains pending. Whole-device ReplayKit broadcast upload extension, app-group/signing configuration, hardware encoding, host audio and relay hosting are not yet implemented.

Lifecycle hardening: pending ReplayKit consent retains the host model until completion; cancellation closes the capture gate immediately and stops any subsequently granted capture. Done is disabled during an active/pending session. The Rust capture buffer is allocated once and reused. Stop errors remain visible rather than silently reporting success.

## Whole-device ReplayKit extension preview
The new embedded ConfluenceBroadcast upload extension uses the system RPSystemBroadcastPickerView and RPBroadcastSampleHandler. Prepare an explicitly approved viewer certificate, fresh temporary host identity and random token, export the public cert and convey connection details to that viewer, then arm and start in the Apple system picker. The app-group file uses complete file protection and a 90-second one-time atomic claim; the extension deletes the claimed file and validates the private endpoint, certificates, identity/key match and token. Media capture opens only after pinned mutual TLS and token authorization, pauses clear queued media, and the system stop control shuts down the native host. Video-only, 960-pixel long edge/15 FPS target; no microphone or system audio is forwarded, no remote input, no recording to disk. A signed app and signed embedded extension with the shared App Group group.com.somniel.confluence are required; configure Apple Developer identifiers, App Group capability, profiles and signing for both targets. The unsigned CI build checks embedded extension executable and plist, synthetic configuration and host protocol tests; actual whole-device broadcast, App Group entitlement behavior, local-network prompt and extension memory budget require physical-device verification. Cancel unused preparation does not terminate an already running system broadcast. The 90-second config expiration is validated on consumption; if an app is suspended before cleanup, protected stale files may remain until another preparation or cancellation. No signing secrets committed.
