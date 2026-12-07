# Confluence Android: safe install boundary

**Design only.** No updater is registered, no install-source permission is
declared, and no update or screen-share can start from this directory. The
first trusted source remains blocked on a persistent Confluence Android
distribution certificate and signed immutable release assets. Do not accept a
debug key, learn a pin from a release, or copy Iris's signing identity.

## What “idle” has to cover

- **Viewer:** A foreground check is not a session check. Reserve the viewer
  before MainActivity shows verified-peer approval (including a pending
  invitation claim), and hold it through `start`, native pairing/reconnect,
  decode, playback, input release/disarm and full teardown. MainActivity's
  `stop()` only asks threads to stop; its `onStop()` is not evidence that native
  networking and the decoder are gone. Clear the reservation only after
  deterministic teardown, even if an Activity is replaced.
- **Host:** Reserve before identity/peer approval, notification permission or
  MediaProjection consent. Transfer the reservation without a gap across
  HostActivity's `onActivityResult()` and `startForegroundService()` handoff
  into ScreenHostService. `ScreenHostService.running` becomes true inside
  `onStartCommand`, so checking that flag misses a pending handoff. Keep the
  reservation while the notification, projection, approved viewer listener,
  capture/network threads or teardown are active. `onDestroy()` currently
  requests capture-thread shutdown and clears `running`; it is not a tested
  join/idle acknowledgement for the network thread.
- **User interaction:** Defer while the user is in either activity, an
  account/identity/file-picker operation or a system consent flow. Do not
  request screen capture, start either activity or any streaming component,
  expose pairing data, or attempt to reconnect from the update job.

A lightweight process-wide coordinator would own UI/consent/viewer/host
leases and the install lease. Keep the components in one process unless the
coordinator becomes genuinely cross-process. Hold a lease on every
start/reconnect path, not just button handlers. Unknown ownership, exception,
stuck cleanup or a restart with an unresolved installer session is busy.
Do not change existing session or consent behavior to make a test pass.

## Race-safe transaction

1. Only Android API 31+ with prior install-source permission and a valid
   compiled-in Confluence certificate pin is eligible. Use a unique scheduled
   job constrained to network availability; no wake lock, foreground service,
   user notification or install permission prompt from the scheduler.
2. Fetch immutable release metadata and the APK into app-private storage.
   Require exact package ID, ABI compatibility, monotonic version, target SDK,
   length/hash and the pinned certificate on both installed and new packages.
   A download cannot turn a denied package into an approved package.
3. Create PackageInstaller session and write/fsync/close APK streams exactly
   once; failures before commit may abandon that session. Record session ID
   and version durably. Serialize the final idle check, install lease and
   submission against session starts. Once submitted, do not drop the install
   lease until Android reports terminal result or session absence is
   independently confirmed. New viewing/hosting requests in that narrow
   commit window must not start a native session: indicate a retry rather than
   auto-starting previously approved capture or queuing a secret/token.
4. On `STATUS_PENDING_USER_ACTION`, never launch confirmation in the background
   or treat it as success. Stop retries for that version until the normal,
   deliberate Android approval flow or a newer signed release. Policy denials
   are terminal for the same release; do not disable or bypass Android's
   verifier or protections. Log state and package version only.
5. If no app-code changes to the session boundaries are allowed, do not add a
   production scheduler yet. A read of `running` and `foreground` cannot close
   the check-then-commit race.

## Acceptance after signing is available

Use two signed production-candidate APKs, both phone and TV. Then verify:

- App in background/idle: naturally scheduled signed version increases,
  package install time and app-private fixture remain unchanged, no UI taps
  or prompts, no session/viewer/MediaProjection launch.
- App foreground, viewer approval/reconnect/armed input, host consent and
  handoff, running background MediaProjection, and delayed teardown: the same
  update does not submit. Normal teardown eventually returns to idle.
- Force a test-only race between idle check and each start path: whichever
  acquires its lease wins, and no new native activity begins after package
  commit. A stale session result cannot clear a newer reservation. Verify
  commit/background process death recovery separately.
- Wrong signer/package, stale version, corrupted bytes, denied install-source
  permission and Android-required confirmation all fail closed with the live
  session unaffected. Initial APK setup is the only allowed ADB install; do
  not use ADB for the new version or to approve Android's installer dialog.
