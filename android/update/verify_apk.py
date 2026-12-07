#!/usr/bin/env python3
"""Read-only distribution preflight. No signing, uploading, or device writes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

PACKAGE = "com.somniel.confluence"
MAX_APK_BYTES = 100 * 1024 * 1024
CERT = re.compile(r"^Signer #\d+ certificate SHA-256 digest: ([0-9a-f]{64})$", re.M | re.I)
PKG = re.compile(r"^package: name='([^']+)' versionCode='([0-9]+)'", re.M)
TARGET = re.compile(r"^targetSdkVersion:'([0-9]+)'$", re.M)
ABI = re.compile(r"^native-code:\s*(.*)$", re.M)


def inspect(badging, signing, expected_certificate, previous_version):
    expected_certificate = expected_certificate.lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected_certificate):
        raise ValueError("expected certificate must be a pinned SHA-256 digest")
    certificates = CERT.findall(signing)
    if [x.lower() for x in certificates] != [expected_certificate]:
        raise ValueError("APK must have exactly one signer matching the pinned distribution certificate")
    if not re.search(r"^Verified using v[23](?:\.\d+)? scheme .*: true$", signing, re.M):
        raise ValueError("APK must verify with the v2 or v3 signing scheme")
    package = PKG.findall(badging)
    if len(package) != 1 or package[0][0] != PACKAGE:
        raise ValueError("APK does not match the Confluence application ID")
    version = int(package[0][1])
    if not 1 <= previous_version < version <= 2_100_000_000:
        raise ValueError("APK versionCode is not a valid increase from the installed baseline")
    target = TARGET.findall(badging)
    if len(target) != 1 or int(target[0]) < 35:
        raise ValueError("APK must target Android API 35 or newer")
    if re.search(r"^application-debuggable", badging, re.M):
        raise ValueError("debuggable packages cannot enter the distribution channel")
    abi = ABI.findall(badging)
    if len(abi) != 1 or not {"arm64-v8a", "x86_64"} <= set(re.findall(r"'([^']+)'", abi[0])):
        raise ValueError("APK must include the qualified phone and TV ABIs")
    return version, int(target[0])


def attest(apk, build_tools, certificate, previous_version):
    if not apk.is_file() or not 1 <= apk.stat().st_size <= MAX_APK_BYTES:
        raise ValueError("APK absent or outside the distribution size bound")
    with apk.open("rb") as stream:
        size_before = apk.stat().st_size
        digest_before = hashlib.file_digest(stream, "sha256").hexdigest()
    def tool(name, *args):
        return subprocess.run([str(build_tools / name), *args, str(apk)],
                              check=True, capture_output=True, text=True, timeout=90).stdout
    signing = tool("apksigner", "verify", "--verbose", "--print-certs")
    badging = tool("aapt", "dump", "badging")
    version, target = inspect(badging, signing, certificate, previous_version)
    with apk.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if size_before != apk.stat().st_size or digest != digest_before:
        raise ValueError("APK changed during verification")
    return {"packageName": PACKAGE, "versionCode": version, "targetSdk": target,
            "tag": f"confluence-android-{version}", "sha256": digest, "size": size_before,
            "signerSha256": certificate.lower()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apk", type=Path, required=True)
    parser.add_argument("--build-tools", type=Path, required=True)
    parser.add_argument("--certificate", required=True)
    parser.add_argument("--previous-version", type=int, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(attest(args.apk, args.build_tools, args.certificate, args.previous_version),
                         indent=2, sort_keys=True))
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        parser.exit(1, f"Distribution preflight failed: {error}\n")


if __name__ == "__main__":
    main()
