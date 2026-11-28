# Confluence Android native preview
The first Android application implements a native, view-only desktop stream over
the same QUIC/TLS and CF1 frame assembler as the desktop client. It uses pinned
DER host certificates and the existing pairing-token protocol; optional mutual
TLS uses a locally generated app-private identity (export only its public cert).
No account credentials or pairing token is stored persistently. Android backup
and screenshots are disabled; leaving the activity stops sharing on this device.
The frame receiver sends receiver feedback and attempts bounded reconnects; the
decoder and display each keep only the latest pending frame.

## Connect
1. On desktop use MJPEG, recovery enabled, timestamped A/V disabled, and a reachable
   IPv4 bind address. Enable screen sharing explicitly if desired. Use a LAN/VPN.
2. On Android import the host public DER certificate and independently verify its
   fingerprint. For mutual TLS, create/export the Android public certificate and
   approve it on the host before starting. Enable the identity checkbox.
3. Enter host IP:port and the pairing token, confirm the fingerprint, and connect.
4. Disconnect or leave the app to stop the session.

## Build and verify
Java 17, Gradle 8.9, Android SDK 35, NDK 27.2.12479018 and Rust cargo-ndk.
Build the Rust cdylib into android/app/src/main/jniLibs for arm64-v8a and x86_64,
then run gradle -p android assembleDebug assembleDebugAndroidTest. The Android
workflow installs both APKs in an API 35 x86_64 emulator and checks real native
mutual-TLS pairing, wrong-token rejection and decoded JPEG frames. Successful
workflow uploads a debug-signed APK artifact, not a production-signed release.

Current scope: MJPEG-only, view-only, no audio or timestamp mode, no touch
remote input, no account discovery, no mobile hosting, no H.264 hardware decode,
no relay integration or public NAT discovery. Physical phone verification pending.

## H.264 and touch preview
The native viewer now accepts independent Annex-B H.264 with AUD/SPS/PPS/IDR and MJPEG. Android MediaCodec prefers a compatible hardware decoder, falls back to software on configuration failure, and outputs to a TextureView surface. SPS/PPS changes reconfigure the decoder; dimensions are bounded. The first preview has no audio or timestamp envelopes. Touch control requests the existing CFI1 channel, requires explicit Windows host permission and local Arm touch, sends ordered 40-byte absolute left-button snapshots, and disarms on focus loss, stale video, reconnect or layout change. No keyboard, multitouch, relative pointer or gamepad yet. Fullscreen hides system bars with controls retained. Android SDK setup now uses the SDK action after the first runner lacked sdkmanager. Emulator tests cover MJPEG mutual TLS, wrong token, host-denied input and local touch state; physical H.264 decoder and Windows touch verification remain pending.

The emulator gate additionally feeds a real FFmpeg-produced independent AVC frame into MediaCodec and verifies the decoded dimensions, rendered output and receipt of an actual ImageReader surface image. This is a decoder integration test, not a physical GPU benchmark or end-to-end H.264 transport test.

## Mobile audio and physical input
Optional host audio uses CFA1 Opus datagrams and Android MediaCodec with a bounded sequence queue, AudioTrack streaming output and freshness gating. No microphone capture, timestamped lip-sync or measured physical audio latency. Physical keyboards send whitelisted Windows virtual-key snapshots after local arming; optional standard gamepad input uses CFI3 and requires a separately authorized host virtual gamepad backend. Controller denial denies the whole input request; retry without the controller option for touch/keyboard. Stick dead zones, neutral arming, release snapshots and the existing host leases apply. Emulator gate includes real Opus decoding and simultaneous encrypted audio/video receipt as well as keyboard/controller snapshot tests. Physical Windows input, device controller mappings and audio output remain unverified. SDK action now explicitly requests platform-tools, avoiding the removed legacy tools package.

## Account-based connection invitations
Android now uses the existing Confluence Supabase account and owner-scoped RPCs. Sign in, register the phone's public certificate (locally verify private-key match), approve the phone on the desktop, publish a targeted invitation, select it on Android, independently verify the host fingerprint, then claim and connect. The pin is parsed and digest-checked before one-time redemption; endpoints are restricted to LAN/private VPN IPv4. Credentials remain memory-only, HTTPS redirects disabled, response sizes bounded, and loaded invitations cleared after 20 seconds or leaving the activity. Same-account server-readable temporary tokens and native TLS proof limitations remain unchanged. No schema changes. Mocked HTTP instrumentation validates tampered-pin rejection before claim, target selection and endpoint restrictions; real account workflow pending. Cross-compilation now runs from the native crate directory to avoid cargo-ndk's duplicate manifest argument.

## Authorized relay routes
Direct, Auto and Relay only are available for mutually authenticated view-only native sessions. Enter the operator's numeric relay IPv4 endpoint and fresh viewer key from the generated viewer config; no cloud relay allocation. Auto attempts direct first and then the CFR2 relay, and rotates routes during bounded recovery. The adapter validates HMAC direction, role, packet size and replay window, uses a dedicated loopback peer and 1200-byte QUIC MTU, and shuts down with the session. Use the existing desktop relay-enabled host and approved viewer certificate. Experimental single-pair relay only; no public production deployment, NAT traversal or relay remote input. Existing emulator test additionally requires actual relay fallback video/audio reception; results pending. Java Opus buffers now use API-compatible separate flip statements. Cloud invitation confirmation now captures its deadline and pin so a stale dialog cannot use a cleared invite.

## Android screen hosting preview
Choose Host Android screen, enter a reachable private IPv4/UDP endpoint, export the phone's public cert, import and independently verify the approved viewer certificate, and explicitly grant Android screen-capture consent. The mediaProjection foreground service presents a persistent Stop notification; the system's revocation callback, task removal or Stop ends capture. Native host uses one approved mutual-TLS viewer plus a fresh random pairing token, bounded latest-only MJPEG, resilient frame fragmentation, 60-second initial pairing and 30-second reconnect windows, and maximum two-hour session duration. Desktop viewer uses the phone's certificate and its approved viewer key, recover mode, no audio/control/sync. The native host explicitly denies input. Screen capture is CPU JPEG at up to approximately 15 FPS and 960-pixel long edge; no audio capture, remote control, hardware encoder, orientation renegotiation, relay hosting or cloud host publishing. Secure content is not bypassed. Real MediaProjection consent/capture on a physical device is pending; emulator test exercises native host with synthetic JPEG, wrong-token rejection, mutual TLS and input denial, not OS capture consent. Android builds now use immutable SHA concurrency to avoid cancelling the prior candidate during verification.

## Timestamped A/V receiver preview
Enable Timestamped A/V and host audio on both desktop and Android. The shared Rust engine validates CFV2 video and CFA2 audio inside CFA1, estimates a shared arrival-relative monotonic clock with 60–160 ms adaptive delay, buffers up to 12 encoded samples per track (video also capped at 8 MiB), discards late and duplicate samples, delivers latest due video and oldest due audio, and resets queues per connection. Timestamped mode reduces the secondary Opus startup threshold to one packet. Legacy playback remains the default; mobile hosting remains untimestamped. This schedules encoded decoder delivery, not calibrated display/speaker presentation; actual device decoder/AudioTrack latency, precise lip-sync and adverse-network A/V tests remain pending. Emulator gate includes a real separate timestamped desktop QUIC stream.

## Android TV / Google TV preview
Same ARM64/x86-64 APK declares Leanback launcher, optional touchscreen and TV banner/icon. TV detection enables larger focus-styled controls, D-pad focus traversal, fullscreen playback with a remote-oriented toolbar, and Back/Escape reserved locally to release armed input or disconnect. D-pad center maps to Enter only when armed. Physical controller identity is restricted to one device per session and input is released on device removal/change. TV defaults to viewer-only setup (Android screen hosting remains available on phone/tablet). Use cloud invitations and explicitly approved identity; if no file picker is present, enter/paste host public DER hex with a compatible keyboard, or use cloud registration. Account/invitation results are discarded when the activity leaves foreground; tokens and loaded invitation fields are cleared, and confirmation keys are wiped on dismissal. TV emulator gate runs D-pad/launcher and neutral-reset tests plus the existing encrypted media and timed integration suite. Actual remote/TV hardware, Google TV launcher/Play Store certification, HDR/4K and non-Android smart TV platforms remain unverified. No actual Android TV hardware certification is claimed.

TV focus order is recalculated around disabled account/invitation and playback controls. Controller first selection does not disarm an already authorized session; a newly granted channel resets stale controller state and still requires neutral input before forwarding. CI pending.
