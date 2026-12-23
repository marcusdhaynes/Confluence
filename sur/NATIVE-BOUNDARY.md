# Confluence: native-preserving SUR boundary (design/qualification only)

## Decision
Confluence Android is not a web shell. The production APK has in-process Java/Rust QUIC/TLS, native AVC/MJPEG and audio decoding, pairing, input handling and Android MediaProjection. Replacing the Activity with WebView would remove capabilities and break or weaken consent. There is no honest full-app web SUR conversion. Keep the official signed APK and native release channel as the fallback. Only independent informational text (e.g. release notes or troubleshooting documentation) can be considered for a content-only update. This branch does not replace, promote, or activate the native app, its data, or any updater.

## Baseline (exact official artifact)
- Package com.somniel.confluence; release v0.1.233, ARM64 production, SDK 35 target, min 26.
- https://github.com/marcusdhaynes/Confluence/releases/download/v0.1.233/Confluence-Android.apk
- SHA-256 54f2feb2f2ca07db17ba0516a145bc5924a8619cfc5d34e58a8235d26580f868.
- CI job 152162027409 run 49432820310 verified APK schemes v2/v3 and signer SHA-256 e79ae77b77896f13a0edfcf129fd5992ff03bc738aeeddac9fec87bff63f6423.
- Physical production upgrade was not tested. Existing x86 emulator instrumentation uses dev/test builds, not this ARM64 production binary.

## Immutable policy boundary
Native code owns authentication, approved certificate fingerprint, pairing grant, explicit local arming, session state, user-visible stop/revocation and the Android system MediaProjection permission. Do not move these surfaces or labels into an independently updated content bundle. No downloadable JS, HTML, native libraries, scripts, remote profile, routes, session config, permission declarations, capability flags or credentials. No web bridge or network service changes. No stored tokens and no new auto-reconnect logic. Existing stops on focus loss/reconnect/leave remain. Screen capture still requires foreground OS consent and persistent notification with Stop, revocation callback, and task-removal handling. Android host remains view-only, rejecting remote input.

## Optional future content-only envelope
If explicitly requested, a separate native-owned, read-only help view could fetch a small plain-text release note, and never change executable behavior. Production would require separately reviewed pinned ECDSA P-256 public key and HTTPS first-party endpoint; no bundled secret. Use exact signed bytes (manifest payload + detached signature), strict closed schema, monotonic revision, app ID, locale and native compatibility range; reject unknown fields, all control data, links and markup. Size limit 8 KiB. Validate fully before writing atomically, retain previous verified content, never block app open. Fetch only when the app is opened and idle, not during capture or remote use; no closed background polling. The test fixture only proves parsing/signature policy for synthetic text; it is not a deployed or integrated updater.

## Release qualification before any native binary promotion
1. Verify same certificate + package and increasing version against exact production APK. Fresh and in-place install/restore on ARM64 emulator/device with synthetic data; no personal accounts.
2. Existing native CI tests on disposable identities: wrong token, wrong pin, host-denied input, local input arming; real synthetic audio/video receipt; Android host refuses input. Do not use these tests to establish physical screen-capture approval.
3. Exercise OS consent declined, approved, notification Stop, OS revocation, and task-removal on test device; ensure session closes and no further frames/controls are emitted.
4. Test focus loss and release; no seamless session carry-over across update. Native code updates remain OS/publisher-signed APKs; installation may prompt. There is no claim of silent native replacement.
5. Content-only changes cannot be called a complete SUR app update; do not relabel or remove the installed official native APK.
