#!/usr/bin/env bash
# Build only a separate disposable synthetic browser handler, never the Iris signer.
set -euo pipefail
src="$(cd "$(dirname "$0")" && pwd)"
out="$RUNNER_TEMP/confluence-external-browser-fixture"
mkdir -p "$out/classes" "$out/dex"
sdk="$ANDROID_HOME/platforms/android-35/android.jar"
build="$ANDROID_HOME/build-tools/35.0.0"
javac -source 8 -target 8 -bootclasspath "$sdk" -d "$out/classes" "$src/CaptureActivity.java"
"$build/d8" --lib "$sdk" --min-api 23 --output "$out/dex" "$out/classes/org/somniel/confluence/qualification/browser/CaptureActivity.class"
"$build/aapt2" link --manifest "$src/AndroidManifest.xml" -I "$sdk" -o "$out/unsigned.apk"
zip -q -j "$out/unsigned.apk" "$out/dex/classes.dex"
"$build/zipalign" -f 4 "$out/unsigned.apk" "$out/aligned.apk"
# Random ephemeral debug signing credential for the synthetic handler only.
password=$(openssl rand -hex 24)
keytool -genkeypair -keystore "$out/fixture.jks" -storepass "$password" -keypass "$password" -alias fixture -keyalg RSA -keysize 2048 -validity 30 -dname 'CN=Confluence synthetic external browser fixture' >/dev/null 2>&1
"$build/apksigner" sign --ks "$out/fixture.jks" --ks-pass "pass:$password" --key-pass "pass:$password" --ks-key-alias fixture --out "$out/fixture.apk" "$out/aligned.apk"
rm -f "$out/fixture.jks"
"$build/apksigner" verify "$out/fixture.apk"
