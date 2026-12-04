# Non-destructive CI/CD recovery — Confluence

## Failed native extension publication (round 2)

- Source run: 47242935009, source commit 0e69a99a5af19052e69ac08faf528f1fb60be1ac.
- Native build completed successfully, including all existing acceptance checks. Publisher downloaded the exact artifact and verified the package SHA-256, then received HTTP 403 Resource not accessible by integration.
- Publisher token reported Contents: write; do not grant broad access, introduce a PAT, bypass protection, or repeatedly retry a deterministic permission failure.
- Existing last published release at inspection: native-access-v2.0.4-build.22, source ee6703a75245375f516bb5fc804228b55976c29e. Preserve it. Build.23 was not published.
- Retained artifact 15792213865; metadata expiration 2027-03-04T01:22:32Z. Artifact ZIP and inner .mext are different digest domains.

### Recovery sequence

1. Inspect repository/organization Actions permissions, tag rules and integration access using authorized admin UI; identify the restriction that produced the 403. Do not weaken required protections or give build jobs write permissions.
2. Confirm artifact 15792213865 is still available and matches the original run/source commit. Download into an empty temporary directory using the Actions run's artifact link, not a similarly named artifact from another run.
3. Verify the inner package against the trusted build output:

   ```sh
   python3 docs/cicd/verify_extension.py --self-test
   python3 docs/cicd/verify_extension.py Confluence-Native-Access.mext 2fbe69948983e02b92d5a5cc4da7893e2db0c8c3049ac7d55cc9a51a4bd79254
   ```

   The verifier checks the expected package digest, exact inventory, CRC, native path, Windows header and companion SHA-256. It does not execute or install the binary, establish signer authenticity, or certify real-world behavior.
4. **Do not rerun the historic publisher from run 47242935009:** that workflow predates the mandatory exact-build dependency security gate. Preserve its artifact for forensic comparison only. The current release workflow must qualify the intended source, exact dependency lock, package integrity and security report before publication. Run 47296745857 proved the gate rejects five findings and skips publication; an administrator fixing HTTP 403 alone is not sufficient. After authorized dependency remediation and permission correction, use the current qualified main workflow (or its authorized manual trigger), never the earlier ungated publisher. If the intended tag already exists, verify metadata and bytes and do not overwrite it.
5. Verify the new public release tag, resolved commit, asset size/digest and actual downloaded bytes. Confirm the application updater recognizes the existing release format. Do not award F02/P04/E01 until their full acceptance criteria are met.

## macOS WebKit

The initial and retried macOS WebKit jobs cancelled; Linux WebKit is supplemental only. Preserve both jobs in the matrix. Investigate runner availability, cancellation reason and job logs before another targeted retry. No missing logs or skipped test can be treated as a pass.

## Website recovery

Previously qualified public website revision: 0e69a99a5af19052e69ac08faf528f1fb60be1ac; Pages run 47242934927 verified public index and app bytes. Preserve existing Pages URL and source tree. Inspect artifact readiness and source-tree checks, then requalify the intended revision. Do not publish superseded content, clear user data, alter rollback checkpoints or bypass tests. A completed deploy status without matching public bytes is insufficient.

## Scope

These procedures preserve existing security and release distribution. Full cross-platform rollback exercise, signing and updater qualification remain outstanding.

## Isolated website restore exercise (Round 12)

Use the preserved Pages artifact 15805112028 from run 47257986607, including artifact.tar and pages-proof.json. The read-only followup-evidence workflow verifies original SHA-256 and all 45 files, rejects unsafe tar members, and restores only into an empty temporary directory. It serves restored files on loopback and runs the original mock-backed account and owned-device browser acceptance tests. No production rollback, remote data changes, or deployment authorization is implied. The verified archive expires March 4, 2027 UTC; retain a qualified copy before expiration. Do not deploy a historical archive over a newer intended revision without explicit authorization and full release qualification.

## Extension candidate advisory triage (Round 12)

Run 47260519255 artifact 15806765828 reports bincode, chrono and pin-utils unmaintained; crypto-bigint timing variability fixed in 0.7.6 and curve25519-dalek AVX-512 arithmetic defect fixed in 5.1.0. None provides an advisory-listed compatible fixed version for the existing candidate series. No cargo update trials were performed because no eligible candidate existed. Maintain the unresolved gate. The Windows target graph experiment is diagnostic only; even inactive features would not justify suppressing the advisory without complete evidence and documented review. Changes to WebRTC/Tauri or cryptographic dependencies require explicit compatibility and application-security qualification before adoption.

## Current application-change and infrastructure blockers (round 24)

- Desktop updater: all four retained platform updater tests in 47292660974 returned HTTP 415 because the application uses an octet-stream Accept header for a JSON release-list API. Separate explicit application-change authorization is required for the minimum header correction and full actual update regression. Do not replace the real request with a mock or alter acceptance.
- Native WebKit: run 47299551268, jobs 144927370399 and 144927370592, both failed original first-video acceptance. Latest macOS viewer gathered no candidates and did not submit an answer; macOS-15 submitted three answers and still had no video. Run a discriminating local browser transport control before any further speculative remedy; preserve original test and thresholds. No browser or runner swap, retry, or timeout inflation as a fix.
- OAuth: authorized provider administrator must configure the expected disabled providers without disclosing credentials and arrange read-only authenticated qualification.
