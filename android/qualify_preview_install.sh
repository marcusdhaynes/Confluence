#!/usr/bin/env bash
set -euo pipefail
apk=android/app/build/outputs/apk/debug/app-debug.apk
tests=android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
if [[ "$CONFLUENCE_ANDROID_ISOLATED_PREVIEW" == 1 ]]; then
  pkg=com.somniel.confluence.preview
  if adb shell pm path "$pkg" | grep -q '^package:'; then
    echo 'Expected a clean emulator, not an existing preview installation.'
    exit 1
  fi
  adb install "$apk"
  adb shell pm path "$pkg" | grep -q '^package:'
  if adb shell pm path com.somniel.confluence | grep -q '^package:'; then
    echo 'Unexpected standard package alongside isolated preview.'
    exit 1
  fi
  result=$(adb shell am start -W -n "$pkg/com.somniel.confluence.MainActivity")
  printf '%s\n' "$result"
  grep -Fq 'Status: ok' <<<"$result"
  adb shell dumpsys activity activities | grep -F "$pkg/com.somniel.confluence.MainActivity"
  echo 'PASS: clean install and launch of the isolated .preview Android app.'
else
  adb install -r "$apk"
fi
adb install -r "$tests"
# The existing local, mutually authorized session tests are unchanged.
python3 android/test_session.py
