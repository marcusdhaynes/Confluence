# CI/CD Completion Register — Confluence

Round 7 of persistent tracking. Original infrastructure-only baseline: `ee6703a75245375f516bb5fc804228b55976c29e`. Previous infrastructure implementation: `0e69a99a5af19052e69ac08faf528f1fb60be1ac`. This register does not authorize application changes.

## Scoring and maintenance

Each task has equal weight within its category; category credit = verified tasks / all applicable tasks × category weight. Pending means implemented and awaiting evidence or an active check; unverified means incomplete or not yet demonstrated; blocked means a specific external restriction prevents verification of that task, not the whole assignment. No tasks classified non-applicable. Keep all unfinished tasks and acceptance criteria; expand/split only with explicit history and comparable scoring. A single run does not establish repeatability. Round 1 baseline was retrospectively reconstructed from prior evidence. Round 2 uses the previous persisted score without changing any task acceptance criteria or denominator. Register commit means the commit containing this file (resolve with git log -- docs/CICD_COMPLETION.md); no self-referential SHA.

Previous verified: **32.26%**. Current verified: **34.40%**. Change: **+2.14 percentage points**. Counts: {"Verified":25,"Unverified":25,"Pending":14,"Blocked":10}. No final completion declaration.

| Category | Weight | Verified / total | Category completion |
|---|---:|---:|---:|
| Comprehensive Infrastructure Audit | 5% | 2/6 | 33.33% |
| Root-Cause Failure Resolution | 15% | 1/6 | 16.67% |
| Build Speed Optimization | 15% | 4/7 | 57.14% |
| Independent Platform Qualification | 10% | 4/8 | 50.00% |
| Test Reliability and Coverage | 10% | 3/6 | 50.00% |
| Infrastructure Resilience and Recovery | 10% | 1/6 | 16.67% |
| Dependency and Toolchain Stability | 5% | 0/5 | 0.00% |
| Queue and Concurrency Management | 5% | 1/5 | 20.00% |
| Artifact and Release Management | 5% | 1/5 | 20.00% |
| Live Deployment and Cache Verification | 5% | 2/5 | 40.00% |
| Security and Permission Integrity | 5% | 2/5 | 40.00% |
| Application Preservation Verification | 5% | 3/5 | 60.00% |
| Rollback and Regression Prevention | 5% | 1/5 | 20.00% |

## Task register

### Comprehensive Infrastructure Audit (5%)

| ID | Requirement | Priority | Acceptance criterion | Status | Implementation / verification evidence and remaining blocker | Commit | Workflow run |
|---|---|---|---|---|---|---|---|
| A01 | Inventory all workflow, trigger, matrix and deployment configurations | High | All 18 existing workflow definitions inspected; inventory retained | Verified | Prior audit inspected all 18 YAMLs at ee6703a7; register inventory below | 0e69a99a | prior audit |
| A02 | Inspect actual failed, cancelled, stalled and successful runs | Critical | All relevant failure classes traced to logs, including historic cancellations | Blocked | Pages logs available; macOS cancelled job logs unavailable | 0e69a99a | 47157240492; 47157240418 |
| A03 | Audit build scripts, manifests, lockfiles, compiler and SDK dependencies | High | All platform build inputs and dependency resolution inventoried and validated | Pending | Candidate lockfiles resolved for all five Cargo manifests using Rust 1.100.1; artifact 15794572909. Android/iOS build configurations inspected; pinned toolchain and platform build provenance added; full dependency validation remains pending. | 1480513; round 4 commit | 47246936210 |
| A04 | Audit release, Pages, artifacts, branch rules, secrets and external service dependencies | Critical | All configurations and permissions independently inspected without exposing secrets | Blocked | Pages settings endpoint rejected; branch protection and secrets inaccessible | 0e69a99a | — |
| A05 | Maintain measurable persistent completion register | High | All categories, criteria, evidence, statuses and weights committed; totals internally reconciled | Verified | This register; counts computed from task rows | register commit | — |
| A06 | Repeat final comprehensive audit | Critical | All applicable original directive requirements re-audited, no pending/failing checks | Unverified | Final gate remains open | — | — |

### Root-Cause Failure Resolution (15%)

| ID | Requirement | Priority | Acceptance criterion | Status | Implementation / verification evidence and remaining blocker | Commit | Workflow run |
|---|---|---|---|---|---|---|---|
| R01 | Resolve Pages artifact discovery failure | Critical | Artifact exists and repaired pipeline discovers it and deploys with public checksum verification | Verified | 47242934927 logs show artifact 15791962056 discovered and public index/app checksums OK | 0e69a99a | 47242934927 |
| R02 | Resolve macOS WebKit cancellation | Critical | Native macOS WebKit job completes with test logs; cause classified | Unverified | macos-latest diagnostic retry timed out after three created requests, host invitation expired/cancelled, viewer exhausted retries; final peers new/closed and no video, no page exceptions. Historical cancellation cause and actual connection root cause unresolved; no application change. | c050c694 | 47249038456 |
| R03 | Resolve native macOS queue/cancellation | High | Repeat native macOS jobs complete without excessive scheduling delays; classify cancellations | Blocked | Two native macOS diagnostics passed; scheduling delays fell from 658 to 305s but historic cancellation cause and reasonable queue guarantee unresolved | 0e69a99a; 122e5f2 | 47242934899; 47244414639 |
| R04 | Audit and resolve platform package/signing/emulator failures | High | Android/iOS/desktop/handheld/Pi failures classified and safely resolved | Unverified | Desktop, handheld and Pi packaging suites passed; Android pending; iOS simulator minimum-version warning unresolved under D02. Full failure audit remains open. | 266cf148; c050c694 | 47249816883; 47249816650; 47249816815; 47249038517 |
| R05 | Separate actual application defects from infrastructure defects | Critical | Every encountered genuine app defect documented without source edits; tests retained | Unverified | Exact macOS failure documented from diagnostic log; final state alone does not establish transport root cause. No application edit or weakened test; full classification pending. | c050c694 | 47249038456 |
| R06 | Prevent recurrence of each resolved root cause | High | Regression/failure-injection or repeated qualification proves repairs | Unverified | Pages one pass; repeat and failure-injection outstanding | 0e69a99a | 47242934927 |

### Build Speed Optimization (15%)

| ID | Requirement | Priority | Acceptance criterion | Status | Implementation / verification evidence and remaining blocker | Commit | Workflow run |
|---|---|---|---|---|---|---|---|
| S01 | Capture representative historical baseline | High | Record run elapsed, job execution and queue/dependency delays from actual metadata | Verified | Baseline table and per-job examples below | register commit | 47157240468; 47157240383; 47157240497 |
| S02 | Collect reproducible timing evidence | High | Offline metrics tool handles parallel jobs, missing timestamps and pagination; self-test passes | Verified | Re-executed local self-test this round; local Git blob c70784114ad76e50daa14d802e4775f770323084 matches repository blob exactly | 122e5f2 | — |
| S03 | Verify dependency-aware scheduling and docs-only exclusion | High | Browser-only and register-only diffs skip irrelevant native work; shared/unknown changes retain tests | Pending | Register-only skip confirmed at c2ea92c7; browser-only and shared-code execution still require controlled proof. | 122e5f2; c2ea92c7 | 47244414622 |
| S04 | Verify compiler/dependency caching and incremental builds | High | Comparable cold and warm logs prove cache restoration and reduced compilation; no invalid cache reuse | Verified | Cold no-cache vs warm restored cache on Linux/Windows/macOS; identical native source and compiler, all tests pass; native release compile times 32.60→3.34s, 44.34→6.33s, 53.91→8.17s respectively; logs below | 0e69a99a; 122e5f2 | 47242934899; 47244414639 |
| S05 | Build once and reuse artifacts across consumers | High | Verified outputs reused across independent jobs without redundant compilation; integrity preserved | Verified | Qualified extension output reused by separate publisher and digest checked in 47242935009; independent desktop job 144767499309 downloaded all eight files and matched original build proofs, without any rebuild. Broader compilation deduplication and speed comparison remain under S06/S07. | 0e69a99a; 266cf148; c255485e | 47242935009; 47249816883; 47251327515 |
| S06 | Optimize matrices, parallel tests, checkout and artifact transfer | Medium | Compare runner consumption and equivalent test coverage; remove proven duplicate work only | Unverified | Full matrix and browser dependency setup optimization unfinished | — | — |
| S07 | Measure equivalent performance and publication speed | Critical | Queue, cold/warm compilation, test, packaging, deployment, commit-to-publication and total runner time separately measured | Unverified | Metadata baseline available; cache state and detailed step timestamps incomplete | register commit | — |

### Independent Platform Qualification (10%)

| ID | Requirement | Priority | Acceptance criterion | Status | Implementation / verification evidence and remaining blocker | Commit | Workflow run |
|---|---|---|---|---|---|---|---|
| P01 | Qualify browser unit/account and Chromium/Firefox journeys | High | Existing browser tests, account journey and repeated Chromium/Firefox pass on unchanged web source | Verified | CI browser, account journey, browser-access and five samples each passed | 0e69a99a | 47242935122; 47242934853; 47242935008 |
| P02 | Qualify macOS Safari/WebKit compatibility | High | macOS WebKit job passes; Linux WebKit supplemental | Unverified | macOS 26 ARM64 WebKit first-video test failed again with three attempts; no qualification. Existing macos-14 job unchanged. | c050c694 | 47249038456 |
| P03 | Qualify native Windows/Linux/macOS engine and probe | High | All three current engine and native probe jobs pass | Verified | All three engine jobs and all three native probe jobs passed on both infrastructure revisions; two complete qualification rounds | 0e69a99a; 122e5f2 | 47242935122; 47242934899; 47244414622; 47244414639 |
| P04 | Qualify standalone native extension build and release | Critical | All existing acceptance tests and verified package publication pass | Blocked | Native build and existing 20 encoder, 40 video, 20 lifecycle checks passed; publish job failed HTTP 403 despite contents: write. Artifact and package checksum retained; repository publication permission must be resolved | 0e69a99a | 47242935009 |
| P05 | Qualify Android phone and TV | High | Both emulator integration tests and verified APK artifact pass | Pending | Android job 144759681052 remains active; Rust/SDK/native library and Gradle APK builds passed, phone/TV acceptance and artifact upload not yet completed. | c050c694 | 47249038517 |
| P06 | Qualify iOS device/simulator and ReplayKit | High | Unsigned preview device/sim builds, tests, extension verification pass; signing scope documented | Verified | Unsigned device build and simulator tests passed (10 Swift tests), embedded ReplayKit extension checks passed; two nonzero archives with source-bound SHA-256 and uploaded provenance. Existing unsigned signing scope preserved. Linker warnings for iOS-simulator 18.5 objects linked at 16.0 require compatibility follow-up under D02/P08/X03; physical-device install/signing not certified. | c050c694 | 47249038460 |
| P07 | Qualify desktop Windows/Linux/macOS x64/arm64, handheld and Pi | High | All applicable existing package and extracted runtime tests pass, artifacts verified | Verified | Four desktop platform jobs and shared release-validation passed, each archive extracted and runtime/installer verified; all four package/provenance artifacts present with digests. Handheld extracted runtime/shortcut and Pi native ARM64/media/runtime checks passed and artifacts uploaded. No physical device certification. Independent desktop readback added for F03. | 266cf148 | 47249816883; 47249816650; 47249816815 |
| P08 | Independent publication and shared qualification gates | Critical | Platform-specific failures do not block unrelated platforms; shared/release-critical tests retained | Pending | Web published despite macOS WebKit cancellation; full cross-platform dependency/gate audit pending | 0e69a99a | 47242934927; 47242935008 |

### Test Reliability and Coverage (10%)

| ID | Requirement | Priority | Acceptance criterion | Status | Implementation / verification evidence and remaining blocker | Commit | Workflow run |
|---|---|---|---|---|---|---|---|
| T01 | Preserve existing test source and acceptance thresholds | Critical | Diff proves no test or app source changes and no meaningful check removed | Verified | Previous commit nine YAMLs only; existing commands retained; new round docs and trigger exclusions only | 0e69a99a + register commit | 47242935008 |
| T02 | Verify browser account, permissions and connection regression suites | High | Existing account/Chromium/Firefox and Linux WebKit checks pass | Verified | Completed successful jobs, including startup distribution | 0e69a99a | 47242934853; 47242935008 |
| T03 | Verify network impairment and native media/QUIC suites | High | All three suites pass unchanged | Verified | Completed success | 0e69a99a | 47242934970; 47242935394; 47242934947 |
| T04 | Audit obsolete selectors, assumptions and arbitrary sleeps | High | Every identified obsolete or fragile test resolved without weakening intended coverage | Unverified | Full source-level test audit outstanding | — | — |
| T05 | Deterministic readiness, fixtures and repeated qualification | High | All relevant tests demonstrate repeated reliability and bounded readiness | Unverified | Browser repeat samples exist; full cross-platform reliability not established | — | — |
| T06 | Verify actual application failures are not suppressed | Critical | Review all test modifications and failures against intended behavior | Unverified | Full final audit pending | — | — |

### Infrastructure Resilience and Recovery (10%)

| ID | Requirement | Priority | Acceptance criterion | Status | Implementation / verification evidence and remaining blocker | Commit | Workflow run |
|---|---|---|---|---|---|---|---|
| I01 | Bound Pages artifact readiness and publication verification | High | Readiness checks and public checksum verification execute successfully | Verified | Artifact found; public bytes verified in deploy log | 0e69a99a | 47242934927 |
| I02 | Bound registry and package download retries | High | Transient npm failure recovery proven; deterministic failures fail promptly | Unverified | Retry configuration applied; no failure-injection evidence | 0e69a99a | 47242935008 |
| I03 | Recover transient network, DNS, API limits and service interruptions | High | Bounded backoff/jitter and actionable diagnostics exercised | Unverified | Pages specific only; general recovery pending | — | — |
| I04 | Recover temporary runner/emulator/cache issues | High | Demonstrated recovery without hiding genuine application failures | Blocked | macOS cancellation cause unavailable; emulator/cache recovery not verified | — | 47242935008 |
| I05 | Bound all build/test/package/deploy jobs | High | All workflows have explicit appropriate timeouts, tested failure paths | Unverified | Some limits added; comprehensive audit pending | 0e69a99a | — |
| I06 | Fail closed on incomplete/unverified artifacts | Critical | Missing/corrupt artifact injection fails before publication for each distribution | Unverified | Package provenance utility rejects empty/extra/missing inventory in local fixtures; desktop transfer proof gate implemented; complete corrupt artifact exercises across all formats still needed. | round 5 commit | pending |

### Dependency and Toolchain Stability (5%)

| ID | Requirement | Priority | Acceptance criterion | Status | Implementation / verification evidence and remaining blocker | Commit | Workflow run |
|---|---|---|---|---|---|---|---|
| D01 | Audit/pin GitHub Actions immutable verified revisions | High | All 18 workflows and transitive action constraints audited and pinned where supported | Unverified | Selected pins verified in logs; remaining actions floating | 0e69a99a | — |
| D02 | Pin compatible compilers/runtimes/SDKs | High | All target toolchains validated, no behavior-changing upgrade | Unverified | Rust 1.100.1 qualified native and iOS builds; iOS linker warns that some iOS-simulator objects were built for 18.5 vs linked 16.0. Investigate actual minimum compatibility without modifying app behavior. Other platform toolchains pending. | c050c694 | 47249038460 |
| D03 | Preserve and establish reproducible lockfiles | High | All build/test dependency resolutions reproducible and locked; manifests unchanged unless approved safe | Pending | Audit job 144767499387 completed comparison: all five candidate lockfiles byte-identical in both generations, no added/removed versions, no unsupported registry sources, 545 unique crate versions scanned. Five advisory findings prevent safe adoption; actual deployed dependency and other ecosystems still unverified. | c255485e | 47251327515 |
| D04 | Audit vulnerabilities and deprecated components | Critical | Full dependency/actions vulnerability checks, no suppressed findings, safe remedies | Pending | OSV scan complete with five findings: bincode 1.3.3 RUSTSEC-2025-0141; chrono 0.4.45 RUSTSEC-2026-0543; crypto-bigint 0.5.5 RUSTSEC-2026-0387; curve25519-dalek 4.1.3 RUSTSEC-2026-0620; pin-utils 0.1.1 RUSTSEC-2026-0441. No findings suppressed; scan failed as intended. Candidate path tracing added, full ecosystem audit and safe resolution outstanding. | c255485e; round 7 commit | 47251327515 |
| D05 | Verify local/CI dependency parity and safe cache keys | High | Reproducible build inputs and verified cache behavior on all targets | Unverified | Not yet qualified | — | — |

### Queue and Concurrency Management (5%)

| ID | Requirement | Priority | Acceptance criterion | Status | Implementation / verification evidence and remaining blocker | Commit | Workflow run |
|---|---|---|---|---|---|---|---|
| Q01 | Serialize Pages production publication | Critical | Concurrent/superseded runs cannot interrupt active publication or publish stale content | Pending | Serialization and current tree check deployed; concurrency race test outstanding | 0e69a99a | 47242934927 |
| Q02 | Cancel superseded browser development work safely | High | Burst test shows superseded checks cancel only where safe; manual checks isolated | Pending | Concurrency configured; burst verification pending | 0e69a99a | 47242935008 |
| Q03 | Serialize extension and desktop releases without overwrite | Critical | Concurrent release test proves no incorrect tag/metadata/assets overwrite | Pending | Desktop workflow-only push produced publication intent false and publish-preview skipped after all qualification jobs passed. Coordinated release gate retained; concurrent authorized publication test and extension 403 remain unresolved. | 266cf148 | 47249816883; 47242935009 |
| Q04 | Reduce macOS runner contention and repeated queue cycles | High | Equivalent queue and runner-use comparison across repeated runs | Blocked | Native runner timing improved over two completed runs; macOS WebKit cancelled again; no equivalent repeated queue comparison yet | 0e69a99a; 122e5f2 | 47242934899; 47244414639; 47242935008 |
| Q05 | Consolidate changes and avoid register-only CI churn | Medium | Register changes are excluded from unrelated broad native/CI triggers; changed code still triggers checks | Verified | Docs-only commit c2ea92c7 produced zero workflow runs after subsequent inspection; non-doc workflow changes 122e5f2 triggered all four broad checks. Source paths remain unexcluded by inspection; browser-only selective execution remains separate S03. | 122e5f2; c2ea92c7 | 47244414622; 47244414639; 47244414705; 47244414745 |

### Artifact and Release Management (5%)

| ID | Requirement | Priority | Acceptance criterion | Status | Implementation / verification evidence and remaining blocker | Commit | Workflow run |
|---|---|---|---|---|---|---|---|
| F01 | Verify website artifact identity and availability | Critical | Artifact metadata source SHA, nonzero size and digest plus successful discovery verified | Verified | Artifact 15791962056, size 92049, digest cbd633bd58bb62f57d762348537159ea606d95ef0dfb32c0f8afda55eff5ca03 | 0e69a99a | 47242934927 |
| F02 | Verify native extension exact qualified package | Critical | Build artifact checksum equals publication bytes and release metadata/asset available | Blocked | Existing public build.22 independently verified, but qualified build.23 still unpublished due to HTTP 403. Added separate retained build.23 download and trusted digest check, no release mutation. | c255485e; round 7 commit | 47242935009; 47251327515 |
| F03 | Verify all platform package inventories and source revision | High | Every applicable archive/installer/APK/preview has correct format, version, checksum and exact SHA | Pending | Eight desktop package files independently downloaded and hash matched original source/run-bound proofs. Existing builder checks iOS, handheld and Pi passed; separate readback added for those artifacts. Android pending and publication of build.23 blocked. | c255485e; round 7 commit | 47251327515; 47249038517 |
| F04 | Verify artifact retention, naming, propagation and reproducibility | High | No missing/conflicting artifacts, retention adequate, reproducibility measured where practical | Unverified | Pages case verified only; aggregate audit outstanding | — | — |
| F05 | Verify downloadable releases and updater compatibility | Critical | Download actual qualified artifacts and verify update mechanism without altering formats | Pending | Public build.22 actual downloaded 7342096 bytes and matched trusted SHA-256, embedded companion SHA-256 and package inventory; desktop artifact readback passed. Actual updater and remaining distribution compatibility not yet certified. | c255485e | 47251327515 |

### Live Deployment and Cache Verification (5%)

| ID | Requirement | Priority | Acceptance criterion | Status | Implementation / verification evidence and remaining blocker | Commit | Workflow run |
|---|---|---|---|---|---|---|---|
| L01 | Verify live public index and application revision | Critical | Public index.html and app.mjs SHA-256 match tested source; existing URL unchanged | Verified | Deploy log explicitly records both OK and exact commit | 0e69a99a | 47242934927 |
| L02 | Verify complete asset inventory, routing and base paths | High | All required assets and routes load on public site, exact source mapping | Verified | Two independent live-inventory runs each passed 45 tracked files plus root; expanded Chromium smoke passed all seven hash routes with visible-page/navigation assertions; no runtime exception. Artifacts 15793812331 and 15797640355. | 1480513; c050c694 | 47246936210; 47249038456 |
| L03 | Verify cache invalidation and service worker/offline state | Critical | Repeat deploy, cached browser and offline/update behavior verified without clearing user data | Unverified | Cache-busted HTTP checksum only; browser cache/service worker audit pending | — | — |
| L04 | Verify actual live functionality and external integrations | Critical | Live non-destructive smoke test and required auth/service integration checks pass | Pending | Live Chromium bootstrap and seven route checks passed; authenticated functionality and required external service qualification remain outstanding. | c050c694 | 47249038456 |
| L05 | Verify Pages source/domain/permissions and publication ordering | High | Settings inspected, repeated releases prove correct URL and no stale overwrite | Blocked | Pages settings endpoint inaccessible; one successful deploy | 0e69a99a | 47242934927 |

### Security and Permission Integrity (5%)

| ID | Requirement | Priority | Acceptance criterion | Status | Implementation / verification evidence and remaining blocker | Commit | Workflow run |
|---|---|---|---|---|---|---|---|
| E01 | Restrict extension write permissions to publication | Critical | Build runs read-only and publication alone has write; successful verified release | Blocked | Native build read-only, publication job contents: write confirmed in logs, package verified before release call; release denied HTTP 403, so successful release criterion remains unmet | 0e69a99a | 47242935009 |
| E02 | Restrict Pages permissions by job | High | Read-only prepare and scoped deployment permissions successfully execute | Verified | Prepare and deploy both passed with scoped YAML permissions | 0e69a99a | 47242934927 |
| E03 | Audit branch protections, credentials, secret exposure and signing | Critical | All relevant settings verified and least privilege retained; no secrets exposed | Blocked | Admin endpoints unavailable; signing/release security audit incomplete | — | — |
| E04 | Verify security scanning and dependency vulnerabilities | Critical | No scans bypassed; actionable vulnerability report and safe remediations | Pending | All 545 candidate crate versions scanned, five findings retained in artifact 15801545879. Fail-closed audit and new lock graph path evidence, no dependency changes. Actual runtime reachability, other ecosystems, safe remediation outstanding. | c255485e; round 7 commit | 47251327515 |
| E05 | Verify no unauthorized cost or data changes | Critical | No new service, subscription, credentials, DB changes or billing commitments in infrastructure diff | Verified | Only YAML/docs/measurement script; existing GitHub runners, no new services | 0e69a99a + register commit | — |

### Application Preservation Verification (5%)

| ID | Requirement | Priority | Acceptance criterion | Status | Implementation / verification evidence and remaining blocker | Commit | Workflow run |
|---|---|---|---|---|---|---|---|
| X01 | Verify previous round application source/assets untouched | Critical | GitHub diff only infrastructure workflow files; no application or DB files | Verified | GitHub compare nine workflow files only | 0e69a99a | — |
| X02 | Verify this round infrastructure-only diff | Critical | Diff allowlist only workflow YAML, register and offline measurement utility | Verified | Round 6 commit 206 baseline non-infrastructure blobs identical; round 7 change limited to new read-only evidence workflow, offline graph helper and register. Graph helper self-test and py_compile passed locally. | c255485e; round 7 commit | — |
| X03 | Verify user experience, functionality and compatibility unchanged | Critical | Relevant platform and live tests prove intended behavior/appearance/security unchanged | Unverified | Source untouched; full platform/live qualification pending | — | — |
| X04 | Verify rollback checkpoint and production data untouched | Critical | Git tree shows designated checkpoint and source/data paths unchanged; no production data mutations performed | Verified | Infrastructure-only diffs; no database tools/actions used | 0e69a99a + register commit | — |
| X05 | Final complete diff preservation audit | Critical | Compare full assignment starting SHA through final SHA; no application modifications | Unverified | Final gate not reached | — | — |

### Rollback and Regression Prevention (5%)

| ID | Requirement | Priority | Acceptance criterion | Status | Implementation / verification evidence and remaining blocker | Commit | Workflow run |
|---|---|---|---|---|---|---|---|
| Z01 | Preserve existing known-good releases/checkpoints | Critical | No rollback checkpoint/release deleted or overwritten; existing release tags retained | Verified | Prior diff excludes checkpoints; release list retained; no release edits this round | 0e69a99a + register commit | — |
| Z02 | Identify and verify last-known-good rollback artifacts | Critical | Exact revision and downloadable checksum verified for every applicable platform | Pending | Public native build.22 exact downloadable SHA-256 verified; eight desktop preview files read back and verified; additional retained iOS/handheld/Pi and qualified extension artifact checks added. Full rollback artifact catalog and actual recovery exercises pending. | c255485e; round 7 commit | 47251327515 |
| Z03 | Verify safe publication failure and recovery behavior | Critical | Failed build cannot damage production; repeat failure-injection and rollback exercise | Unverified | Pages guarded publication implemented; exercise pending | 0e69a99a | — |
| Z04 | Permanent regression/preflight checks for resolved causes | High | Each resolved cause protected by repeatable tests or configuration/integrity checks | Unverified | Pages readiness check passed once; full preventative audit pending | 0e69a99a | — |
| Z05 | Document recovery procedures and final repeated qualification | High | Complete non-destructive recovery instructions and repeated qualification passes retained | Unverified | Register created; platform rollback and final repeated run pending | — | — |

## Inventory and evidence

18 workflows at baseline: android, auth-diagnostic, benchmark, browser-access, browser-account, browser-network-benchmark, ci, desktop-packages, handheld, ios, media, native-access-extension, native, pages, raspberry-pi, relay-service, remote-session, rendezvous. Prior change touched nine workflows. No runtime app code changes. Run links use https://github.com/marcusdhaynes/Confluence/actions/runs/<run-id>; full SHAs above. Historical release metadata: native-access-v2.0.4-build.22 asset Confluence-Native-Access.mext size 7342096 bytes digest sha256:6e5fb729bdd59f74eb55beb339c0ea823533394fa30f790128d09666b4dcc814. Metadata is not a verified binary download.

## Performance baseline (UTC GitHub metadata, seconds)

| Workflow | Prior run | Prior elapsed | Modernized run | Current elapsed | Notes |
|---|---:|---:|---:|---:|---|
| Pages | 47157240492 | 22 | 47242934927 | 214 | Prior failed; current success, not comparable speed |
| Browser account | 47157240462 | 45 | 47242934853 | 48 | Equivalent suite, single sample, +6.7% elapsed |
| Direct QUIC | 47157240495 | 79 | 47242934947 | 77 | Single sample, 2.5% shorter elapsed; cache condition unknown |
| Native media | 47157240366 | 86 | 47242935394 | 147 | Single sample, 70.9% longer elapsed; cache/runner condition unknown |
| Network impairment | 47157240410 | 109 | 47242934970 | 259 | Queue/dependency delay 96s, execution 162s; no speed improvement established |
| Native diagnostics | 47157240383 | 1389 | 47242934899 | unknown | queued at evidence snapshot |
| Native extension | 47157240497 | 564 | 47242935009 | unknown | active at evidence snapshot |
| Browser access | 47157240418 | 259 | 47242935008 | 301 | Both cancelled macOS jobs; not comparable full qualification |

Previous engine CI: 632s elapsed; macOS job started 616s after run creation and executed 15s. Previous native diagnostics: macOS started 1305s after creation and executed 84s; Linux 74s, Windows 236s. New Pages prepare started 79s after creation, executed 109s; deploy started 194s after creation, executed 19s. Total two-job runner elapsed 128s; publication checksum confirmation at 01:26:02 UTC, 210s after run creation. Not commit-to-publication (actual push/commit timestamp unavailable in this measurement). New QUIC job execution 73s, account 44s, media 143s. Cache temperature, compilation/test/packaging step-level data and billed runner minutes not inferred. No verified aggregate speed improvement yet. Use `python3 docs/cicd/measure.py --self-test` and `gh api repos/OWNER/REPO/actions/runs/ID > run.json; gh api 'repos/OWNER/REPO/actions/runs/ID/jobs?per_page=100' > jobs.json; python3 docs/cicd/measure.py run.json jobs.json`; fetch all pages if necessary. Tool self-test locally passed, SHA256 0692d524e5e0bbb56591a3686ab7b3f7497d4998a365fe0018300c07b1aad920.

## Current round changes and next gate

Add this register, offline timing utility and exact register/utility exclusions to broad CI/native/media/remote-session push/PR triggers. No app source, behavior, data, secrets, release format, URLs or rollback checkpoint modified. Existing active release and native verification not superseded by browser source changes; broad workflow config changes may enqueue one qualification run. Next: verify selective execution, finish native extension publication SHA/download verification, investigate macOS WebKit cancellation with runner logs, then qualify remaining platform pipelines without triggering unapproved publication. Retain all existing checks. Pages success verified from deploy runner log (not an independent manual browser session).

## Round 2 — evidence and changes

Verified native diagnostics on 0e69a99a and 122e5f2 with source unchanged. Both CI runs passed. Native release run 47242935009 build job 144737920006 passed; publish job 144744350283 downloaded and hash-checked its exact package then failed HTTP 403 Resource not accessible by integration. Token log explicitly shows Contents: write, so do not assume adding YAML permissions solves the repository policy. Last public extension release remains build.22; no release overwritten. Artifact 15792213865 remains available in metadata (expires 2027-03-04T01:22:32Z); ZIP digest 04d12ab5f6cfbf7f983e498ae4fe8ba846748edd6bf3eba6c0ae1687f3813f37; verified inner .mext digest 2fbe69948983e02b92d5a5cc4da7893e2db0c8c3049ac7d55cc9a51a4bd79254. GitHub runner checked both artifact download and inner package SHA, but public release was denied. See docs/cicd/RECOVERY.md for safe failed-job-only recovery. Added offline package verifier; synthetic fixtures passed, Git blob 131a4a9244e6be6f99b5c5bc95ffec9f1a28b2b2; SHA-256 07f4d5f2b6884d71e0ba1671937bca6e6efbf76b6de88f3a991c030732db1107. Local network DNS prevents live site and real package download; no live claim beyond prior verified Pages deployment. Job-specific macOS retry requested; latest attempt still cancelled. Do not lower the macOS requirement.

### Cold and warm native diagnostics comparison

Same native/engine source, same workflows except docs-path trigger exclusions; same Rust 1.100.1, runner OS labels; one paired observation per platform. Cold logs explicitly report no cache; warm logs show cache hit and restored. All native tests and runtime probe checks passed. Times from Cargo completion logs and job metadata, not estimates.

| Platform | Cold job | Warm job | Cold native release compile | Warm native release compile | Reduction | Cold job execution | Warm job execution |
|---|---|---|---:|---:|---:|---:|---:|
| Linux | 144737920023 | 144743807206 | 32.60s | 3.34s | 89.75% | 75s | 35s |
| Windows | 144737919128 | 144743807577 | 44.34s | 6.33s | 85.72% | 123s | 59s |
| macOS | 144737920593 | 144743807749 | 53.91s | 8.17s | 84.85% | 118s | 43s |

Total job execution 316s cold vs 137s warm (56.65% reduction; excludes queue, not billed minutes). Native workflow elapsed 776s vs 348s (55.15% shorter; scheduling confounds comparison). macOS delay from workflow creation 658s vs 305s. Native test-profile compilation (excluding root engine) 15.97→1.73s Linux, 33.32→9.13s Windows, 19.70→3.74s macOS. Native extension build job 693s including packaging/tests; publish job 13s failed; no new commit-to-publication measurement. Browser-access retry does not establish macOS qualification. Previous live Pages public checksums verified at 0e69a99a; no app source changed since.

Round 2 next gate: repository owner/authorized administrator must inspect release/tag rules and Actions integration permissions for the specific 403, then rerun only failed publish job using original artifact; independent remaining work includes dependency lockfile qualification, controlled trigger checks, platform packaging and cache/live inventory verification. This round does not trigger another native extension build or modify any application code.

## Round 3 — qualification without publication

At entry, main was c2ea92c74ca4e4127be1de510eaa059ff2884bec. Its docs-only push has no workflow runs, while 122e5f2 triggered the four broad checks and all completed successfully. Q05 verified; S03 remains pending for a browser-only/shared-code comparison. Last public native release is still build.22; no new publication authorization or cancellation logs obtained, so F02/P04/E01 remain blocked. No blind release retry. Last verified Pages revision remains 0e69a99a and current web tree is 29117406b203e3a8ce6b28bd6a54617ae1e89c58.

Added .github/workflows/infrastructure-qualification.yml: read-only independent jobs for all tracked website file checksums and root, fresh public Chromium smoke test, five candidate Cargo.lock resolutions and checksums, and macos-latest WebKit acceptance using existing tests and Playwright version. No application source, lockfile adoption, release, deployment, database access, or user account mutation authorized. Existing macos-14 job and all release gates retained. Candidate dependency resolution is not a qualification of dependency security or compatibility. New workflow results pending; run IDs added upon evidence. macOS runner label selected because native macos-latest jobs have actually completed; historic WebKit cancellation cause remains unknown. No new speed measurement beyond round 2. Next: inspect all four job logs/artifacts, compare candidate dependency versions against previously qualified versions, safely qualify Android/iOS/desktop/Pi, and finish blocked release access through authorized admin settings.

## Round 4 — verified live inventory, mobile qualification, macOS diagnostics

Round 3 run 47246936210: live-inventory job 144752479741 passed 46 checks (45 tracked web files plus root), artifact 15793812331 (digest sha256:637074d9f5d1ad71536b97ceb8e8fb41ac5fc1f27e6255e4f9466ae1684d9360); browser-smoke job 144752478997 passed live root/Somniel bootstrap/workspace/account, no runtime exception; Rust-resolution job 144752479742 passed five candidate lockfile resolutions, artifact 15794572909 (digest sha256:92e7c35bb4b3c975f2d8351d24b7066fa6a48f0f4d52c8e7803e9b032c679180). Candidate lockfiles are not adopted. macos-webkit job 144752479365 ran on macOS 26.7.2 ARM64, launched Chromium/WebKit and reached own-device acceptance, then timed out at tests/browser-access.mjs:95 after 105000ms. No timeout extension, test removal, or app source repair; diagnostic copy adds bounded state/statistics on same failure and rethrows. Historical macos-14 cancellation cause still unavailable. Latest core CI, native diagnostics, media and QUIC runs 47246936079, 47246936040, 47246936043, 47246936062 all passed. Native diagnostics elapsed 161s vs previous warm 348s, a single noncontrolled comparison dominated by scheduling; not a new build-speed claim.

Round 4 extends live smoke to all seven hash routes with visible page and navigation assertions, and adds package provenance and pinned Rust/cache to existing Android and iOS workflows, preserving existing acceptance commands and artifact names. Separate provenance JSON records exact source SHA, run ID, inventory, nonzero bytes and SHA-256. Existing mobile application code, release checkpoint and signing configuration remain untouched. New verification pending. No completion score increase until all acceptance criteria for an individual task are met. Release 403 unchanged at latest observed evidence; no blind retry. Next: inspect mobile build and diagnostic logs, complete route verification, qualify desktop/handheld/Pi packages without publication and compare lock candidates before adoption.

## Round 5 — master directive cross-check and desktop qualification

Master directive sections mapped without reducing any of the 74 criteria: 1 X01-X05/E05/Z01; 2 A01-A04/R01-R05; 3 S01-S07/Q04-Q05; 4 P01-P08; 5 T01-T06/R05; 6 I01-I06; 7 D01-D05/E04; 8 Q01-Q05; 9 F01-F05; 10 L01-L05; 11 E01-E05; 12 A03/T01/X02/Z04; 13 L01-L05/F02-F05; 14 Z01-Z05; 15 R06/Z04; 16 A05/A06/X05; 17 S01/S07/A06/Z05 and every round report. Crosswalk is not new verification credit; final audit must address every underlying bullet, including cache keys, cost, recovery, safe parallelism and actual publication. No N/A classifications.

Run 47249038456: live inventory job 144759679616 passed 46 checks again (artifact 15797640355); browser job 144759680041 passed all seven visible routes and root/bootstrap; L02 verified. Candidate lockfile artifact 15797445648 produced again; still not adopted or independently compared. macOS job 144759679906 failed; OWNED DEVICE TIMEOUT diagnostic shows created=3, errors=[], final offer=false, answer=false, host invitation expired/cancelled and viewer exhausted retries, no rendered frame. Final state does not prove the earlier ICE/signaling cause. Core CI 47249038458, native diagnostics 47249038492, media 47249038398 and QUIC 47249038384 passed. Native diagnostics elapsed 64s vs 161s previous, uncontrolled queue/runner comparison only. Android 47249038517 and iOS 47249038460 active at snapshot; no cancellation or superseding changes to these workflows this round.

Desktop/handheld/Pi: preserve existing build, runtime, update tests and coordinated desktop publication gate; pin previously qualified native Rust version and enable compiler cache, separate package provenance artifacts, verify exact build SHA/run ID and byte digests of all eight desktop package files before release. Desktop workflow-only push now qualifies without publication; existing checkpoint-change push and explicit manual publish preserve intended release path, no checkpoint modified. Shared publication concurrency prevents simultaneous desktop publications; verification pending. Local package_provenance.py self-test passed five target inventories, exact digest and empty/extra rejection (Git blob 81249ae3f409e41f57ca2ee4c4a4e308ea6f8d52). Workflow syntax structurally inspected; actual runner execution pending. No local full platform builds. Next: inspect mobile and desktop package results, compare candidate dependency resolutions, investigate macOS connection stages and resolve release 403 through authorized settings. No app source changes.

### Round 5 supplemental evidence (same round)

iOS run 47249038460, job 144759679584 completed success. Logs show BUILD SUCCEEDED, TEST SUCCEEDED, ten Swift ViewerTests passed and existing ReplayKit step completed before provenance and package uploads. Unsigned device ZIP SHA-256 a5efcc7da31c00c2e94a2e64ae8f986c07c439be0c4be56460111692563a6f6d; simulator ZIP SHA-256 365b96997687592b206ce4cfbdcdc350eb8a4799b5f5dc119a313f1993fdb08d. Artifact 15798815731, 13016473 bytes, outer ZIP digest faf3e2d6152d0f0d566f66dd2409f67d0e6924588013b32994c2fa644d981b83; provenance artifact 15798930628. P06 verified for its documented unsigned preview scope; warning about iOS-simulator 18.5 object files linked against 16.0 remains under D02/X03, not proof of physical minimum-OS support. Android remains active. Desktop run 47249816883, handheld 47249816650, Pi 47249816815 started; no completion inferred. Local provenance fixture tool blob matches 81249ae3f409e41f57ca2ee4c4a4e308ea6f8d52. Full baseline non-infrastructure comparison confirms 206 blobs unchanged after 266cf148. This docs-only evidence commit avoids superseding active qualification runs.

## Round 6 — desktop and ARM qualification, independent security and artifact readback

Desktop run 47249816883 completed successfully in 490s. All four jobs passed archive extraction, build identity, packaged runtime and available installer checks (Windows 144762376887, Linux 144762376879, macOS ARM64 144762376813, macOS Intel 144762376693); shared release-validation 144762376316 passed. Artifacts: Windows 15800105104, Linux 15799320323, macOS ARM64 15799810194, macOS Intel 15800350664, with respective proofs 15800600055, 15800710148, 15800435089, 15799275808. Publication-intent job 144762376952 explicitly logged false; publish-preview job 144765986532 skipped. Handheld 47249816650 (203s) passed extracted package/SDL/shortcut checks, artifacts 15800195055 and 15796831465. Pi 47249816815 (213s) passed ARM64, H.264, extracted runtime and installer checks; artifacts 15799655152 and 15800250068. P07 verified within documented scope; no physical-device performance claim. All desktop logs reported cold cache, so not comparable with previous warm native-only timings. No new speed improvement asserted. Core CI, native media, native diagnostics, direct QUIC all passed on 266cf148. Android run 47249038517 active at snapshot. Release build.22 remains last public release; build.23 authorization failure unchanged. Website remains same tree 29117406b203e3a8ce6b28bd6a54617ae1e89c58 and previously passed 46 checks twice and seven routes.

Added independent read-only workflow evidence-audit.yml and candidate audit helper. Cross-run downloads reference exact historical run IDs and candidate/artifact names; Rust audit checks both lockfile manifests and compares hashes, reports exact public registry package version advisories through OSV querybatch (https://google.github.io/osv.dev/post-v1-querybatch/), follows per-query pagination, bounded transient retry, and fails on unresolved drift/findings/unscanned sources; no dependency changes. Separate desktop job checks all eight downloaded files against independent source/run/target-bound builder provenance. Separate public extension job verifies the retained build.22 actual download, exact bytes and inner manifest integrity without installing or publishing. No new credentials/services/subscriptions, no new release attempt, no changes to existing active Android/mobile or desktop qualification workflow. New checks pending; structural review performed, local execution not established. This audit does not certify the deployed SBOM or actual updater compatibility. Next: inspect readback and OSV report, address findings without changing runtime behavior, complete Android and platform/cache/security requirements, retain macOS and release permission blockers.

## Round 7 — verified build reuse and vulnerability triage

Evidence audit 47251327515: job 144767499309 independently downloaded four desktop artifact sets (eight files) and all four provenance records; every file size and digest matched the original 266cf1489f729e3e76f79bc201f481400f145495 builder proof, no recompilation. Job 144767499020 independently downloaded the existing public native extension build.22: 7342096 bytes, package SHA-256 6e5fb729bdd59f74eb55beb339c0ea823533394fa30f790128d09666b4dcc814, companion SHA-256 267831d781a872567e189ef40db248064c1ba9fe4e01b1be9aaa6c336d38f353, version 2.0.4, archive checks passed. S05 verified by actual reuse in desktop and extension pipelines; no aggregate speed inference. F02 remains blocked because the newer build.23 is not published.

Rust job 144767499387 completed scan and failed deliberately on retained findings. Both candidate sets contain identical hashes for five lockfiles, no added/removed versions or unsupported sources, 545 public crate versions queried. Report artifact 15801545879, SHA-256 353b028d19d3a61dd1d866974cfe36675e8eaa0384a359464470e0fc877debe6. Findings: bincode 1.3.3 / RUSTSEC-2025-0141; chrono 0.4.45 / RUSTSEC-2026-0543; crypto-bigint 0.5.5 / RUSTSEC-2026-0387; curve25519-dalek 4.1.3 / RUSTSEC-2026-0620; pin-utils 0.1.1 / RUSTSEC-2026-0441. These are candidate advisory matches, not proof of exploitability or a deployed SBOM. No forced updates, suppression, or candidate lock adoption. New trace_candidates.py verifies candidate hashes against prior report and traces shortest lockfile dependency paths for each advisory, including possibly inactive build/dev/target dependencies. Local Python self-test and py_compile passed; tested Git blob 198af0b411035369ab9ce2a51c9235e7f10c1293. Followup workflow retains the security gate as failed until findings are resolved, and independently reads back iOS, Steam Deck portable, Raspberry Pi, and retained unpublished extension artifacts without installation, rebuilding, or publication. New runs pending. No full local platform builds.

### Desktop timing breakdown (cold, run 47249816883)

| Target | Initial job delay | Native cargo test step | Build + packaging step | Extracted package verification | Runner elapsed |
|---|---:|---:|---:|---:|---:|
| Windows x64 | 4s | 35s | 90s | 6s | 247s |
| Linux x64 | 4s | 19s | 149s | 4s | 238s |
| macOS ARM64 | 12s | 32s | 94s | 6s | 217s |
| macOS Intel | 7s | 83s | 210s | 8s | 483s |

Shared release-validation 223s, publication-intent 7s, publish skipped. Sum runner execution 1415s (23m35s), workflow elapsed 490s. Build+packaging includes compiler work and cannot be split accurately using this metadata. Independent desktop readback executed in 12s (initial job delay 132s); public extension readback 9s (43s delay); Rust audit 18s (204s delay). These are distinct verification stages, not equivalent replacement benchmarks. No new measured build speed reduction; no commit-to-publication for skipped/denied releases. Prior cold/warm native comparison retained. Latest broad CI 47251327543, native diagnostics 47251327525, QUIC 47251327508 and media 47251327481 passed. Android 47249038517 still active at snapshot, Gradle assembly passed, emulator checks pending. Website unchanged, last verified public inventory 46/46 and seven routes. macOS WebKit failure and extension release 403 unresolved. Next: inspect actual Rust reachability and other ecosystem advisories, qualify remaining retained artifact readbacks and Android, investigate safe dependency remediation without changing app behavior, then complete caching and recovery tests.
