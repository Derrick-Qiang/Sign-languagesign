# 部署入口与双语应用迁移 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 完成已批准的 B/C 两批迁移，保持现有页面、识别功能和局域网访问。

**Architecture:** 产品应用工厂进入 slbridge/product，Linux 进程工具进入 scripts/runtime，旧脚本转发。双语手写源码进入 prototypes/learning，八章构建输入迁入 sources，生成物进入 artifacts/learning-preview；现有 URL 和旧启动入口兼容。

**Tech Stack:** Python 3.12、FastAPI/Uvicorn、原生 JS/CSS、pytest、Node tests。

**Spec:** docs/superpowers/specs/2026-12-02-project-structure-design.md（本次只实施 B/C）。

## Global Constraints

- 不覆盖既有用户改动；保留公开 URL、模型协议、7 个现有 console scripts、loopback 识别边界。
- 不移动 models/external/课程视频/本机解释器/冻结实验，不改推理配置和权重。
- 唯一业务实现纳入版本化目录；旧脚本成为兼容入口，不维护两份实现。
- 新页面和服务验证完成前，不撤掉现有 8878 服务；保留 8880/8881 局域网入口和原证书。
- Linux manager 保持 Linux 限制；不在 Mac 伪装启动 Linux 配置。
- 本次保留未提交状态，不将混合用户工作自动 commit/push。

## Review Focus

- 从仓库外 cwd 运行新旧入口，应使用明确项目根，而非误读 cwd。
- 新生成目录为空时可构建完整页面资源，不依赖旧发布目录中的遗漏文件。
- 旧 Libras worker/candidate 路径与协议保持可用，进程退出时释放。
- 新产品应用装配不会泄露本机密钥或加载不存在的 Linux 默认模型。
- HTTPS 反代后的 WebSocket Origin 与同源校验保持可用。

### Task 1: 产品装配器与 Linux 管理入口

**Files:** Create slbridge/product/{__init__,app,cli}.py; scripts/runtime/manage_linux.py; tests/test_product_entrypoints.py. Modify artifacts/linux-runtime/{server,manage}.py to wrappers. Add usage README in new code directories.

**Interfaces:** Preserve build_app(recognition_url=None, ffmpeg=None, presentation=None, review_artifacts_root=None, review_marks_path=None, review_video_cache_dir=None, corpus_root=None, generation_config=None, composition_config=None), add optional explicit project_root. New CLI main(argv=None); manager main(argv=None, runtime_dir=None) defaults to artifacts/linux-runtime.

- [x] Write failing tests: new app factory routes with optional model services disabled; CLI --help outside repository; old/new build_app compatibility; manager default path and non-Linux refusal before mutation.
- [x] Run focused test to establish RED.
- [x] Extract implementation without changing default routing or API behavior; retain old scripts' parameters/compatibility; no hardcoded secrets.
- [x] Run focused tests and existing communication/review/generation/composition tests relevant to extraction; write report to task-1-report.md.
- [x] Independent review; fix important issues before completion.

### Task 2: 双语学习源码与输出目录分离

**Files:** Create prototypes/learning/{paths,prepare,serve,libras_live}.py, frontend/, sources/csl-eight-chapters/, README.md and HANDOFF.md. Generated artifacts/learning-preview/. Modify old preview prepare/serve/libras entrypoints to wrappers, update narrow test imports and add tests/test_learning_layout.py. Preserve or redirect old static paths without duplicating maintained sources.

**Interfaces:** LearningPaths explicit project root, source/input/output paths; prepare main(argv=None) supporting --project-root and --output-dir; serve create_app(paths, optional inference factory where needed for unit tests), main(argv=None) supporting --host/--port/--output-dir and optional TLS pair. Libras make_libras_live_router retains old call compatibility plus explicit paths; baseline/candidate behavior unchanged.

- [x] Write failing tests for new layout, explicit output and assets, old entry --help outside cwd, server resource routes with test inference, Libras explicit repo/model/python paths.
- [x] Run focused test to establish RED.
- [x] Move only hand-maintained source and eight-chapter inputs; add explicit resource paths, deterministic output build and generation source manifest. Keep old runtime serving during preparation.
- [x] Build into clean artifacts/learning-preview; compare course counts and generated payloads with baseline; preserve baseline modules and optional candidate selection.
- [x] Run relevant Python and Node tests; write task-2-report.md, independently review and fix important findings.

### Task 3: 切换、局域网验证与导航

**Files:** scripts/runtime/lan_proxy.py (versioned CLI replacing temporary relay if appropriate); PROJECT_STRUCTURE.md; docs/README.md; application handoff; docs/reports/project-structure-bc-2026-12-02.md. Update migration CSV/spec statuses only for completed B/C.

**Interfaces:** Keep local 127.0.0.1:8878 and LAN HTTP 8880/HTTPS 8881, same TLS certificate and wss Origin behavior. Proxy parameters explicitly configure upstream, bind and TLS; no private key committed.

- [x] Start new service on temporary port, verify static resources and both actual model status routes; replay known local inputs through CSL/Libras at unchanged protocol.
- [x] Verify old/new entrypoint compatibility and install-package product resources.
- [x] Switch only after healthy warmup; preserve rollback command and original files snapshot; use process identity checks before stopping owned old PID.
- [x] Verify LAN page, critical module/WASM/GLB paths, HTTP/HTTPS API and WS/WSS handshake/session; no external device claim without independent device test.
- [x] Update directory navigation and migration records, report tests/limits and final service URLs; broad independent review.

## Execution rulings

User approved design and execution on 2026-12-02. Continue without a second plan approval: the plan concretizes that authorization. Reuse active checkout because required assets and untracked application source are absent from a fresh worktree; work on codex/project-structure-bc. Tasks 1/2 are implemented sequentially with independent reviews; read-only verification may run alongside. Preserve uncommitted changes; no commits required.
