# ACE — Autonomous Content Engine

An independent, evidence-first production kernel for autonomous film workflows. ACE turns an approved, structured shot plan into a frame-verified local delivery candidate. It is intentionally **not** a copy of Nomi's GUI, a new foundation model, or a fully autonomous creative director.

## Run locally

Python 3.12+, FFmpeg with libx264, ffprobe. No API key, GPU or Python runtime dependencies for the silent animatic path.

```bash
python -m unittest discover -s tests -v
HASH=$(python -m ace --root .ace init examples/vertical.json)
python -m ace --root .ace approve first-light "$HASH"
python -m ace --root .ace run first-light
python -m ace --root .ace status first-light
python -m ace --root .ace events first-light
python -m ace --root .ace review first-light s01 reviewer-1 4 "Clear staging"
python -m ace --root .ace insights
```

The example is 1080×1920, 24 fps, 432 frames, 18 seconds and four abstract technical shot proxies. It is deliberately silent and does not pretend to be a diffusion-generated feature film. The release task returns a manifest path; its master is the QC-verified MP4. No external publishing. A changed brief requires a new project ID. Asset paths are relative to --root.

## Architecture

```mermaid
flowchart TD
  A[Architect: immutable plan] --> G{Producer approval: exact plan hash}
  G --> M[Motion: isolated per-shot attempt]
  M --> I[Continuity: decode and verify]
  I --> B[Continuity: compare cut boundaries]
  B --> E[Editor: frame-accurate silent MP4]
  E --> Q[Finishing: full decode and format QC]
  Q --> R[Producer: delivery candidate]
  I --> H[Human review]
  H --> J[Evidence-based model insights]
```

The shot contract uses half-open global frame ranges, stable shot identifiers, camera and look metadata, referenced asset IDs, seed, provider and estimated cost. No timing gaps, overlapping ranges or silent substitutions. The ledger uses SQLite WAL, FULL synchronous transactions, unique fencing tokens, bounded retries, dependency failure propagation and a conservative charge-on-claim budget. Paid tasks do not auto-retry after failure or timeout; reconcile with the GPU provider before opening a new project. Cancellation fences late completions but does not terminate a subprocess already running. For actual provider bills, estimates are not enforceable spending caps.

Each attempt writes separate artifacts with SHA-256 evidence. Downstream tasks verify hashes rather than trusting completion strings. The final candidate is not a creative approval or a publishing authorization. Local JSON logs and recorded human reviews provide traceability; visual semantics, identity, captions and audio require additional explicitly authorized workflow stages.

## Optional upstream model integration (not run in CI)

ACE invokes documented upstream CLI entrypoints, independently and without copying third-party implementation or weights. Provision the upstream runtime on a separate GPU worker and mount checkpoints; the initial adapter supports text and optional single authorized image references. Runtime output is normalized to the editorial timeline, with audio removed. No downloads or paid calls are made automatically.

- [MAGI-2](https://github.com/SandAI-org/MAGI-2): upstream describes 482B parameters (~27B active), native audiovisual generation, reference conditioning, 540p/720p and 16 steps. The original bf16 path requires eight ~240 GB GPUs. Upstream describes alternate vLLM-Omni quantized deployments, not yet integrated here. Commercial use requires separate written permission under upstream's community license.
- [MAGI-2 Preview](https://github.com/SandAI-org/MAGI-2-preview): upstream describes 114B parameters (~6B active), fixed 10-second clips, low-resolution generation followed by a refiner, eight Hopper GPUs and approximately 307 GB of checkpoints. Upstream code is Apache 2.0; separately verify all weight/dependency terms.

Set ACE_ENABLE_MAGI=1 and ACE_MAGI_LICENSE_ACCEPTED=1 only after review; for full MAGI-2 also set ACE_MAGI_USE=noncommercial or commercial-authorized (the latter requires actual written authorization, not merely a flag). Set ACE_MAGI2_REPO or ACE_MAGI_PREVIEW_REPO to an installed checkout, and append _REVISION to the matching variable with its pinned 40-character commit SHA. Configure checkpoint paths as upstream documents. These are operator assertions, not legal verification. Each paid shot requires a positive cost estimate. The adapter does not support all upstream aspect/conditioning/serving options, nor has a real GPU generation been verified. No music or audio is added.

[Nomi](https://github.com/aqm857886159/Nomi) informed the vendor-neutral storyboard, per-take traceability, local-first planning and spend approval concepts. Its current README identifies AGPL-3.0-only. ACE does not import Nomi code or reproduce its interface.

The supplied film-studio recording informed the seven-role workflow and the example's exact delivery specification. ACE expresses these roles as deterministic task owners rather than independently deployed LLM agents. Creative script generation is not yet implemented.

## Compounding evidence

Review records are bound to the actual take digest and reviewer ID; duplicate reviewer/take records are rejected. Insights average per take and shrink sparse observations toward a neutral prior. At least ten reviewed takes are required even to mark a provider eligible for a controlled experiment; observations are not causal and never auto-promote a provider.

## Next technical gates

- P0: provider contract tests on pinned, licensed GPU deployments; heartbeat/reconciliation, real spend reservation, subprocess cancellation and stronger artifact immutability.
- P0: authenticated local service; separate project-asset permissions; signed manifests and hash-linked audit event export.
- P1: model-independent script decomposition and reference graph; a real continuity judge with calibrated shot/cut/artifact-level benchmarks; targeted revision tasks and approval invalidation.
- P1: editable multi-track timeline, original or user-authorized sound, captions, creative approval, and standardized interchange.
- P2: controlled draft/refine experiments, held-out quality/cost benchmark, provenance-aware retrieval, GPU admission based on measured capacity. No automatic self-modification or cross-project data disclosure.

Operational boundary: single-machine SQLite, local trusted operator, no distributed worker service, no external publication, no online learning, no production GPU validation. CI is configured for the offline real-media regression suite.

## Compiling briefs and planning revisions

```bash
python -m ace plan examples/brief.json > plan.json
python -m ace init plan.json
python -m ace revision examples/vertical.json plan.json
```

The deterministic planner allocates weighted beats to exact integer frame ranges
with stable tie-breaking. The revision command reports changed shots, affected
cut boundaries and editorial invalidation; it doesn't silently reuse artifacts.
Creative beats are supplied by the user, not hallucinated by a simulated agent.

## ACE 0.2 — production intelligence and experimental qualification

This release connects additional local-first capabilities to the existing production kernel.

| Capability | Implemented behavior | Boundary |
|---|---|---|
| Cinematic world state and temporal knowledge graph | Authored immutable identities, locked attributes, explicit preconditions and state transitions, reference closure and shot snapshots | Not inferred physical-world understanding |
| Pixel critic | Bounded decoded RGB samples, luminance, clipping, contrast and temporal-change flags, artifact-hashed reports | No semantic, facial identity, physics or audio critic |
| Surgical regeneration | Explicit parent plan, exact input/toolchain fingerprint, copy and reprobe unchanged offline takes, rerender changed inputs | GPU reuse disabled; no automatic paid regeneration |
| Creative genome | Deduplicated human ratings grouped by model and task cohort, shrunk estimate and observations | Not a causal quality model |
| Model router | Validates authorization, duration, reference count, budget and hardware offers; exposes cohort evidence | Advisory only; offer data is operator supplied |
| Counterfactual editing | Permutes full shot order, retains duration, validates world transitions; new plan requires approval | No automated creative ranking |
| GPU scheduler | Native Linux GPU inventory and in-root process lock, free-memory admission, isolated device selection | No cluster scheduler or verified GPU deployment |
| Recursive improvement | Hash-bound protocol, fixed case list, one-sided paired sign test, regression and completeness gates | Ratings operator-supplied; advisory only, no automatic promotion |
| Audience intelligence | Digest-bound aggregate funnel data, consistency checks, small-cohort suppression | No live social-platform ingestion or personal tracking |
| Dataset and studio memory | Revocable explicit grant, verified media and critic, human labels, artifact deduplication, lineage-grouped holdout split, metadata-only export | No training/weight updates or media export |

```bash
python -m ace world examples/world.json
HASH=$(python -m ace init examples/world.json)
python -m ace approve persistent-world "$HASH"
python -m ace run persistent-world
python -m ace route persistent-world s01 examples/offers.json
python -m ace review persistent-world s01 reviewer-1 4 "Clear staging"
python -m ace genome
python -m ace operations
python -m ace dataset-grant persistent-world "$HASH" allow
python -m ace dataset
python -m ace dataset-grant persistent-world "$HASH" revoke
python -m ace counterfactual examples/vertical.json first-light-alt s02 s01 s03 s04 > alt.json
```

A counterfactual can only be initialized once its parent exists. For a surgical revision,
edit a copy of the original spec, set a unique project ID and `parent` to the original
project ID; retain unchanged shot IDs. Both projects must be explicitly approved.
The revision planner includes world snapshot changes in its invalidation cone.
The renderer validates input hashes, isolates reused artifacts and regenerates if the
parent artifact fails integrity or the render fingerprint changes. Older 0.1 artifacts
lacking render keys are intentionally ineligible for reuse.

Operational telemetry stores render attempt duration and outcome transactionally with
task completion. Budget values are estimated reservation amounts, never actual billed
spend. The GPU admission path requires Linux, NVIDIA tools, an authorized checkout and
native hardware; it does not reserve machines or provision infrastructure. Its lock
is specific to one ACE root and does not prevent unrelated GPU applications from
starting. Subprocess timeouts terminate the POSIX process group; explicit project
cancellation still fences completions rather than immediately killing the subprocess.

`register-experiment protocol.json` produces a protocol/hash bundle, and
`qualify-experiment registration.json observations.json` evaluates the fixed holdout
case list. Ratings and evidence digests are operator assertions, not independent
attestations; the evaluation cannot activate a model or modify code. A preregistration
hash detects changes relative to a trusted saved registration, not a malicious
replacement of both protocol and digest. Dataset grants authorize metadata export only;
revocation prevents future exports and cannot retract prior local exports.
Audience reports accept only operator-provided aggregated windows, not live platform data.

## ACE 0.3 — local-first generation and research integration

See [local generation](docs/LOCAL_GENERATION.md) for six investigated upstream
repositories, exact setup contracts and cost/security/licensing tradeoffs.
New provider lanes: comfy-wan, comfy-ltx, lightx2v-wan and standalone comfy-zimage.
The local adapters use approved workflow profiles and require operator-provisioned
hardware. New CLI: direct, campaign, cost, image-plan, image-run, semantic, frontier.
The native workers are optional; the offline pipeline remains usable without them.

## ACE 0.4 — efficiency and low-cost production

The existing local render pipeline now verifies frames in one strict decode, reuses
hash-bound verification for unchanged bytes, caches cut boundary samples, and
attempts lossless H.264 packet concatenation only for compatible CFR sources.
The previous re-encoder remains the fallback; final QC is independent.

New features: rights-aware asset bank, immutable identity reference versions,
CPU-only still animation, draft-to-master approval proposals, evidence-bound repair
proposals, human acceptance and variant tournaments, and observation-based
render economics. Run `python -m ace hardware` to inventory local resources.
See [efficiency and no-rental production](docs/EFFICIENCY.md) for commands,
measured performance, and remaining qualification gates.

## ACE 0.5 — compounding production evidence

See [compounding production evidence](docs/COMPOUNDING.md) for scoped perceptual
image retrieval, exact still-motion reuse, spatiotemporal diagnostics, local
profile measurement, selective patch generation/composition, durable holdout
trials, profile-level creative memory, consented training corpus manifests and
matched aggregate audience comparisons. All promotion remains advisory;
existing hardware and explicit approvals remain the default.

## ACE 0.6 — capital-efficient creative intelligence

[Platform guide](docs/PLATFORM.md): durable actual local workload benchmarking,
optional pinned CLIP/DETR/RAFT adapters, video near-duplicate retrieval,
cooperative model worker residency, active review/consent-aware dataset
curation and verified multi-objective production optimization. Existing
approved workflows remain intact. Model-dependent paths require independently
provisioned local weights and runtime qualification.
