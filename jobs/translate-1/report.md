# Forum translation implementation

| Branch | Base | Commit |
| --- | --- | --- |
| `forum-translate-server` | local `origin/main` at `059a7f247388891854f61b783c7c8758d8718823` | `390fd54e1a852bf2aff419b9ecfa5e105f0be096` |
| `forum-translate-web` | `forum-translate-server` | `86499fa394bc4e51c05642c86ef4cfbb6b60b412` |

Both refs are in `/tmp/kbtu-forum-translate.47fFJq/forum-translate.bundle`. The shared Git metadata is read-only in this workspace, so the commits were made with separate Git metadata under `/tmp`. Git verified the bundle and both branch refs. The workspace contains both sets of changes.

The server registers the translation route only with `ENABLE_TRANSLATE=1`. It batches the visible post and up to 20 public comments in at most 6,000 characters. It reserves 30 misses per reader in a rolling day and 400 globally per UTC day. Authors on an earlier policy restrict the outgoing batch to Munito EU. The model receives only text with public thread keys. SQLite triggers discard translations on edits and removals, including Telegram mirror changes and account erasure. The write after the model call checks current visibility and source text again. Migration 363 is the next free number on the locally tracked main.

The web uses the existing shared Forum post component and its thread. Translate swaps words to the UI language, and Show original restores them. Threads display translated comments that were loaded at the tap and still have the same source text. Snapshot cases cover the feed and thread at 375 and 320 pixels. Server tests cover both limits, free cache hits, batch size, provider routing, prompt contents, removal and a hide during translation.

## Open

- GitHub DNS and the GitHub web lookup were unavailable. The merge state of policy PR #1468 and current remote `main` could not be verified. Keep `ENABLE_TRANSLATE` off until the policy merge and release approval.
- Push the server branch after verifying #1468 and migration numbering. Open the server PR against `main` with `hold`. Push the web branch on top and open its PR against the server branch with `hold`. CI has not started.
- Run `snapshots.yml` on `forum-translate-web`, inspect both themes at 375 and 320 pixels, and commit the intended new pictures before the final CI run. Snapshot baselines are pending. The Svelte MCP endpoint could not be resolved here, so its autofixer is pending.
- The anonymity and personal-data review is pending before release.

No local tests, type checks or builds ran. Schema generation completed, and both diffs passed Git whitespace checks.
