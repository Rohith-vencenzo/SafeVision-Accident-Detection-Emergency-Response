# CrashPulse engineering results — 2026-12-28

## Decision

Keep the supplied weights and detection defaults. Enable the two experimental controls independently for offline calibration. Two crash clips with an overlapping 11-second negative excerpt cannot establish acceptable false alerts per hour, sensitivity on unseen crashes, or real-time readiness. No model was retrained. No emergency calls or Firebase sends were made.

## Source and interfaces

Inspected the local Android `44f8297` (matching upstream HEAD) and detector/backend `1bc36b9` before changes. Android uses Retrofit under `/api/v1/`, bearer sessions and accepted terms. Uploads run via a Python subprocess. The adapter validates a JSON v1.0 result, hashes and private bundle. The supplied YOLO checkpoint reports a single class, `0: Accident`; it supplies source-pixel boxes, without vehicle identities or impact physics. The engine counts each sampled frame once, with explicit missing detections and separate advancement on skipped frames. Default support score 0.6, minimum span 0.5 s, ratio 0.6, three consecutive frames. A completed bundle can include before, strongest and after JPEGs re-decoded from the original clip.

Upload workers and operator ingestion store individual PostgreSQL incidents with `run_id:incident_id` keys. Live mode uses a separate token-authenticated webhook with a fresh invocation token and per-confirmation identity. The team outbox targets active non-admin reviewers. FCM is best effort. The app deduplicates by incident ID. Source time is distinct from wall-clock occurrence time. Android debug defaults to a LAN HTTP address; release disallows cleartext. Configure a trusted HTTPS origin before release. The existing emergency number is 108; regional suitability requires operator verification.

## Experiments

Checkpoint SHA-256 `9671f95363f05fff285e5290500ee0c935738b5be094037f29dc9780b420ec13`. Fresh CPU inference used torch 2.11.0, ultralytics 8.4.264, OpenCV 4.14, image size 640 and four torch threads. Manual review of sampled frames found one intersection collision in `accident_demo2.mp4` (149 frames, 25 FPS) and a motorcycle crash behind passing vehicles in `test_in_heavy_traffic.mp4` (888 frames, 30 FPS). Both are development examples. Sampling makes impact times approximate.

The association idea draws on [ByteTrack](https://arxiv.org/abs/2110.06864), which studies tracking and occlusion. Its published tracking metrics do not measure accident accuracy. Here, the model predicts accident regions, so the implementation follows one overlapping region before confirmation, without assigning vehicle IDs or counting weak boxes as positives. IoU below 0.05 begins fresh evidence. An already confirmed event can wait up to `min(0.5, max_sample_gap_seconds)` beyond the ordinary gap if an overlapping box reappears. Disjoint returns beyond the ordinary gap start fresh. The values are hypotheses. Rapid camera motion may break a track; two close crashes may merge. Persistent false detections can still pass.

Replay of archived full-frame observations using frame index / FPS reproduced the original alerts at 0.960 s and 13.333, 15.333 s respectively. An initial always-split rule produced an extra 3.880 s alert as the two cars separated. Preserving normal grouping after confirmation removed that regression. The revised replay gave 0.960 s and 13.333 s, one per clip. Archived runs of the same footage count once. These times are video positions, not end-to-end latency.

Fresh inference at **stride 6** shared detections between engines. All entries are confirmation times in seconds. Each variant is derived from the same two scenes.

| Input | Intersection baseline | Spatial | Traffic baseline | Spatial |
|---|---|---|---|---|
| Original | 1.44 | 1.44 | 13.6, 15.6 | 13.6 |
| Intensity ×0.25 | 1.44 | 1.44 | 13.6, 15.6 | 13.6, 15.6 |
| Intensity ×0.45 + 125 | 1.20 | 1.68 | 13.6, 15.6 | 13.6, 15.6 |
| 19 px horizontal blur | 1.20, 4.80 | 1.20 | 15.6 | 15.6 |
| 320 × 180 | 1.44 | 1.44 | 13.6, 15.6 | 13.6 |
| Horizontal mirror | 1.20 | 1.44 | 13.6, 15.6 | 13.6, 15.6 |

Across 12 correlated cases, extra confirmations fell from six to three; first confirmation moved later twice. The traffic blur case was two video seconds later than clean in both modes. At stride 7, baseline traffic first alerts under darkness and haze moved to 15.633 s, versus 13.533 s clean. Sampling phase matters. CPU wall time for the 29.6-second clip at stride 6 ranged from 36.77 to 84.46 seconds under concurrent workloads. This is not a controlled throughput benchmark.

Calibration smoke test: a manually assigned intersection interval [0.6, 5.0] and the re-encoded first 11 s of traffic before the crash, spatial mode at stride 6. One alert at 1.44 s, zero alerts on the excerpt. There are no independent negative hours here. A real adapter subprocess also verified the intersection's private bundle and saved evidence at stride 6.

**Contrast ablation:** Repeating clean, dark and haze at stride 6 with normalization improved the spatial intersection haze time from 1.68 to 1.44 s. It also reintroduced a duplicate on clean traffic (13.6 and 15.6 s), while dark and haze traffic still had two alerts. Leave normalization disabled. There is no evidence here for routine enhancement of all footage.

## Reproduction from the detector directory

```powershell
.venv\Scripts\python.exe stress_test.py test_clip/accident_demo2.mp4 test_clip/test_in_heavy_traffic.mp4 --stride 6
.venv\Scripts\python.exe stress_test.py test_clip/accident_demo2.mp4 test_clip/test_in_heavy_traffic.mp4 --stride 6 --normalize-contrast --conditions dark haze clean
.venv\Scripts\python.exe main.py --source test_clip/accident_demo2.mp4 --spatial-consistency --no-save --json
.venv\Scripts\python.exe -m unittest test_crashpulse
.venv\Scripts\python.exe -m unittest discover -s tests
```

Use `decision.spatial_consistency` and `inference.normalize_contrast` in existing config blocks, or the CLI flags on `main.py` and `evaluate.py`. Both default off. The intensity option estimates the 2nd–98th percentile range on a reduced grayscale frame and stretches BGR values with bounded gain. It skips flat and wide-range inputs. Evidence stays original. It can amplify sensor noise or cause flicker. The stress harness tests baseline and spatial rules with the same selected preprocessing; compare separate runs to measure preprocessing.

## Safety and validation

- A live JPEG now tracks only the current candidate's strongest support so far. Optional confirmation metrics are checked by the API. Old payloads remain accepted. Diagnostic webhook acceptance is separate from phone delivery. Inspect backend history after an ambiguous failure; replaying a clip can page reviewers again.
- Android detail selects the correct incident within the run, shows sampled support and timing, and offers available evidence roles. Phone location requires a separate choice after Proceed. Location retries with identical payload and key return the saved action. A location request never initiates a call.
- The local `tests/` directory is intentionally Git-ignored upstream. The standalone `test_crashpulse.py` covers core regressions for fresh checkouts; local integration tests additionally exercise JPEG identity, delivery failures, synthetic video callbacks and evaluation. Backend tests used a temporary isolated PostgreSQL 18 cluster and simulated notifications. Android debug assembly and JVM tests passed. Physical-device permission, alarm, FCM and telephony flows remain unverified.
- For release evaluation, use whole videos grouped by source, camera, site and time. Keep entire incidents and every derivative in one split. Actual scoring rejects byte-identical copies, warns about shared camera or location IDs and excludes partial clips. Manifest-only validation does not read media. Re-encodes still require manual grouping.
- Compare `alert_level` precision, recall and p95 signed delay (one confirmation instant per event with explicit tolerance), existing interval metrics, duplicate alerts, false confirmations per normal hour and measured capture-to-device delay. Test independent long negative streams, near misses, queues, parked damage, cuts and different regions. Stratify real rain, fog, night, glare, occlusion, viewpoint and resolution. Synthetic intensity and mirror tests cannot establish those results. Set operating limits before opening the held-out split.
