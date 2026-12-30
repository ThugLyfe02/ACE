# ACE 0.4: local-first production and efficiency

## Measured baseline

One offline execution of examples/vertical.json (18 seconds, 432 frames,
1080x1920, 24 fps, four animatic shots) on the same CPU-only Linux executor:

| Measure | 0.3 | 0.4 |
| --- | ---: | ---: |
| Wall-clock run, seconds | 45.527 | 21.095 |
| Completed tasks | 15/15 | 15/15 |
| Final assembly | Re-encode | Stream copy |

Reported host had nine available CPU threads and ~9967 MiB RAM. The single
observational comparison is not a controlled repeated benchmark; background
load may differ. No GPU inference, creative quality, energy or provider-price
benchmark was performed. Reproduce with fresh roots, identical versions of
FFmpeg, and multiple alternating baseline/candidate runs.

Strict verified evidence is bound to bytes, expected format and frame count.
Legacy evidence is re-decoded. Packet concatenation requires matching H.264
stream signatures, codec extradata, CFR timestamps and monotonic decode order.
The final output is independently validated; any incompatible input uses
the existing re-encoder. Regression tests compare decoded frame hashes against
the concatenated source frames. Cached boundary samples are an optimization,
not semantic continuity judgments.

## Hardware strategy

```bash
python -m ace --root .ace hardware
```

- CPU-only: exact storyboards, local FFmpeg editing/QC and deterministic camera
  motion on cleared stills. No external service or API fee.
- Existing Apple Silicon: test supported MPS image workflows on actual unified
  memory. A suggested 16 GB floor is not a dedicated VRAM guarantee.
- Existing NVIDIA: test quantized/offloaded still generation on ~16 GB cards;
  consider short Wan clips at ~24 GB. These are admission suggestions, not
  verified memory footprints or automatic installation.
- Keep heavy MAGI paths optional. Do not rent GPUs automatically. Use one
  modest hardware lane first; qualify quality, peak memory, latency, energy and
  cost per accepted output before increasing concurrency or buying anything.
- Prefer 1–3 second shots, approved keyframes, selective motion and selective
  refinement; generate only shots that cannot be satisfied by a cleared asset.
  Electricity, wear, storage and operator time still cost money. Generative
  inference and video quality remain hardware/model dependent.

## Rights-aware memory and draft-first workflow

```bash
python -m ace --root .ace asset-ingest asset.json
python -m ace --root .ace asset-show hero
python -m ace --root .ace asset-signature hero
python -m ace --root .ace identity-create identity.json
python -m ace --root .ace identity-show character 1
```

Asset record: id, path (relative to root), rights, source. Source assets must
belong to the operator or be authorized; ACE records declarations rather than
performing a legal review. Bank copies are content-addressed and hash checked;
IDs cannot silently be rebound. Identity records contain id, description,
references (cleared bank image IDs), and locked_attributes. These are authored
reference sets, not face recognition or learned identity embeddings.

Set a shot provider to image-motion, reference exactly one authorized still,
and choose motion from push-in, pull-out, pan-left, pan-right or hold.
This deterministic CPU effect is not a generative model. The pipeline remains
silent and does not introduce stock media or unauthorized music.

```bash
python -m ace --root .ace accept PROJECT inspect:s01 REVIEWER accept "approved take"
python -m ace --root .ace record-cost PROJECT render:s01 ATTEMPT cost.json
python -m ace --root .ace economics PROJECT
python -m ace --root .ace tournament PARENT s01 CHILD_A CHILD_B
python -m ace --root .ace master-plan DRAFT NEW_ID bindings.json 0 > master.json
python -m ace --root .ace repair-plan PROJECT NEW_ID s01 > revision.json
```

Human acceptance is hash-bound and independent of technical QC. Render cost
observations accept electricity_millicents, hardware_millicents, provider_millicents,
and basis (metered or operator-estimated); one millicent is 1/1000 of a cent.
No unit cost is claimed when observations are incomplete; these metrics do not
cover assembly, human labor or other unrecorded costs. Variant tournaments
require actual acceptance and rating evidence, matching shot duration and
direct lineage, and do not automatically select or promote models.

Master bindings specify a shot, reference ID, approved provider and pinned
workflow profile path/hash, cost_cents and optional identity id/version.
Master and repair commands create proposals: initialize and explicitly approve
the new plan before running. Pixel-critic repair hypotheses are not semantic
diagnoses. Procedural animation cannot qualify as evidence of generative model
quality. The engine does not download models, publish assets, rent compute or
automatically promote changes.

## Remaining gates

- Run pinned real-model qualification on the user's existing machine with
  licensed checkpoints and held-out reference images/clips.
- Measure power at the wall, memory peaks, warm/cold throughput, creative
  acceptance and failed attempts; repeat workloads with comparable settings.
- Add hardware-specific acceleration only after measured evidence (MPS,
  quantization, hardware encoders, optional distilled models).
- Add calibrated semantic/temporal/identity QA and licensed human-evaluated
  dataset/holdout experiments. Avoid replacing independent QC with heuristics.
