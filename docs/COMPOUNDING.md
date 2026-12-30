# ACE 0.5: compounding production evidence

The existing v0.4 pipeline and approval semantics are unchanged. This release
adds local commands and durable SQLite tables, with no model downloads, provider
spend, background daemon, or automatic change to an approved shot.

## Visual reuse and continuity

```sh
python -m ace perceptual-index index.json
python -m ace perceptual-search query.json
python -m ace continuity PROJECT SHOT
python -m ace continuity-cuts PROJECT
python -m ace creative-genome
```

Index record: asset, scope, tags (operator-authored). Query: asset, scope,
max_distance_bp, limit, optional required_tags. Index only supports still images;
it stores two directional gradient hashes, a color histogram, luminance and
operator tags. A bounded scan of one scope filters by tags and visual distance,
and verifies candidate bytes before returning matches. This is a perceptual
proxy, not embedding-based semantic retrieval or face recognition. Scope is
an operator label, not authenticated tenant separation. Near duplicates never
authorize reuse or silently replace an approved asset. Exact CPU image-motion
revision reuse now uses the same content and renderer/toolchain checks as
animatic reuse, with copies isolated from parents. GPU reuse remains disabled.

Continuity reports sample actual verified shot frames, estimate small camera
translations, score 4x4 spatial blocks and flag isolated change spikes. Cut
reports include authored world-state snapshots and cut intent. A camera move,
lighting change, or intentional edit may trigger the proxy; identity, physics
and semantic continuity are **not** inferred. Use the existing pinned VBench
integration and human review for higher-level judgments.

Creative genome aggregates verified human ratings by provider/profile, shot
camera, look and task cohort; identical artifact bytes are one observation.
No model weights are modified. Training labels and reports are local.

## Measured local inference and distilled profiles

```sh
python -m ace hardware
python -m ace inference-observe PROJECT SHOT measurement.json
python -m ace inference-recommend workload.json
```

Measurement fields: attempt (execution token), device (cpu/mps/cuda),
precision (fp32/bf16/fp16/fp8/int8/int4/mixed), steps, peak_mib,
peak_ram_mib, energy_mwh, basis (operator-metered or operator-estimated),
optional notes. The profile, successful execution duration, approved spec and
artifact are bound to the record; telemetry is supplied by the operator.
Record an observation only on the same host that executed the worker.
Requests: width, height, fps, frames, max_energy_mwh, max_elapsed_ms.
Suggestions require at least three distinct accepted metered artifacts for
identical delivery workloads on that hardware identity, with 25% memory
headroom and conservative observed maximum latency and energy. Estimated
observations never qualify. This considers successful attempts only; also
consult v0.4 economics to evaluate failures and actual costs. A candidate
is a recommendation, not an automatic scheduling or safety guarantee.
Use inference-revision with project, shot, new_id, profile (path/hash),
max_energy_mwh and max_elapsed_ms to prepare a same-provider revision.
Initialize and approve its returned spec separately; no existing render changes.

Benchmark pre-pinned workflow variants (including distilled, quantized, and
offloaded models) without changing an approved profile or automatically
renting hardware. Profile-declared weights, steps, precision and metering
require independent runtime verification. Real hardware/model qualification
is not performed by the offline test suite.

## Selective refinement

```sh
python -m ace refinement-plan region.json > region-registration.json
python -m ace refinement-crop region-registration.json EXACT_PLAN_SHA
python -m ace refinement-patch-job region-registration.json patch-job.json
python -m ace refinement-composite-plan region-registration.json BANK_PATCH_ID > composition.json
python -m ace refinement-composite composition.json EXACT_COMPOSITION_SHA
```

Region record: id, asset, x, y, width, height, feather in source pixels.
Crop and compose require separate exact approval hashes. The patch job record
contains id, prompt, seed and a pinned profile {path,sha256}. It prepares an
ordinary reference-conditioned local image job; explicitly submit its returned
job/approval using image-run if desired. An installed pinned workflow may
perform localized latent processing internally. ACE itself does not manipulate
a model's latent tensors or implement multi-frame diffusion inpainting.
Ingest the resulting patch into the rights-aware bank after checking rights.
The composite outputs lossless RGB PNG and verifies every output pixel against
the calculated blend, preserving every pixel outside the selected region
exactly. Source/patch rights must permit derivatives; no automatic ingestion.
RGB conversion does not preserve alpha, HDR or arbitrary color metadata.

## Governed recursive improvement

```sh
python -m ace trial-register protocol.json
python -m ace trial-evaluate TRIAL
python -m ace trial-decide TRIAL REPORT_SHA REVIEWER approve
python -m ace trial-status TRIAL
```

Protocol: id, baseline_profile, challenger_profile (profile file SHA-256),
cases (20–200 {baseline,challenger,shot} records), min_wins_bp,
max_losses_bp, min_latency_gain_bp. Create and approve sibling plans before
registering, but do not execute them until enrolled. Cases must compare the
same provider, prompt, seed, camera, format, asset and authored world context,
varying the profile (and estimated costs) only. Each independent root lineage
can enter one trial, and active dataset grants disqualify that lineage.
Future project dataset grants on enrolled lineages are blocked. Historical
external copies cannot be revoked, and asset-level rights scopes are separate.

Evaluate actual verified takes with two common human reviewers per pair,
distinct artifacts and observed execution duration. All cases must finish;
challengers must be accepted, win above the preregistered quality threshold,
meet the regression and latency limits and pass a one-sided sign test.
Two explicit distinct operator approval labels on the current report are
required for advisory promotion; changes in evidence invalidate approvals.
This is not a blinded experiment or authenticated multi-person authorization.
It does not change runtime policy, deploy code or perform autonomous retraining.

## Dataset and audience intelligence

```sh
python -m ace training-consent consent.json
python -m ace training-corpus
python -m ace audience-compare matched.json
```

Consent: asset, group, label, authorization, allow (boolean). The operator
asserts specific training authorization separately from general usage rights.
The corpus is a metadata-only manifest of consented indexed stills; exact
and perceptually near duplicates, plus declared lineage groups, are clustered
before deterministic train/holdout assignment. Revocation excludes a record
from future snapshots; previous exports remain. A new corpus can change
splits, so pin the manifest hash for each experiment. Heuristic similarity
can miss duplicates; no automated training or image export is performed.

Audience comparison requires same lineage, duration, aggregate cohort and
window, distinct verified masters and at least 100 impressions per arm.
It reports start and completion rate deltas, not causal lift. No live ingestion,
individual data, or automatic creative promotion.

## Test boundaries

Offline tests exercise actual FFmpeg image creation, perceptual retrieval,
lossless compositing, selective render reuse, cut/shot diagnostics, consent and
revocation. Synthetic worker completions validate the positive calibration and
trial state machines without claiming a real model run or empirical ratings.
Use a dedicated offline worker, approved weight licenses and genuine measured
data for production qualification.
