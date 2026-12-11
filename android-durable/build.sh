#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
no_extra_permissions() { :; }
build_payload() {
  local variant task input
  if [[ "$mode" = fixture ]]; then variant=debug; task=assembleDebug; input=app-debug.apk
  else variant=release; task=assembleRelease; input=app-release-unsigned.apk; fi
  CONFLUENCE_CANDIDATE_ID="$package" CONFLUENCE_CANDIDATE_CODE="$v" \
    gradle -p android "$task" --no-daemon
  cp "android/app/build/outputs/apk/$variant/$input" "$tmp/input.apk"
}
# Build lane only: outputs remain local and do not publish or install anything.
mode=${1:?fixture or owner}; stage=${2:?baseline or update}; v=${3:?versionCode}; out=${4:?abs output path}
[[ "$out" = /* && "$v" =~ ^[1-9][0-9]{0,9}$ && "$v" -le 2100000000 && ( "$stage" = baseline || "$stage" = update ) ]]
sdk=${ANDROID_SDK_ROOT:-${ANDROID_HOME:?Android SDK required}}
bt="$sdk/build-tools/35.0.0"
package=com.somniel.confluence.durable
case "$mode" in
 fixture)
   package="$package.fixture"
   key=${DURABLE_FIXTURE_KEY:?a disposable fixture key is required}
   alias=fixture
   export ANDROID_SIGNING_STORE_PASSWORD=android-fixture ANDROID_SIGNING_KEY_PASSWORD=android-fixture
   pin=$(keytool -exportcert -keystore "$key" -storepass:env ANDROID_SIGNING_STORE_PASSWORD -alias "$alias" | sha256sum | cut -d' ' -f1)
   ;;
 owner)
   key=${DURABLE_OWNER_KEYSTORE:?existing owner keystore required}
   alias=${ANDROID_SIGNING_KEY_ALIAS:?existing owner alias required}
   pin=${ANDROID_SIGNER_SHA256:?independently approved certificate SHA-256 pin required}
   : "${ANDROID_SIGNING_STORE_PASSWORD:?store password required}" "${ANDROID_SIGNING_KEY_PASSWORD:?key password required}"
   ;;
 *) exit 2;;
esac
[[ -f "$key" && "$pin" =~ ^[0-9a-f]{64}$ ]]
cert() {
  "$bt/apksigner" verify --print-certs "$1" | python3 -c '
import re,sys
result=set()
for line in sys.stdin:
 if "certificate SHA-256 digest:" not in line: continue
 m=re.fullmatch(r"(?:V[0-9]+(?:\.[0-9]+)* )?Signer(?: #[1-9][0-9]*)?:? certificate SHA-256 digest: ([a-fA-F0-9]{64})",line.strip())
 if not m: raise SystemExit("Unrecognized certificate line")
 result.add(m[1].lower())
if len(result)!=1: raise SystemExit("Expected one verified signer identity")
print(result.pop())'
}
badging() { "$bt/aapt" dump badging "$1" | sed -n "1p"; }
if [[ "$stage" = update ]]; then
  prior=${DURABLE_BASELINE_APK:?supply a known signed baseline APK}
  [[ "$(cert "$prior")" = "$pin" ]]
  before=$(badging "$prior")
  [[ "$before" == "package: name='$package'"* ]]
  ver=$(sed -nE "s/.* versionCode='([0-9]+)'.*/\1/p" <<<"$before")
  [[ "$ver" =~ ^[0-9]+$ && "$v" -gt "$ver" ]]
else
  [[ -z "${DURABLE_BASELINE_APK:-}" ]]
fi
mkdir -p "$out"
[[ ! -e "$out/app.apk" && ! -e "$out/provenance.json" ]]
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
build_payload
"$bt/zipalign" -f 4 "$tmp/input.apk" "$tmp/aligned.apk"
"$bt/apksigner" sign --ks "$key" --ks-key-alias "$alias" --ks-pass env:ANDROID_SIGNING_STORE_PASSWORD --key-pass env:ANDROID_SIGNING_KEY_PASSWORD --out "$tmp/app.apk" "$tmp/aligned.apk"
[[ "$(cert "$tmp/app.apk")" = "$pin" ]]
[[ "$(badging "$tmp/app.apk")" == "package: name='$package' versionCode='$v'"* ]]
"$bt/zipalign" -c 4 "$tmp/app.apk"
no_extra_permissions
mv "$tmp/app.apk" "$out/app.apk"
jq -nc --arg mode "$mode" --arg stage "$stage" --arg package "$package" --argjson version "$v" --arg signer "$pin" --arg sha256 "$(sha256sum "$out/app.apk" | cut -d' ' -f1)" '{mode:$mode,stage:$stage,packageName:$package,versionCode:$version,certSha256:$signer,sha256:$sha256}' > "$out/provenance.json"
