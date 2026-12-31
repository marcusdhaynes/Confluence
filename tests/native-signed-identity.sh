#!/usr/bin/env bash
set -euo pipefail
export CONFLUENCE_QUAL_OUTPUT="$RUNNER_TEMP/confluence-held-evidence"
export CONFLUENCE_PREVIOUS_APK="$RUNNER_TEMP/confluence-public-233.apk"
export CONFLUENCE_CANDIDATE_APK="$RUNNER_TEMP/confluence-held-native.apk"
export CONFLUENCE_CANDIDATE_VERSION=237
export CONFLUENCE_FIXTURE_APK="$RUNNER_TEMP/confluence-external-browser-fixture/fixture.apk"
adb shell input keyevent 82
python3 tests/native-signed-identity.py
