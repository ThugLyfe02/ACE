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
