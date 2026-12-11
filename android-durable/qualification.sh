#!/usr/bin/env bash
set -euo pipefail
pkg=com.somniel.confluence.durable.fixture
preview=com.somniel.confluence.preview
activity=com.somniel.confluence.MainActivity
root="$RUNNER_TEMP/durable"
test "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" = 1
if adb shell pm path "$pkg" | grep -q '^package:'; then exit 1; fi
if ! adb shell pm path "$preview" | grep -q '^package:'; then adb install "$root/preview.apk"; fi
adb install "$root/v1/app.apk"
adb shell pm path "$preview" | grep -q '^package:'
meta() { adb shell dumpsys package "$pkg"; }
ver() { meta | sed -n 's/.*versionCode=\([0-9]*\).*/\1/p' | head -1; }
first() { meta | grep -m1 'firstInstallTime'; }
[[ "$(ver)" == 1 ]]
before=$(first); test -n "$before"
adb shell am start -W -n "$pkg/$activity" | grep 'Status: ok'
# Synthetic private app data only. The production package is never installed.
adb shell "run-as $pkg sh -c 'mkdir -p files; echo retained-durable-fixture > files/durable-marker'"
if [[ "$preview" == com.somniel.chatgptbackup.preview ]]; then
  adb shell svc wifi disable
  adb shell svc data disable
fi
# Explicit adb -r is the lab installation path, not no-touch production proof.
adb install -r "$root/v2/app.apk"
[[ "$(ver)" == 2 && "$(first)" == "$before" ]]
[[ "$(adb shell "run-as $pkg cat files/durable-marker" | tr -d '\r')" == retained-durable-fixture ]]
adb shell pm path "$preview" | grep -q '^package:'
adb shell am start -W -n "$pkg/$activity" | grep 'Status: ok'
echo 'PASS: same-key v1→v2, original installation/private marker retained, existing preview still coexists.'
