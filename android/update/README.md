# Android update distribution preflight

The existing phone/TV preview uses application ID `com.somniel.confluence`, fixed
versionCode 1 and a debug signature. [The existing Android workflow](../../.github/workflows/android.yml)
checks the app in phone and TV emulators, but its debug artifact is not a
distribution baseline. No install permission, update scheduling, APK publishing
or app behavior is changed by this preflight.

## Verify a real distribution candidate

Use the Android SDK build-tools containing `apksigner` and `aapt`. Pin the
**independently recorded** distribution certificate digest; never learn the pin
from the same file being verified. `--previous-version` is the actual installed
baseline's versionCode.

```sh
python3 android/update/verify_apk.py \
  --apk /path/to/Confluence.apk \
  --build-tools "$ANDROID_HOME/build-tools/35.0.0" \
  --certificate "$CONFLUENCE_ANDROID_CERT_SHA256" \
  --previous-version "$CONFLUENCE_ANDROID_BASELINE_VERSION"
```

The command emits a JSON attestation only after the v2/v3 signature, single
pinned signing certificate, exact package ID, newer version, target SDK 35+,
non-debuggable flag, both qualified ABIs, byte count and SHA-256 pass. Keep the
manifest and APK together under their immutable versioned release tag. It does
not upload anything or create or modify a signing identity.

## Gate a future rollout

1. Establish a persistent production signing identity using the owner's
   approved Android release process. Sign two progressively versioned builds
   with the exact same package and key. Do not turn the ephemeral preview key
   into a production key. Existing differently signed previews cannot be
   upgraded in place; preserve a separate recovery/export workflow for owner
   data before any migration.
2. Use the Android PackageInstaller self-updater with install-source permission,
   `UPDATE_PACKAGES_WITHOUT_USER_ACTION` and `USER_ACTION_NOT_REQUIRED` where the
   OS supports them. Verify manifest and bytes, candidate identity and signer,
   and monotonic version again on device; close/fsync staging before committing.
   Keep OS confirmer/Play Protect in control; never bypass a policy denial.
3. Schedule only while not sharing, viewing, recording or in a remote session.
   Test that an active or newly started session defers commit and that normal
   idle scheduling retries; use emulator phone and TV before physical testing.
4. Qualify an actual signed version increase from the first fixed release with
   granted install-source permission and an app-owned data marker. After source
   setup do not let ADB install the target, tap an installer UI, or force the
   scheduler. Verify version, marker, original install time, no visible
   confirmation, wrong-key/version/corrupt APK rejection and retry behavior.

Local policy tests: `python3 -m unittest discover -s android/update -v`.
