# Working on Shopping OCR

## Start here

- Check the Git root, branch, remotes, status and diff before editing. This
  project owns its own repository, even inside another workspace. Keep changes
  inside this checkout. Ask for explicit approval for each commit, push or
  publication separately.
- Write project material in English. Preserve localized strings, examples of
  handwriting and product names. Keep the English and German UI in sync.
- Use the [roadmap](docs/roadmap.md) to identify the work package, prerequisites
  and evidence required for completion. Track progress there.

## Read by task

- **Setup, card, review or recovery** — follow the [product specification](docs/specification.md).
- **Uploads, permissions, draft lifetime, HA actions or packaging** — check the
  [architecture](docs/architecture.md) and verify version-sensitive interfaces
  against the target Home Assistant release.
- **Recognition, prompts, matching or import mapping** — use the
  [AI contract](docs/ai-contract.md). Keep semantic interpretation in the AI
  task and control of writes in the integration. Preserve the add-only path
  when matching is off.

## Verify changes

- Use synthetic fixtures and a disposable local Home Assistant for development.
  Keep real photos, shopping data, entity IDs, credentials, sessions and private
  configuration out of the repository, logs, examples and reports.
- Keep live access in the authorized private workspace. Require specific
  approval before deployments, live AI requests, list writes, cleanup or
  device actions. Explain the affected data or target and how to undo changes.
- Run the project's pinned checks first when available. For card changes,
  use fresh Chromium and Firefox contexts at phone and desktop sizes. Check
  focus, overflow, computed styles, themes and browser errors. Keep temporary
  screenshots outside Git.
- Test that preview, cancellation and expired drafts cannot write. Exercise
  partial failures and repeat taps when changing import behavior.
- Review the diff, including untracked files. Update the relevant document
  when behavior changes. Separate local results, live evidence and untested
  assumptions in the handoff.
