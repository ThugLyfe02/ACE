# ACE local generation strategy, 2026-12-29

The primary objective is excellent quality per dollar rather than declaring a
single model universally superior. ACE keeps model selection and paid execution
explicit. The following six upstream projects are complementary.

| Repository | Role | License / tradeoff |
| --- | --- | --- |
| [ComfyUI](https://github.com/Comfy-Org/ComfyUI) | Local graph engine, API, quantized/offloaded workflows | GPL-3.0 code; individual model/custom node terms separate. Launch an isolated offline worker. |
| [LightX2V](https://github.com/ModelTC/LightX2V) | Few-step inference, quantization, offloading | Apache-2.0 framework; weights separate. Its 50x claim applies to a specific 4-NFE Wan2.2 variant and RTX 5090 baseline, not ACE. |
| [Wan2.2](https://github.com/Wan-Video/Wan2.2) | Local T2V/I2V; TI2V-5B is an initial target | [5B weights](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B) Apache 2.0; upstream documents a 24GB GPU route at 720p. |
| [Z-Image](https://github.com/Tongyi-MAI/Z-Image) | Image-first production; Turbo is a 6B distilled model | [Turbo weights](https://huggingface.co/Tongyi-MAI/Z-Image-Turbo) Apache 2.0; upstream reports eight model evaluations and 16 GB consumer GPU fit. |
| [LTX-2](https://github.com/Lightricks/LTX-2) | Premium distilled / refinement video workflows | Code and weights have separate terms; read LICENSE and LICENSE-2 for the exact version and intended use. Native audio is deliberately stripped by ACE. |
| [VBench](https://github.com/Vchitect/VBench) | Independent quality evaluation | Apache-2.0 code; model/checkpoint terms separate. ACE invokes supported custom-input VBench v1 dimensions, not the entire VBench-2 suite. |

Qwen-Image-2.1 was investigated but excluded as the default because the September
2026 upstream LICENSE is research-specific. No upstream code or weights were copied
into ACE. The adapter protocol is independent. These are upstream claims, not
ACE benchmarks or comparative proof against MAGI. MAGI remains an opt-in lane.

## Local worker setup

Use already-owned hardware where feasible. The model licenses permit different
uses: review every checkpoint, LoRA, workflow node, runtime and intended purpose.
Never assume a code license applies to weights. No downloads or external APIs
are triggered by ACE. Local inference has no hosted per-call API fees when the
worker is actually offline, but hardware, electricity, time, storage and upkeep
still cost money. Optional profiling: `python -m ace cost 400 90 25` estimates
0.25 cents of electricity assuming 400 W for 90 seconds and $0.25/kWh, excluding
hardware cost. This is hypothetical.

### ComfyUI: Wan, LTX and Z-Image

1. Install a pinned ComfyUI checkout and the licensed model files from official
   sources. Start an isolated worker with `--listen 127.0.0.1 --offline`. Disable
   network egress at the OS/container level, not just the application's setting.
   Do not expose an unauthenticated worker to a LAN or internet. Do not install
   arbitrary custom nodes. Model files and nodes are part of the trusted runtime.
2. Load and test the upstream model-specific workflow using ComfyUI:
   [Wan](https://docs.comfy.org/tutorials/video/wan/wan2_2),
   [Z-Image Turbo](https://docs.comfy.org/tutorials/image/z-image/z-image-turbo),
   or [LTX](https://github.com/Lightricks/LTX-2). Export the API JSON graph, not the UI-layout JSON.
3. In the ACE root, create a profile JSON with the following fields:
   provider (comfy-wan, comfy-ltx or comfy-zimage), runtime_revision (pinned checkout),
   weights (filename to SHA256 map), workflow (the API graph object), bindings
   (prompt and seed as [node id,input field], optional reference), output
   (node id and images/gifs/videos field), native (width,height and for video fps,frames),
   license_review (operator's record), offline_attested=true.
   Output node must return one file of the expected media kind. ACE pins the entire
   profile file and changes only declared scalar inputs; workflow shape, runtime and
   model weights are operator assertions for ComfyUI, not a remote attestation.
   For video the graph must be configured to produce enough native frames; ACE
   normalizes and trims but never pads a short take. Use supported still references only.
4. Put the profile under the ACE root; hash its exact bytes with sha256sum. On a
   shot set provider and profile={path,sha256}. Use cost_cents=0 only for zero
   estimated API charges; this does not waive operator approval. Enable
   `ACE_OFFLINE_WORKER=1` and optionally `ACE_COMFY_URL=http://127.0.0.1:8188`.
   Initialize, approve the plan digest and run as before.
5. Image job: write a plan containing id, provider=comfy-zimage, prompt, seed,
   profile={path,sha256}, width,height and optional reference={path,sha256,rights}.
   Run `python -m ace image-plan plan.json`, then supply its digest to
   `python -m ace image-run plan.json DIGEST`. Output is an actual decoded PNG,
   digest and receipt, pending review. A reviewed image can be registered in a
   subsequent project's asset manifest, with accurate rights provenance.

### LightX2V

Use a pinned checkout and provision its environment and model from upstream's
[Wan inference guide](https://github.com/ModelTC/LightX2V/tree/main/scripts/wan).
ACE invokes the documented CLI, not the asynchronous server endpoint. Set
ACE_ENABLE_LIGHTX2V=1 and ACE_LIGHTX2V_REPO. A lightx2v-wan profile has revision,
model_path, config, config_sha256, weights (relative paths mapped to SHA256),
model_cls, task (t2v/i2v), native dimensions/fps/frames, license_review.
All paths are within the ACE root. The config and declared weight files are
verified before submission; checkpoint references inside the config are trusted
operator configuration. Use an isolated environment with network denied.
Current CLI arguments follow upstream Wan examples; GPU execution is unverified.

### Quality, campaign and semantic review

`ace direct brief.json` deterministically segments an authored brief into exact
frame ranges (no LLM). `ace campaign spec.json variants.json MAX_CENTS` builds
individually approved child variants: each variant supplies id, look, camera, seed.
It changes the plan; creative difference on actual generative media still needs
model execution and evaluation. `ace frontier candidates.json QUALITY_BP COST_CENTS`
returns nondominated operator-qualified candidates across quality, cost and latency;
it excludes animatics and insufficient evidence, and never promotes a model.
Qualify quality on a fixed held-out corpus and actual human ratings before using
this advisory selection. `ace semantic PROJECT SHOT REVISION subject_consistency
motion_smoothness` invokes a pinned local VBench checkout specified by
ACE_VBENCH_REPO, with ACE_ENABLE_VBENCH=1. Provision checkpoints and GPU first.
It hashes the report and ties scores to one verified take. VBench data is not
ground truth, and its semantic dimensions are not a full multimodal critic.

## Reliability

The Comfy client only permits numeric loopback addresses, uses no system proxy
and rejects redirects. It submits exactly once, polls its own receipt and
selects only the declared output node. Timeouts and unknown receipts are terminal
for local/remote generative render tasks even at zero estimated cost; reconcile
the worker before a newly approved retry. It does not globally interrupt workers.
The existing budget and immutable approval model continues to apply. Image job
directories are created exclusively to prevent blind resubmission.

Tests use actual decoded local media with a controlled worker response; they do
not claim production model validation. There is no GPU in CI, no downloaded
weights, no paid requests, and no quality claim across models. The initial
production lane remains the offline animatic. Native video audio is removed;
ACE does not add background music or fetch protected media.
