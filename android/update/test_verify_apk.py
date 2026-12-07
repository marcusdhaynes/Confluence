import unittest

from verify_apk import inspect

CERTIFICATE = "1" * 64
SIGNING = f"""Verifies
Verified using v2 scheme (APK Signature Scheme v2): true
Signer #1 certificate SHA-256 digest: {CERTIFICATE}
"""
BADGING = """package: name='com.somniel.confluence' versionCode='2' versionName='0.1'
targetSdkVersion:'35'
native-code: 'arm64-v8a' 'x86_64'
"""


class DistributionPolicyTest(unittest.TestCase):
    def test_valid_candidate(self):
        self.assertEqual(inspect(BADGING, SIGNING, CERTIFICATE, 1), (2, 35))

    def test_reject_a_wrong_or_extra_signer(self):
        for sig in (SIGNING.replace(CERTIFICATE, "2" * 64),
                    SIGNING + "Signer #2 certificate SHA-256 digest: " + CERTIFICATE + "\n"):
            with self.subTest(sig=sig), self.assertRaisesRegex(ValueError, "pinned"):
                inspect(BADGING, sig, CERTIFICATE, 1)

    def test_requires_v2_or_v3(self):
        with self.assertRaisesRegex(ValueError, "v2 or v3"):
            inspect(BADGING, SIGNING.replace(": true", ": false"), CERTIFICATE, 1)

    def test_reject_debuggable_apk(self):
        with self.assertRaisesRegex(ValueError, "debuggable"):
            inspect(BADGING + "application-debuggable\n", SIGNING, CERTIFICATE, 1)

    def test_reject_not_newer(self):
        for baseline in (0, 2, 10):
            with self.subTest(baseline=baseline), self.assertRaisesRegex(ValueError, "increase"):
                inspect(BADGING, SIGNING, CERTIFICATE, baseline)

    def test_reject_wrong_package_missing_abi_and_older_target(self):
        for before, after, reason in (("com.somniel.confluence", "com.other", "application ID"),
                                      (" 'x86_64'", "", "ABIs"),
                                      ("'35'", "'34'", "Android API")):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                inspect(BADGING.replace(before, after), SIGNING, CERTIFICATE, 1)


if __name__ == "__main__":
    unittest.main()
