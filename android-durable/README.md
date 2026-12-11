# Android durable candidate (draft only)

This branch does not publish releases or create any durable key. The normal
Android updater must be provided by an authorized external channel such as the
app store or managed Android installer. The disposable CI test uses explicit
ADB install over a same-key older build; this proves upgrade compatibility,
not unattended installer behavior.

The owner build mode requires a protected environment (suggested name:
`android-signing`) and an **existing** persistent keystore supplied out of band,
kept separate from GitHub preview/test artifacts. When an authorized release
operator sets up secured CI, provision `ANDROID_SIGNING_KEYSTORE_B64`
to a short-lived protected file provided as `DURABLE_OWNER_KEYSTORE`;
`ANDROID_SIGNING_STORE_PASSWORD`, `ANDROID_SIGNING_KEY_ALIAS`,
`ANDROID_SIGNING_KEY_PASSWORD`, and independently approved
`ANDROID_SIGNER_SHA256` must be available separately. No owner workflow runs
from untrusted branches or exists on this branch. Do not commit or upload keys.
To create a draft, use `bash android-durable/build.sh owner baseline VERSION ABSOLUTE_OUTPUT`.
For an update, use `DURABLE_BASELINE_APK=... bash android-durable/build.sh owner update VERSION ABSOLUTE_OUTPUT`;
the prior package, signer and lower versionCode are required. Both modes only
produce local APK and provenance files. Real app/vendor data is not migrated.
The legacy .preview and new .durable packages remain distinct. A separate
.durable.fixture package is signed only with a short-lived per-run test key,
never published.
