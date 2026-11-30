# Reference migration plan

The user supplied the complete `Hyper-Science-Workbench-handoff-c7bc583.zip` on **2026-11-28** and requested that the final public repository match it exactly. This replaces the previous S08–S21 reconstruction plan. S01–S07 remain historical completed work.

Project start: **November 26**. Revised target and hard deadline: **December 2**, seven calendar days inclusive. Dates use **America/Los_Angeles**. Three daily development sessions start at **10:15, 15:15 and 20:15**, targeting verified pushes and reports by **12:15, 17:15 and 22:15**. The first migration slice is an additional authorized Nov 28 session, subject to the same maximum of **three actual commits per calendar day**. No empty commits, fabricated development activity, author identities or backdated timestamps.

The reference has **236 files** under `Hyper-Science-Workbench/`. ZIP SHA256: `c3c7ac278bccb490be1c111ac871f30936c388d692da2cb827ec7805403ced58`. Modules are integrated in dependency order and copied without source edits. A commit records real integration/validation of existing code, not a claim that the code was newly authored here. Reference prose and historical test counts remain reference content; only checks actually run here count as new validation.

## Scheduled increments

| Slice | Date | Start | Reference files | Integration scope |
| --- | --- | --- | --- | --- |
| M01 | 2026-11-28 | ad_hoc | 25 | 验证规则、授权与持久任务基础 |
| M02 | 2026-11-29 | 10:15 | 31 | 数据结构、来源依据与基础判断 |
| M03 | 2026-11-29 | 15:15 | 19 | 检索连接、边界与研究选择 |
| M04 | 2026-11-29 | 20:15 | 7 | 机制记录、召回与验证方案结构 |
| M05 | 2026-11-30 | 10:15 | 14 | 探索引擎与研究存储 |
| M06 | 2026-11-30 | 15:15 | 29 | 完整后端 API 与原版测试 |
| M07 | 2026-11-30 | 20:15 | 29 | 前端依赖、通用组件与样式 |
| M08 | 2026-12-01 | 10:15 | 17 | 材料、结构和证据页面 |
| M09 | 2026-12-01 | 15:15 | 17 | 候选、验证和历史页面 |
| M10 | 2026-12-01 | 20:15 | 3 | 网页入口与完整交互联调 |
| M11 | 2026-12-02 | 10:15 | 18 | 原版研究规划、示例与变更资料 |
| M12 | 2026-12-02 | 15:15 | 21 | 学生交接资料及原始案例工具 |
| M13 | 2026-12-02 | 20:15 | 6 | 正式切换、清理旧实现与逐文件验收 |

M05 includes the API factory and two shared test modules originally assigned to M06: the selected exploration/recall tests import those modules. This dependency adjustment preserves all source bytes, the total 236-file allocation and the completion date. M06 still integrates the server entry point and completes full backend validation.

The per-file allocation is recorded locally with the immutable reference manifest. The slices cover every reference file exactly once. Actual commit times follow completed checks; stored schedule times are not a guarantee of platform execution. Preserve evidence of delays and recover dependencies without exceeding the daily cap. Do not extend the Dec 2 deadline without a new user decision.

## Verification and final parity

- M01 runs the supplied `verification` and `prototype` suites and actual CLI operations. The existing application remains usable while modules are integrated.
- M02–M05 check import/dependency closure and meaningful domain operations in a separate environment pinned to `app/requirements-lock.txt`. Optional components remain explicitly identified; no paid model requests are implied.
- M06 runs the complete available reference backend suite and real local API checks. Do not inherit the source README's historical 208/210 test counts.
- M07–M09 install the exact frontend lockfile and check available TypeScript/component dependencies. The full browser entry point arrives in M10; do not describe a partial source tree as a built website.
- M10 builds/lints the complete frontend and exercises actual browser workflows, including saved frames, historical navigation and independent exports where supported without external credentials.
- M11–M12 integrate the reference's original research materials and student handoff. Preserve their bytes and distinguish them from newly generated results.
- M13 replaces the six root files, removes tracked legacy-only files, then verifies **the complete Git path set and every Git blob SHA256** against the archive. There must be 236 target files, no missing or differing files and no tracked extras. `.git` metadata and local ignored runtime/reference/report files are outside this published-tree comparison.
- Run startup and applicable tests/build from a fresh extraction of the final Git archive. Source equality does not by itself prove runtime compatibility. Report any observed limitation accurately; do not silently alter the reference while claiming exact parity.

The current intermediate README, reconstruction docs, `hyperscience/`, `frontend/`, old tests/checker and other legacy-only paths will be removed from the final tracked tree. Their Git history and prior source archives are retained. Runtime databases and credentials are never copied into the release. Local pre-commit checks, byte-preservation attributes, reference manifest and parity checker live outside the final tracked tree so that they do not create extra published files.

Each commit still needs a standalone Chinese report: actual link/time, what was integrated, validation, remaining scope, next step, and one or two concepts useful for the user's master's admissions interview. Do not equate a delivered lesson with demonstrated understanding. Save actual source/report/lesson artifacts in the user's Obsidian vault, and keep personal learning information out of the public repository.

Fetch and inspect remote history before every commit. Use the local daily-budget guard, never amend or force-push to fabricate progress. Stop the automation when exact-source delivery and required checks are complete. If the deadline passes with unfinished work, stop new commits and report the remaining scope rather than claiming completion.
