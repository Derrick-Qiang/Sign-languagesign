# SignLanguage Bridge

A research and demo system for communication between Chinese and Brazilian Deaf and hard-of-hearing users. The current shape is **web-first with two service processes**: a recognition service (8765) that loads sign-language models, and a product service (8879) that serves pages, motion generation and human review. The two sides are decoupled and talk only over loopback HTTP/WebSocket.

**Last updated: 2026-11-29.** This README describes the current code and the local machine configuration. Data, model weights, avatar bundles and run artifacts stay local and are not distributed through Git.

Languages: [English](README.md) · [中文](README.zh-CN.md)

## What changed in this revision

| Area | Change | Evidence |
|---|---|---|
| Realtime runtime | Bounded stability work: recoverable `RESYNC` state, resync/word-gating counters, stale-sentence guard so a late old sentence no longer overwrites the current caption | [Phase 1 report](docs/reports/realtime-runtime-stability-phase1-2026-11-28.md) |
| Realtime protocol | Optional `boundary_ack`: `boundary` messages may carry an increasing integer `request_id`; duplicates are not re-segmented, over-capacity requests are explicitly rejected, the old `{"type":"boundary"}` form still works | `slbridge/realtime_worker.py`, `slbridge/realtime_protocol.py` |
| SLRT segmentation | Auto-boundary on real pause (`word_pause`) and on finalized words; long input is saved as `interrupted: true` instead of being delivered as a full sentence | [SLRT draft delivery](docs/reports/realtime-slrt-draft-delivery-2026-11-29.md) |
| LLM drafts | Finalized SLRT word segments can request an asynchronous Chinese gloss draft; jobs are bound to the same utterance, word slots and connectives are validated server-side | `slbridge/gloss_draft.py`, `docs/realtime-csl.md` |
| LLM settings UI | `/communicate/llm-settings.html` edits enable switch, base URL, model, thinking mode, timeout, `max_tokens` and API key; secret is never returned, saves apply immediately when no session is active | `slbridge/config_routes.py` (`GET/PUT /v1/config/llm`) |
| Observability | `slbridge/run_manifest.py` records commit/branch/dirty, config and checkpoint SHA, runtime versions; realtime sampling traces on both browser and server with `scripts/summarize_realtime_trace.py` | `python -m slbridge.run_manifest --help` |
| CI | `.github/workflows/ci.yml` runs CPU pytest plus Node client tests with no model weights downloaded | `.github/workflows/ci.yml` |

## Capabilities at a glance

| Direction | Current implementation | Status boundary |
|---|---|---|
| Uploaded video → Chinese | CSL-Daily Uni-Sign pose-only stage 1, whole-segment inference | 198/200 on training sentences; only 7/200 on unseen sentences, so sentences outside the trained set cannot be demoed |
| Live video → incremental words + sentence-end Chinese | SLRT sliding windows emit gloss words; after a sentence boundary Uni-Sign translates the whole sentence | 197/200 on training set at sentence end; word WER 24.09%, not a final result |
| Live video → words + optional LLM draft | SLRT words per utterance, async `gloss_draft` task bound to the same segment | Draft path verified end-to-end; semantic quality not reviewed |
| Chinese → Chinese Sign Language motion | T2G planner plus fast word composition; optional full SignSparK generation | Fast composition is sub-second; full generation is GPU-serial, about 4 minutes per 4-second sentence |
| Avatar rendering | Godette v14A runtime GLB driven by motion JSON in real time | Motion and language quality not accepted; avatar recognition is not a recognition input |
| Human review | `/communicate/review.html` four-panel comparison, marking and CSV export | Read-only over frozen artifacts, produces no new recognition or evaluation conclusion |
| Meeting captions | Screen/video segmented recording, per-segment submission, caption history | LAN HTTP fixed; screen sharing needs a secure context (HTTPS or localhost) |
| Brazilian Sign Language | MediaPipe 225-dim features + 12-word RF pilot, Chinese/Portuguese gloss draft | Not deployed as a live pipeline, gloss not verified |
| CE-CSL word sequence | TFNet RGB/CTC ONNX, standalone v2/v3 API | 500-segment test corpus WER 32.80% (ONNX CUDA), not the product default |

## Architecture

```mermaid
flowchart LR
    B["Browser<br/>/communicate/ · /communicate/realtime.html<br/>/communicate/review.html · /animation/ · /generate/"]
    P["Product service 8879<br/>server.py<br/>pages · recognition gateway · motion assembly · review"]
    R["Recognition service 8765<br/>api_cli.py<br/>model manager · v1/v2/v3 API · WS"]
    U["Uni-Sign pose stage 1<br/>whole sentence SLT → Chinese"]
    S["SLRT online CSL<br/>sliding window → gloss words"]
    T["CE-CSL TFNet<br/>ONNX CTC → gloss sequence"]
    G["Motion and generation<br/>action archive · SOKE corpus · word library<br/>SignSparK · v14A GLB"]

    B -->|HTTP/WS same origin| P
    P -->|loopback HTTP/WS| R
    R --> U
    R --> S
    R --> T
    P --> G
```

### Why two processes

- **Model isolation**: the 8765 process owns GPU weights and the model lease; page reloads, static asset updates and review-page restarts never trigger a model reload.
- **Page isolation**: 8879 only orchestrates business logic and does not import model code. When the recognition service is down, text replies, motion generation and the review page still work.
- **Identity checks**: `artifacts/linux-runtime/manage.py` reads `profile.json`, verifies each process identity through `/proc/<pid>/cmdline` before starting or stopping it, and avoids killing whatever happens to hold the same port. The model process and the page process can be restarted independently.

### Page entry points

| Path | Page | Responsibility |
|---|---|---|
| `/communicate/` | `shell.html` | Product shell hosting the meeting, realtime, assist and review views |
| `/communicate/meeting.html` | Meeting captions | Video/screen segmented recording, per-segment recognition, caption history |
| `/communicate/realtime.html` | Realtime captions | Continuous recognition from camera/video/shared screen, words and sentence-end Chinese |
| `/communicate/assist.html` | Text expression | Chinese input → planning → fast composition or SignSparK generation → avatar playback |
| `/communicate/llm-settings.html` | LLM settings | Edit server-owned LLM config (enable, endpoint, model, thinking mode, timeout, `max_tokens`, API key) |
| `/communicate/review.html` | Human review | Four-panel video/3D/annotation/recognition comparison, per-item marks, CSV export |
| `/animation/` | Animation workbench | Search 100 archived motions, load one, compare original and revision |
| `/generate/` | Text generation page | Research entry for fast composition and full SignSparK generation |

`server.py` (in the local runtime directory) mounts the animation routes, text generation, word composition, communication and review routes at startup; `/communicate/` defaults to `shell.html`. The product service **never loads recognition models directly**; it reaches `127.0.0.1:8765` only through `RecognitionGateway`, and only loopback addresses are allowed.

## Quick start (local Linux)

The verified environment is Anaconda `signlanguage-bridge` (recognition + product) and `signspark` (SignSparK generation). The machine profile, model catalog and page scripts live in `artifacts/linux-runtime/`, which is local runtime state and is not version controlled.

```bash
conda activate signlanguage-bridge

python artifacts/linux-runtime/manage.py status
python artifacts/linux-runtime/manage.py restart                    # restart both, reloads models
python artifacts/linux-runtime/manage.py restart --service product # restart pages/static assets only

python scripts/pre_demo_check.py --skip-live                       # pre-demo self-check, exit 0 means pass
```

Entry point: <https://127.0.0.1:8879/communicate/> (LAN access uses the machine IP, e.g. `https://10.45.25.55:8879/communicate/`). 8765 listens on loopback only; 8879 listens on `0.0.0.0` and serves pages over TLS. Conda and avatar setup details are in [the local runtime notes](artifacts/linux-runtime/README-Conda.md).

8879 serves a certificate issued by a local CA (`artifacts/linux-runtime/tls/`, SAN includes `10.45.25.55`, `127.0.0.1`, `localhost`). **Clients must import `tls/rootCA.pem` once** to browse without warnings and to enable camera/screen capture. After an IP change, re-issue the server certificate with `python artifacts/linux-runtime/issue_tls_cert.py --ip <new-ip> --ip 127.0.0.1 --dns localhost` (the root CA is reused, so clients do not need to re-import), then restart `product`.

Front-end static assets or routes → restart `product`; model catalog, realtime config or weights → restart `recognition`. **After restarting the recognition service before a demo, run one warm-up session**: the first continuous session occasionally has its sentence-end translation rejected by the 1.5 s wait limit.

### Local machine configuration

| File | Purpose |
|---|---|
| `artifacts/linux-runtime/profile.json` | Commands, ports, conda prefixes, avatar version and SHA256 for both services |
| `artifacts/linux-runtime/recognition-catalog.json` | Model alias → local bundle directory |
| `artifacts/linux-runtime/realtime.json` | Realtime pause 0.8 s, 8 s utterance cap, input queue 32, LLM settings |
| `artifacts/linux-runtime/slrt.json` | SLRT assets, RTMPose front end, window 16 / stride 4 / vote 3 |
| `configs/animation/word-composition.linux.json` | Fast-composition word library and T2G planner |
| `configs/animation/generation.linux.json` | SignSparK source, text assets, three-stream weights and output directory |

`configs/*.example.json` are committable schema templates; the machine-specific configuration (for example `configs/model_defaults.json`) is excluded by `.gitignore`.

## Recognition pipelines

### Three Chinese paths and their selection

- **Uni-Sign pose-only stage 1 (product default)**: `csl_daily_pose_only_slt.pth`, input RTMPose WholeBody 133 keypoints (69 used: body/hands/face, x, y, confidence), output whole-sentence Chinese. The sentence model uses symmetric temporal convolutions and a bidirectional mT5 encoder and is **not a native streaming model**; the realtime page re-runs it over cached poses after a sentence boundary.
- **SLRT (realtime words)**: EMNLP 2024 dual-stream S3D, CSL-Daily 2001 classes, `window_size=16`, `stride=4`, `vote_size=3`. Emits gloss words per window; they are process evidence, not the final Chinese.
- **CE-CSL TFNet (optional)**: RGB/CTC producing a gloss sequence for a whole clip, ONNX CPU/CUDA and the v2 API. Not used by the current product profile, kept for cross-domain research and standalone API use.
- **Libras RF (pilot)**: MediaPipe 225-dim keypoints plus a 12-word random forest producing an unverified Chinese/Portuguese gloss.

The machine `recognition` command pins `csl` to `unisign_pose_stage1` and `libras` to `libras-rf`; with `SLBRIDGE_ENV=prod` the model defaults resolve to stage 1 as well, while dev/test may use stage 2.

### Realtime: incremental words and sentence-end Chinese

```mermaid
flowchart LR
    A["Browser crop JPEG frames<br/>512×512 · ≤180 KiB"] --> B["RTMPose 133 keypoints<br/>shared pose front end"]
    B --> C["SLRT window words"]
    C --> D["WebSocket incremental word events"]
    B --> E["Bounded utterance pose cache"]
    C --> E
    E -->|"pause / manual boundary / EOF"| F["Uni-Sign sentence translation"]
    F --> G["sentence events and history"]
    C --> H["Optional LLM verification"]
    G --> H
    H --> I["Separate suggestion or risk hint"]
```

- Model side: `GET /v3/realtime` for capabilities; `WS /v3/realtime` with the `csl-realtime-v1` protocol; product side `/v1/communication/realtime`.
- Word mode: with `"sentence_translation": false` SLRT owns the RTMPose front end; a realtime session starts independently of the whole-utterance model and emits `word_segment` on pause, manual boundary or natural EOF. Rest poses are counted as `idle_pose_frames` with no SLRT window; source gaps and pose interruptions clear stale context.
- Auto-boundary uses source video time. A normal pause needs motion and new words quiet for at least `pause_seconds` (default 0.8 s) plus a blank window or hands returning to rest. With finalized words already settled, blank windows totaling twice `pause_seconds` also end the segment with reason `word_pause`. Manual boundary and EOF save finalized words too.
- A segment-length overrun keeps finalized words, marks the segment `interrupted: true`, and moves the tracker into a recoverable `RESYNC` state (`resync_reason="utterance_limit"`). Recovery only happens on a pause or manual boundary — continuous motion without a pause does not auto-recover. Words stay gated while resyncing; the engine only counts them (`words_gated_inactive`).
- Single-GPU scheduling is word-first: current frame and backlog first, then completed sentence translations. At most two sentence-end jobs wait in sentence order; waiting beyond 1.5 s is an explicit rejection that keeps the realtime words, never an unbounded queue or an overwrite of the previous sentence.
- One CSL realtime session holds the model lease. When the input queue (`queue_size`, default 32 frames ≈ 1.07 s) is full, frames are evicted and counted in `input_dropped`; an accepted segment and its prefix are protected, so a later frame cannot take an already accepted boundary.
- With `ready.capabilities.boundary_ack=true`, a client may send `boundary` with an increasing integer `request_id`; the server answers with `boundary_ack` carrying that ID and status. Accepted duplicates are not re-segmented, requests beyond control-queue capacity are explicitly rejected, and the original `{"type":"boundary"}` form still works.
- Sentence-end results carry source epoch, sampled frame index, session ID, sentence number and revision, and all of them are checked so late results are rejected. Backgrounding, seeking or switching the source cancels the session.
- LLM drafts (`gloss_drafts`) need server `llm.enabled` and the controlled proxy. Only finalized segments are drafted, the job is bound to the same segment (`kind=gloss_draft`), and the original words always stay visible. The model receives recognized words and delivered Chinese only — never video, poses, practice targets or reference sentences.
- Frames are capped at 512×512, JPEG ≤180 KiB, a single message ≤256 KiB. Credentials stay server-side, the request Origin must match the page, and a session lasts at most 30 minutes.

Protocol, segmentation rules and operating notes: [realtime Chinese Sign Language](docs/realtime-csl.md) and [product usage](docs/communication-product.md).

### Sampling traces

Tick "record sampling log for next recognition" before starting, then download `sampling-browser-<session_id>.json`; a recognition service with `event_log_dir` also writes `sampling-<session_id>.jsonl`. Browser logs record sampling slots, skipped slots, JPEG size/timing, send backlog and per-frame ACKs; server logs record ingress, decode, eviction, processing, pose rejection and every SLRT window's source frames. Summarize both sides with one command:

```bash
python scripts/summarize_realtime_trace.py --browser sampling-browser-SESSION.json --server sampling-SESSION.jsonl
```

### Measured results

| Scenario | Result | Source and scope |
|---|---|---|
| CE-CSL test 500 segments, PyTorch/CUDA | Per-sentence average WER 32.4794%, corpus WER 32.8289% | Frozen vocabulary and split; WER is not classification accuracy |
| CE-CSL test 500 segments, ONNX CUDA | 32.4394% / 32.7961%, 499/500 identical word sequences | Differences kept separately; [GPU report](docs/reports/ctc-gpu-inference-2026-10-11.md) |
| Uni-Sign CSL-Daily test 1,176 segments | BLEU-4 25.55 (paper 25.61), 1,029/1,176 byte-identical to the author snapshot | Local reproduction of the upstream model, not product generalization |
| Uni-Sign cross-domain CE-CSL 500 segments | 0/500 exact sentences, BLEU-zh 7.99, chrF 9.38, character edit similarity 22.51% | Cross-domain diagnosis only; [report](docs/reports/unisign-cecsl-cross-domain-accuracy-2026-10-23.md) |
| Training-set 200 sentences (10 signers × 20), upload path | 198/200 identical, BLEU-4 89.55, P50/P95 1.37/2.03 s | Training-set fit, not generalization; [report](docs/reports/train-and-avatar-accuracy-linux-2026-11-23.md) |
| Training-set 200 sentences, realtime sentence end | 197/200, first-word P50/P95 764/1750 ms, sentence-end add-on P50 1358 ms | 28,993 frames, zero drops, zero translation rejects; private instance without polling |
| Training-set 200 sentences, realtime words | Word WER 24.09%, 48/200 exact word sequences | Word output and sentence Chinese are different metrics |
| Unseen test 200 sentences | 7/200 identical, BLEU-4 3.9 | Demos may only use trained sentences |
| Rejection signal (upload path) | Beam-score AUC 0.995/0.999; threshold −0.62 flags 87.6% of unseen errors with no false flags on correct seen sentences | Word-level near misses are not flagged; realtime path not calibrated |
| Realtime stability regression (2026-11-28) | 87 passed / 1 failed (the single failure only lacks `torch`), Node 24 passed, both before/after probes PASS | Bounded stability work, behavior preserved plus new observability; [report](docs/reports/realtime-runtime-stability-phase1-2026-11-28.md) |
| SLRT boundary + draft (2026-11-29) | 510-frame replay ×3: zero frame loss, identical words ("你们 · 好"), boundaries 0.40/0.47 s earlier; DeepSeek draft 2.29 s (synthetic words), 595 ms server-side (browser replay) | Single-session replay, not a camera or general accuracy claim; [report](docs/reports/realtime-slrt-draft-delivery-2026-11-29.md) |

## Motion and avatar pipeline

### Two generation paths

```mermaid
flowchart LR
    X["Chinese input"] --> Y["T2G planner<br/>mBART beam=4<br/>text → gloss"]
    Y --> Z["Fast composition<br/>word lookup + 6-frame transitions"]
    Y --> W["Full SignSparK generation<br/>body/hand/face three-stream diffusion"]
    Z --> M["Motion JSON"]
    W --> M
    M --> V["Godette v14A GLB<br/>Three.js realtime playback"]
```

- **Fast composition**: local word lookup, per-word concatenation and transition interpolation; missing words or known gaps block playback. Three warm requests measured about 147/104/128 ms on this machine (historical report data, not a P95).
- **Full SignSparK generation**: three streams of about 5.58 GB weights each, trained shape of 304 frames then cropped, diffusion `steps=50`, bounded GPU worker subprocess queue. Length options 4/6/8/10 s at 30 fps; measured about 240–250 s per 4-second sentence, first T2G load about 9.7 s.
- **Why it is slow and needs a GPU**: three UNet weight sets plus 50 diffusion steps on a single serial worker; the CPU only orchestrates and queues. This generator cannot share VRAM with the recognition model, hence the separate `signspark` environment and subprocess.

### Motion data and avatar

- **Action archive**: `assets/action_archive/signbridge-chrome-extension-motion-demo-20261022.zip`, immutable checksum (SHA256), 55-joint skeleton, used by `/animation/` and whole-sentence matching in the conversation page.
- **SOKE full parameter library**: `data/SOKE/full-library-20261107/`, 20,654 indexed segments, 19,877 convertible, 7,376 distinct texts, 10 signers; train/val/test 18,401/1,077/1,176. The product service wires it into **3D playback on the review page** (`/v1/review/motions/corpus/{sample_id}`); whole-library browsing in `/animation/` requires `slbridge-animation --corpus <dir>`.
- **Word library**: `external/SignSparK_Retrieval/word-library-v1/`, currently 5,916 word motion units, 1,990 labels, 133,687 input annotations (95 candidates failed for missing native LMDB clips). Label count is not usable-word count.
- **Avatar**: Godette v14A, runtime GLB `535fc9ab…`, presentation bundle verified against manifest and SHA; licensed CC BY 4.0. Assets live in `artifacts/linux-runtime/presentation-v14a/`.

### Motion quality grading

The review page grades each SOKE segment by `hand_max_step_degrees` and `mapped_step_events_over60`:

- `good`: hand max inter-frame jump ≤60° and at most 3 events >60°;
- `fair`: ≤100° and at most 15 events >60°;
- `poor`: everything else.

The 193 training segments that have motions are 8 good / 116 fair / 69 poor; the 871 candidate versions are 37 / 512 / 322. This is a motion-level grading only, not an acceptance of language, handshape semantics or naturalness.

## Human review page

Entry `/communicate/review.html` (also embedded in the product shell). Four panels:

| Panel | Artifact | Count |
|---|---|---|
| Candidate sentences | `artifacts/demo-candidates-20261126/` | 300 sentences / 910 signer versions |
| Training set | `artifacts/train-accuracy-linux-20261123/` | 200 sentences |
| Avatar | `artifacts/avatar-accuracy-linux-20261123/` | 100 segments |
| Human/avatar comparison | `artifacts/avatar-human-compare-20261124/` | 30 sentences / 60 items, extended to 523 groups / 1,124 items |

Implementation notes:

- Backend `slbridge/review_routes.py`: datasets and items, media allowlist, motion JSON, mark read/write and CSV export. Media endpoints transcode to H.264 keyed by **source file SHA256** (sources are MPEG-4 Part 2, which Chrome cannot decode directly) and cache in `artifacts/review-video-cache/` without rewriting frozen artifacts.
- SOKE 3D playback: 193/200 training items and 871/910 candidate items have a matching motion; the rest are `incomplete_frames`.
- Front end supports all/only-mismatch/reviewed/unreviewed filters, text search, per-channel agreement badges, decode scores, trilingual UI and 1x/0.75x/0.5x playback.
- Numbers on the page come from programmatic comparison of frozen artifacts, **not human semantic review**; marks are written only to the local `artifacts/review-marks/marks.json`. Decode scores are length-penalized beam log scores, not correctness probabilities. See the [review page report](docs/reports/review-page-2026-11-26.md).

## Data, models and external assets

| Directory | Content | In Git |
|---|---|---|
| `data/` | CE-CSL, CSL-Daily raw video and annotations, Libras, full SOKE library | No |
| `models/` | Uni-Sign, CE-CSL TFNet, SLRT, Spoken2Sign, old RF models and upstream sources | No |
| `artifacts/` | Indexes, splits, evaluation outputs, runtime profile, logs, transcode cache | No |
| `external/` | SignSparK source and three-stream weights, SOKE dependencies, word library, T2G models | No (managed by transfer manifest) |
| `assets/` | Action archive, Godette avatar and preview assets | Yes (small files only) |
| `configs/` | Schemas and example configuration | Yes (except machine-specific files) |

Measured on 2026-11-27: `data/` ≈ 89 GB, `models/` ≈ 46 GB, `external/` ≈ 18 GB, `artifacts/` ≈ 1.5 GB. Sources, SHA256 and transfer methods are in [external/TRANSFER.md](external/TRANSFER.md).

## Experiments and evaluation

### P-1 reproducibility experiments (2026-10-26)

`experiments/p1/` keeps the plan, run manifests, model outputs and metrics. Key results:

| Experiment | Result |
|---|---|
| E01 Pilot-50 reproduction | Three routes 50/50 successful, 100% byte-identical to the historical snapshot |
| E02 same-task translation | A (video) BLEU-4 24.8157; A2 (official pose) 25.5846; B0 (gloss join) 12.2183; A/A2 oracle ceiling 26.598 |
| E03 confidence | SLRT raw score ECE 0.3041 (not a probability); OOF Platt ECE 0.026, AUC 0.745; Uni-Sign exports no scores |
| E04 GPU performance | Warm end-to-end P50: Uni-Sign pose 277.6 ms, video 2,690.4 ms, SLRT 9,865.1 ms |
| E05 prefix/online | Uni-Sign pose 80/80 prefixes usable but adjacent rewrites 67%, no native partial; SLRT partial needs 11-frame lookahead |
| E06 rule arbitration | A2 call rate 38.1%, +0.17 BLEU, wrong-stop win rate 5.2%; LLM branch BLOCKED |

Takeaways: Uni-Sign is a whole-sentence re-estimation model, so offline latency must not be reported as realtime first-stability; SLRT scores only rank and must be calibrated per signer; fusion has potential but rule-level cascades yield little. Full evidence: [P-1 execution report](docs/experiments/P-1/P1_EXECUTION_REPORT.md) and [project-level index](docs/reports/p1-experiments-2026-10-26.md).

### Competition demo baseline (2026-11-24/25)

- Pick demo sentences from the candidate list: of 300 sentences × 910 signer versions, 294 sentences have all versions identical (99.3% at version level).
- Demos may only use trained sentences; unseen sentences are 7/200.
- Raising the continuous-session queue from 16 to 32 kept 6/6 sessions alive and 79/80 sentences identical to single-shot; the status-query deadlock was fixed.
- Camera, unfamiliar signers and on-site network remain the biggest unknowns; camera permission is available on `localhost` only.
- Rehearsal and freeze points: [competition demo optimization plan](docs/竞赛演示优化_执行计划_2026-11-24.md).

## Repository layout

```text
slbridge/                  core package
  api*.py                  FastAPI, model lifecycle, v1/v2/v3 contracts
  realtime_*.py            WebSocket realtime session, engine, protocol, segment, worker, trace, review
  communication*.py        product pages, gateway, demo catalog, realtime bridge
  config_routes.py         server-owned LLM settings (GET/PUT /v1/config/llm)
  gloss_draft.py           async LLM draft jobs for finalized word segments
  run_manifest.py          run version manifest collection and CLI
  review_routes.py         review page backend
  uni_sign*.py             Uni-Sign adapter, pose preprocessing, RGB/pose front ends
  slrt/                    SLRT dual-stream S3D model and CLI
  animation/               motion registry, SOKE corpus, word composition, SignSparK, presentation, web sources
  desktop*.py              PySide6 desktop (optional, not the current main entry)
configs/                   model/realtime/animation config and examples
tests/                     pytest and Node front-end tests (186 files, 46 .test.mjs)
scripts/                   evaluation, probes, self-checks, animation and realtime tools
experiments/p1/            P-1 experiment infrastructure, run records, evaluators
docs/                      design, integration, pitfall notes, reports and experiment index
assets/                    action archive, Godette avatar and previews
app/                       legacy desktop wrappers and historical collection/training scripts
.github/workflows/ci.yml   CPU-only CI gate
```

## Testing

```bash
# Backend and API (CPU-safe, modules with missing optional deps are skipped)
pytest -q
pytest -k test_review_routes

# Front end (Node 18+)
node --test tests/*.test.mjs
```

- `pytest` is configured with `testpaths=["tests"]` and `pythonpath=["."]`.
- Real-model/video tests are mostly opt-in: GPU reproduction only runs with `SLBRIDGE_RGB_POSE_GPU=1`; missing `torch`/`cv2`/`rtmlib` or real videos cause `importorskip`/`skip`.
- Recognition service on a non-loopback address needs `SLBRIDGE_API_TOKEN`; `SLBRIDGE_ENV` controls model default resolution.
- Front-end tests declare ESM through `slbridge/animation/web/package.json`, so Node imports `.js` directly.
- CI (`.github/workflows/ci.yml`) installs numpy/pillow/fastapi/httpx/pytest/opencv-headless, runs realtime pytest plus the Node client tests, and downloads no model weights.

Realtime-specific regression used for the 2026-11-28/29 work:

```bash
python -m pytest tests/test_realtime_resync.py tests/test_realtime_segment.py \
  tests/test_realtime_engine.py tests/test_run_manifest.py tests/test_realtime_worker.py \
  tests/test_realtime_protocol.py tests/test_realtime_service.py tests/test_realtime_routes.py \
  tests/test_realtime_latency.py -q
node --test tests/realtime_client.test.mjs
python scripts/experiment_stability_before_after.py
node scripts/experiment_client_stale_before_after.mjs
python -m slbridge.run_manifest --out run_manifest.json --device cpu
```

## Known limitations and compliance boundaries

- **No generalization to unseen sentences**: 198/200 on the training set, but only 7/200 on unseen test sentences. Demo scripts must stay inside trained sentences.
- **Avatar motion not accepted**: in 100 cross-domain recognition items, all 89 upload attempts under the 15 s cap produced fluent but unrelated Chinese (0 matched), and 92/100 realtime items produced nothing because the pause gate never fired. In 30 same-source comparisons humans scored 29/30 and the avatar 3/30. The root cause is hand keypoint coordinates and arm/body trajectories; fixing finger geometry or scaling the hand alone does not solve it. Do not feed avatar frames into the recognition path as motion validation.
- **Thin margin in continuous realtime sessions**: the 32-frame queue relieved overload, but sentence-end translation still runs inside the capture thread (P50 ≈296 ms, max ≈612 ms), and the first sentence after restart or concurrent polling can still hit a rejection.
- **Camera and screen sharing**: require a secure context. 8879 serves HTTPS with a local CA, so after importing `tls/rootCA.pem` clients can use `getUserMedia`/`getDisplayMedia` on the LAN; ignoring the warning without importing the CA still leaves the browser in a non-secure context where the camera is unavailable. SSH local forwarding to `localhost` also works.
- **Desktop and punctuation**: Libras Chinese/Portuguese gloss and CE-CSL cross-language sentence translation have not passed human semantic review; the page's "confirm" only means the user checked it, not a semantic correctness probability.
- **Licensing**: Uni-Sign weights are CC BY-NC 4.0 (non-commercial), and the pinned upstream commit has no LICENSE file; SOKE data is CC BY-NC-ND 4.0; Godette avatar is CC BY 4.0; Spoken2Sign carries an MPG licensing statement. Public availability does not mean commercial use is authorized.
- **Engineering availability is not acceptance**: a playable page, a 200 response or a clean log cannot replace acceptance of recognition accuracy, language semantics, handshape, clipping or naturalness.

When you hit a new pitfall, add trigger conditions, evidence, avoidance and date to the [project pitfall notes](docs/agents/model-evaluation-pitfalls.md), and label it "fixed", "to verify" or "acceptance failed".

## Optional modules and historical capabilities

These remain available but are not on the current web demo path:

- **PySide6 desktop and keypoint workbench**: `slbridge-desktop`, `slbridge-keypoints`; see [video and camera captions](docs/视频摄像头与字幕_使用说明_2026-10-09.md) and [keypoint workbench](docs/keypoint-workbench-usage.md).
- **CE-CSL / Uni-Sign / SLRT standalone CLIs**: `slbridge-cecsl`, `slbridge-api`, `slbridge-slrt`; see [CE-CSL integration](docs/CE-CSL_TFNet_ONNX接入与验证_2026-10-09.md), [Uni-Sign integration](docs/uni-sign-integration.md), [SLRT integration](docs/slrt-integration.md).
- **Model API and ONNX**: unified model manager, v1 classification, v2 word sequence, v3 multilingual routing; see [API/ONNX usage](docs/模型运行API与ONNX_使用说明_2026-10-09.md).
- **Libras RGB pilot**: 12 classes / 360 videos, accuracy 63.9%, macro-F1 0.603; see [training and validation](docs/巴西手语训练与验证_2026-10-09.md).
- **Legacy desktop prototype and collection/training scripts**: kept under `app/`; use the `slbridge` CLI for training.

## Documentation map

- Collaboration rules and priorities: [AGENTS.md](AGENTS.md)
- Full document index: [docs/README.md](docs/README.md)
- Pitfalls and evaluation boundaries (read before changing models or evaluation): [docs/agents/model-evaluation-pitfalls.md](docs/agents/model-evaluation-pitfalls.md)
- Product and realtime: [communication-product.md](docs/communication-product.md) · [realtime-csl.md](docs/realtime-csl.md)
- Motion and avatar: [csl-animation-workspace.md](docs/csl-animation-workspace.md) · [animation status](docs/reports/animation-consolidated-status-2026-11-08.md) · [v14A Linux deployment](docs/reports/godette-v14a-linux-deployment-2026-11-20.md)
- Latest measurements: [training set and avatar evaluation](docs/reports/train-and-avatar-accuracy-linux-2026-11-23.md) · [review page](docs/reports/review-page-2026-11-26.md) · [meeting caption LAN fix](docs/reports/meeting-lan-subtitles-2026-11-20.md)
- Latest realtime reports: [runtime stability phase 1](docs/reports/realtime-runtime-stability-phase1-2026-11-28.md) · [SLRT draft delivery](docs/reports/realtime-slrt-draft-delivery-2026-11-29.md) · [recognition experiments](docs/reports/realtime-recognition-experiments-2026-11-28.md)
- Experiments: [P-1 execution report](docs/experiments/P-1/P1_EXECUTION_REPORT.md) · [project-level experiment index](docs/reports/p1-experiments-2026-10-26.md)
- Core design (historical baseline): [core framework design](docs/核心框架设计_2026-10-09.md) · [core acceptance](docs/reports/core-implementation-2026-10-09.md)