# ACE 0.6: capital-efficient creative intelligence

This release adds bounded local workload benchmarks, optional learned visual
adapters, model-aware scheduling, temporal asset retrieval and evidence-based
multi-objective decisions. Existing v0.5 commands and approval gates remain.
The default CPU-only dependencies are unchanged.

## Local workload benchmark

```sh
python -m ace --root .ace benchmark-register campaign.json
python -m ace --root .ace benchmark-run CAMPAIGN EXACT_REGISTRATION_SHA
python -m ace --root .ace benchmark-report CAMPAIGN
python -m ace --root .ace benchmark-image image-plan.json EXACT_PLAN_SHA
```

Campaign JSON: id, projects (1–30 fresh, existing, approved project IDs).
All shots must have zero provider-cost reservations and exclude MAGI premium
workers; local video and existing CPU workflows are supported. No new project
or external provider is authorized implicitly. Run invokes the actual engine
task graph, records wall time, render-attempt timings/status, master integrity
and exact host/plan hashes. A failed project is recorded; a process interruption
leaves a durable ambiguous running record that blocks resubmission. Reconcile
manually and use new approved project IDs after verifying the worker state.
Reports do not claim energy or per-process memory from wall time. Supply actual
measurements via v0.5 inference-observe and cost accounting. Image benchmark is
a single explicit local image job, with hash-bound receipt and elapsed time;
a failed/ambiguous image job cannot reuse its ID. Creative approval is separate.

Observed full-resolution CPU control: one 1080x1920, 24 fps, 432-frame,
18-second, four-shot animatic workload completed all 15 tasks in 23.471s on
the development executor. This is one workload, not a speedup claim, real
diffusion benchmark, energy measurement or creative-quality comparison.
No rented GPUs, downloaded checkpoints or actual model inference were used.
A batch of 3+ equivalent workload repetitions and accepted outputs is a useful
next step on the user's existing local hardware. Do not compare arbitrary
prompts, precision or native resolutions as equivalent.

## Learned visual retrieval and verification

```sh
python -m ace semantic-index index.json
python -m ace semantic-search query.json
python -m ace semantic-continuity PROJECT SHOT temporal.json
python -m ace learned-vision PROJECT SHOT vision.json
```

The optional CLIP and DETR adapters require operator-installed pinned torch,
transformers and Pillow versions. A model record contains path (inside root),
files (relative filename: SHA-256 for every file), runtime (torch,
transformers, Pillow exact installed version strings), and device (cpu/mps/cuda).
Provide licensed offline safetensors checkpoints and their complete manifests.
No remote code, dependency installation or automatic weight downloads. The
optional RAFT-small adapter accepts flow: {path,sha256,torch,torchvision,device};
provide a compatible locally obtained state dict, not a model object. It
loads with weights_only=True and strict keys. Do not execute untrusted weights.
Upstream reference: https://huggingface.co/docs/transformers/model_doc/clip
and https://github.com/Comfy-Org/ComfyUI/blob/master/server.py.

Index record: asset, scope, model. Query: scope, model, text, limit.
Image RGB or sampled video frame features are normalized, stored permanently
with exact model and asset hashes, then searched by cosine similarity.
The query can return suggestions only. Scope is operator-declared, not an
authenticated tenant boundary. Scan is capped at 10,000 rows and checks
candidate file integrity. Visual features can leak information; keep the
local index private, and verify rights before using any result.

Temporal JSON: model, concepts (1–16 text labels), samples (2–16); reports
adjacent learned visual similarities and concept cosine scores. Scores are
not probabilities, identity measurements or robust object detection.
Vision JSON: samples (2–8), threshold_bp, optional detector model and/or
flow model. DETR reports predicted class/box/confidence observations and
class+IoU associations between sampled frames; RAFT reports estimated optical
flow and global translation/residual summaries. Square resizing and sparse
sampling limit fidelity. No face recognition, identity guarantee or automatic
quality rejection. The offline suite uses explicit mocked backends; real model
runtime/quality needs separate qualification on pinned local assets.

## Video-level perceptual memory

```sh
python -m ace video-index index.json
python -m ace video-search query.json
```

Index: asset (cleared bank video), scope. Query: asset, scope,
max_distance_bp, max_duration_delta_bp, limit. Uniform presentation-time
samples are represented by directional gradient/color signatures; bounded
monotonic dynamic time warping compares temporal sequences and reports
duration difference. Exact and near matches are differentiated; no edit
or substitute is automatically approved. Sampling can miss short inserts.

## Cooperative model residency

```sh
python -m ace resident-schedule ready.json
python -m ace worker-inspect
python -m ace worker-release-plan
ACE_DEDICATED_COMFY=1 python -m ace worker-release EXACT_PLAN_SHA
```

Ready record: projects, limit, optional last_profile (profile SHA). Schedule
only approved pending render tasks with completed dependencies and projected
remaining budget, group same-profile tasks then favor overlapping pinned
weight-file hashes. It does not reorder an existing graph, reserve GPU memory
or claim actual resident model state. The current worker endpoint is the
existing explicit loopback ACE_COMFY_URL; inspection returns queue and system
stats. ACE uses an exclusive root-local cooperative lock around Comfy
generation, LightX2V generation and explicit eviction. A dedicated idle
worker is required for release. The /free request is asynchronous: measure
memory after it completes. External clients/roots are not controlled. Do not
expose this worker or share it with unrelated jobs. Worker status is not
portable proof of which weights are loaded.

## Active learning and economic optimization

```sh
python -m ace active-review queue.json
python -m ace review-queue projects.json
python -m ace optimize comparison.json
```

Active queue: scope, limit. Requires consented perceptually indexed stills,
uses v0.5 corpus grouping to exclude held-out examples, favors underrepresented
labels/lineage groups and visual diversity; exact/near-duplicate selections
are suppressed. It is transparent heuristics, not model uncertainty.
Review queue: projects, limit. Verified non-trial takes ranked by missing
reviews and existing reviewer disagreement (skips reserved trial lineages).
No auto-labeling, export or training. New corpus snapshots may change groups;
pin each frozen corpus for any future training job.

Comparison: projects (2–100), cohort, window, min_impressions (>=100),
max_cost_millicents, min_rating_bp. Same lineage and exact delivery format;
require accepted masters, at least two reviews and acceptance per shot,
complete metered attempt costs, render durations and matched aggregate
audience windows. Deduplicate master artifacts; reject missing or estimated
evidence. Pareto frontier maximizes human rating and completion rate while
minimizing observed render costs and attempt processing time. Retain raw
observations and reject rather than impute missing evidence. Audience metrics
are observational, not randomized causal lift; costs exclude editing/labor.
No publishing or automatic promotion.

## Operational rollout

1. Run hardware inventory and use owned CPU or local accelerator; no rental.
2. Install only explicit licensed model/runtime versions with verified hashes.
3. Run the local image and video campaigns using the same workload contracts.
4. Record actual measured energy, peak memory, latency, failures and accepted
   outputs; qualify with v0.5 held-out trials and explicit approvals.
5. Use retrieval/region editing first, then selectively generate.
6. Review diverse training examples and compare real audience performance.
7. Keep model residency scheduling advisory, and never evict a shared worker.

CI is intentionally offline and dependency-free beyond FFmpeg. Its model/API
fixtures validate data contracts and failure logic, not real model capability.
