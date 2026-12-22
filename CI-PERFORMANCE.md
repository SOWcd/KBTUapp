# CI time reduction

Complete in `/home/w-codex/SOWcd/KBTUapp-cifast`, branch `cifast`, based on cached commit `f38f79fc`.
Nothing was pushed or merged. The orchestrator owns shipping; the OSV job is unchanged (#1161).

## Where the time goes

GitHub's connector is disconnected and `gh run list` cannot reach api.github.com, so current job timings and an
observed before/after duration are unavailable. These findings come from the workflow, Playwright config, specs,
fixture and QA seed code; they are not a measured ranking of today's jobs.

- E2E setup repeats substantial CPU work before every test: `qa.py` encodes 22 album photos and eight Gallery
  photos. Snapshot projects also request nine club logos. Each `media.store` writes two WebPs at method 6 and a
  JPEG: 90 image encodes per ordinary seed, 117 per seed with clubs. The pictures are identical between tests.
- Snapshots are the workflow's documented historical bottleneck (12 minutes before sharding). Both themes,
  accessibility and review pictures share four shards. The specs often capture several screens or animation frames
  per test; those pictures and checks remain.
- Server tests occupy two shards. Their schema and route analysis already have process-level caches, so more
  shards reduce work per runner without another fixture shortcut.
- The build already runs alongside E2E installation and is shared as an artifact. That overlap remains. Uploading
  compressed image assets with ZIP's default compression adds CPU work at the artifact handoff and for review shots.

## Changes

| Part | Change |
| --- | --- |
| `server/tools/qa.py` | Optional temporary seed-image cache. Cache misses use the existing encoder; hits copy its exact three outputs and metadata. All database rows are seeded afresh. User uploads and supplied posters are uncached. |
| `web/e2e/fixtures.ts` | One unique cache directory per Playwright worker, removed on teardown. Each test retains its own server, database and independent media copies; no shared mutable test data or hard links. |
| `.github/workflows/ci.yml` | Server shards 2 to 4; snapshot/a11y shards 4 to 6. Complete shard ranges cover the same suites. Disable ZIP recompression for `dist`, `assistant-forum-*` and `ux-*`. |
| `server/tests/test_qa_media_cache.py` | CI regression coverage for byte/metadata equivalence, one encoding per key, file mutation/deletion isolation, uncached behavior and recovery after an interrupted encode. |
| `web/e2e/README.md` | Document cache lifetime and isolation; correct the CI project/shard description. |
| `CI-PERFORMANCE.md` | This report. |

Expected effect: after a worker's first seed, later seeds avoid those 90/117 encodes. With runners available, each
server shard has roughly half as many tests and each snapshot shard roughly two-thirds as many as before. These
ratios describe work allocation, not promised wall-clock savings. Four extra matrix jobs add installation overhead
and require runner capacity; CI must establish the resulting end-to-end time.

## Coverage and deletions

No files, specs, assertions, screenshots, projects, checks or artifacts were deleted. Existing E2E specs and
`playwright.config.ts` are unchanged: four workers, one CI retry, timeouts, real-time measurement windows,
screenshot tolerances and browser/theme coverage all remain. The required `ci` aggregate still gates every job.
Removed work consists of repeated seed-image encoding after the first use and redundant artifact compression.

## Validation

No local tests, builds, dependency installs or browser sessions were run. Static review covers workflow YAML,
complete/disjoint shard ranges, unchanged job gates and commands, Python/TypeScript syntax, English additions and
`git diff --check`. The new regression file and all existing suites are left for CI. No measured speedup or passing
CI result is claimed.
