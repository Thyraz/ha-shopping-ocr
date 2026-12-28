# Local development

The test environment boots Home Assistant Core 2026.12.2 on CPython 3.14.11.
The [lockfile](../uv.lock) also pins the matching frontend and optional
platform dependencies that Core imports for the UI. Use a fresh checkout and
run commands from the repository root.

## Set up

Install [uv](https://docs.astral.sh/uv/) and a C/C++ build toolchain. Some
platforms build the speech libraries from source. The first sync downloads the
Python interpreter and packages. No Home Assistant account is needed.

```sh
uv sync --locked
uv run --locked python -m pytest -q
uv run --locked ruff check custom_components scripts tests
uv run --locked ruff format --check custom_components scripts tests
```

After sync, add `--offline` to `uv run` to prevent package downloads. The tests
disable network sockets with pytest-socket and allow Unix sockets for asyncio.
The photo, scan and import tests allow connections to `127.0.0.1` for an ephemeral HTTP
test server. Core's normal listener stays disabled. Each test starts Core
with a fresh temporary configuration and stops it even if the test fails.

## Build and test the dashboard card

Use Node.js 24 and npm. The frontend lockfile pins TypeScript, Lit, esbuild,
Playwright and Prettier. Install the two Playwright browsers once per version.

```sh
cd frontend
npm ci
npx playwright install chromium firefox
npm run format:check
npm test
npm run test:ha
cd ..
```

`npm test` type-checks and bundles the card, then runs the browser tests.
For a development build alone run `npm run build` inside `frontend/`.
The generated `custom_components/shopping_ocr/www/shopping-ocr-card.js`
is ignored in Git. Build it before trying the dashboard. Reload the page
after a rebuild so HA loads the new module.

Run `npm run test:ha` with the Python environment already synced and the
manual demo stopped. It needs loopback port 18123. The [installation test](../tests/e2e.py)
checks the release ZIP with the pinned Marketplace validators, extracts it
into a temporary configuration and uses two Core processes with the
[dashboard browser test](../frontend/tests/dashboard.mjs). It uses disposable
credentials and local test providers. The first boot creates a dashboard as
the local owner. Separate non-admin sessions perform the shopping flows.
The second boot uses the same temporary configuration with an updated module.

## Build the Marketplace package

Use Node.js 24 and Python 3.11 or later in a Git checkout.

```sh
cd frontend
npm ci
npm run package
```

The build writes [`dist/shopping_ocr.zip`](../dist/README.md). It contains
the tracked integration files and the freshly built card. Stage new
integration files before building. The ZIP itself stays out of Git.

For a release, match the tag to the versions in `manifest.json` and
`pyproject.toml`, refresh `uv.lock` and run the checks above. Attach
`shopping_ocr.zip` to the GitHub release under the exact name in
[`hacs.json`](../hacs.json). The [Marketplace](https://contributors.home-assistant.io/marketplace/guides/releases/)
extracts it directly into the integration folder.

Shopping OCR 0.2.0 passed all 147 Python tests on Core 2026.12.2 and
2026.11.0. The packaged dashboard also passed installation, update and
removal checks on both versions with simulated providers. These tests
extract the ZIP locally. [`hacs.json`](../hacs.json) now sets the Marketplace
minimum to 2026.11.0. The 0.2.0 tag still specifies 2026.12.0.

After manual extraction of the 0.2.0 ZIP, setup failed on Core 2026.9.0,
2026.9.4 and 2026.10.4. These versions expect `async_setup_entry` to return a boolean.
A separate test supplied that return value and the scan failed with HTTP 502
before the provider received the photo. The [older AI Task resolver](https://github.com/home-assistant/core/blob/2026.10.4/homeassistant/components/ai_task/task.py#L52-L93)
expects a file path for custom media sources. The [2026.11 resolver](https://github.com/home-assistant/core/blob/2026.11.0/homeassistant/components/ai_task/task.py#L82-L100)
can read the card’s image through `async_get_media_image`.

All 44 Chromium and Firefox card tests passed. A separate check used
a synthetic JPEG with GPS coordinates, XMP metadata and a JPEG comment.
Both browsers removed all three from camera and gallery uploads.

## Try the native dialogs

Run the local demo in a terminal.

```sh
uv run --locked python -m tests.demo
```

Enter a new throwaway password. Once the demo is ready, open
[`127.0.0.1:18123`](http://127.0.0.1:18123) in a fresh browser profile.
Use the password you just chose for any of the three accounts.

| Account | Role |
| --- | --- |
| `localowner` | Owner for setup and settings |
| `shoppera`, `shopperb` | Separate non-admin household members |

1. As the owner, open **Settings → Devices & services → Add integration**
   and search for **Shopping OCR**.
2. Choose **Practice Vision** or **Second Vision**. The first task has never
   run and is eligible even when its last-use state is unknown. The selector
   excludes **Text Only** and **Evaluate Only**. Check that sharing list
   data is enabled, then save.
3. Open the integration's **Configure** button. Change the task, switch
   matching off and save. Edit the multiline prompt and reopen it.
4. Choose **Restore default prompt**. Close the confirmation to keep the edit.
   Repeat and confirm to restore the bundled default. Verify that the task and
   matching setting are unchanged.
5. Press Ctrl+C in the terminal to stop Core and discard the temporary users,
   configuration and database. Close the temporary browser profile.

The demo binds only to loopback and blocks outbound socket connections from
the demo process. It skips onboarding and substitutes a local placeholder for
remote integration icons. HA reports the usual warning for a custom integration.

## Try the dashboard

Run `uv run --locked python -m tests.demo --card` to start the same disposable
instance with Shopping OCR already configured. Sign in as `localowner`.
Create an empty dashboard and use **Add card → By card → Shopping OCR**.
Set the default list to **Practice** and select **Weekend** as an additional
list. Add another card with **Weekend** alone. Only the first card shows a
list picker. The integration registers the module automatically.

Choose the [synthetic note](../tests/fixtures/german-note.jpg) from the
gallery. The simulated task uses a fixed transcription for every upload.
On the initial Practice list, compare the proposed milk quantity with the
old one. Match `Karotten` with `Möhren`, resolve the two bread lines and
include the crossed-out tea. Check the count before importing. The demo
changes only the in-memory lists. Stop it with Ctrl+C and close the test
profile to reset everything.

## What the tests exercise

- [The instance fixture](../tests/instance.py) supplies synthetic AI entities
  and replaces the remote Bring! client. HA still creates the real Bring!
  to-do entity. The sample list has one open and one recently used item.
- [Provider tests](../tests/test_instance.py) use each non-admin's own context
  to call the HA to-do and AI Task actions. The fake task returns an empty result.
- [Flow tests](../tests/test_config_flow.py) drive the HA flow managers, entry
  lifecycle, permission checks, prompt upgrades and English/German translations.
- [Photo tests](../tests/test_photos.py) use HA authentication and the real
  media and attachment resolvers. They generate JPEGs in memory, confine
  Core's temporary files to the test directory and simulate elapsed time for
  chat session cleanup.
- [Recognition tests](../tests/test_recognition.py) check the prompt
  examples, OpenAPI serialization of the AI Task schema and the allowed
  combinations of matching mode, reference and status.
- [Scan tests](../tests/test_scans.py) inspect the task request, count to-do
  calls, check card permissions and stale sharing settings, and compare the
  private draft with the HTTP preview.
- [Import tests](../tests/test_import.py) exercise the authenticated review
  endpoints, the real HA to-do services and the Bring! adapter. A stateful
  test client applies writes to the synthetic list in memory.

- [Card tests](../frontend/tests/card.test.mjs) load the built module in
  fresh browser contexts with a synthetic HA object and controlled HTTP
  replies. The separate dashboard demo exercises the real HA editor and
  authenticated API.

Local checks cannot establish cloud behavior, actual handwriting recognition
or the behavior of native camera and gallery apps.
See the [roadmap](roadmap.md) for the next tests.

## Phase 2 verification

The nine automated tests passed on the pinned Core version. The warnings came
from Core's HTTP server and the `backoff` dependency. The lockfile check, package
compatibility check, Ruff lint and formatting checks passed.

The local browser checks used English in Chromium at 1280 × 900 and German in
Firefox at 390 × 844. Both showed the two eligible tasks, defaulted matching
to on and restored the bundled text after a prompt edit. The setup, edit and
reset dialogs had no horizontal overflow. The integration does not expose a
diagnostics download, so HA's optional diagnostics lookup returns `not_found`.

## Phase 3 verification

All 26 tests passed, including 17 photo and draft cases. Two concurrent
non-admin sessions delivered distinct images to the intended task. Neither
could use the other's image reference or read or discard the other's draft.
Invalid uploads, unavailable targets and permission failures made zero AI
calls. The tests cover failures before resolution and after Core created the
attachment, including a late result after disconnect. Core removed the
registered files when its cleanup ran with ten minutes of simulated inactivity.

These checks use the simulated provider. They do not measure real model
quality, latency, retention or behavior during an interrupted Core file write.

## Phase 4 verification

All 93 tests passed on the pinned Core version. The lockfile, package
compatibility, Ruff and formatting checks passed. Warnings came from Core's
HTTP code and the `backoff` dependency.

The [synthetic German note](../tests/fixtures/german-note.jpg) uses original
drawn letter shapes. Its expected transcription is in the scan test, separate
from the [simulated provider response](../tests/fixtures/german-response.json).
The test verifies that the task receives the JPEG intact and that the preview
preserves seven product lines, including a crossed-out item and two possible
repeats. A live model still needs to demonstrate that it can read the photo,
skip the heading and errand, and interpret quantities and variants correctly.

With matching enabled, one `todo.get_items` call supplied 53 rows, including
two variants of the same product and custom items. No Bring! UIDs entered
the prompt or preview. With matching disabled, the scan skipped the list
read. Empty or invalid responses and timeouts created no draft and triggered
no retries. The tests observed no to-do writes.

## Phase 5 verification

All 113 local tests passed, including 20 import tests. The pinned environment,
package compatibility, Ruff and formatting checks passed. Warnings came from
Core's HTTP code and the `backoff` dependency.

- Exact action arguments and the resulting in-memory list verified additions,
  separate variants, manual edits, quantity changes and reactivations. An
  explicit empty description cleared the old quantity. Ordinary imports
  issued no second AI request or list read.
- Two non-admin users exercised ownership and access checks. A second Core
  boot with the same temporary configuration preserved the user and config
  entry and discarded the draft.
- Tests covered repeated taps, disconnect, unload, rejected writes and lost
  acknowledgements. A retry used only eligible rows. An existing item or an
  earlier identical addition could not confirm a timed-out addition.

The remote Bring! service was never contacted. Its treatment of duplicate
names, quantity clearing, synchronization and interrupted requests still
needs the separately authorized [test list trial](roadmap.md#8-authorized-private-trials).

## Phase 6 verification

The pinned Core environment passed all 116 Python tests. A clean frontend
install from the lockfile passed type checking, bundling and formatting.
All seven browser scenarios passed in both Chromium and Firefox.

- The real local HA frontend listed Shopping OCR in the card picker. A
  dashboard edit saved the card with a custom title and a second destination.
  Two cards on one dashboard used different defaults, with a custom icon and
  a single-list card without a picker. The card inherited HA typography.
- The German demo used the original note beside the proposed changes on
  desktop and a full-screen review with a photo toggle at phone width.
  Matching the carrots to a recent item, restoring the tea, keeping one bread
  line and adding coffee produced six additions and one update after one
  confirmation. These totals came from the simulated Bring! client.
- Browser tests chose files through both input controls. A 3000 × 1500 JPEG
  with EXIF orientation 6 reached the test endpoint as a 1280 × 2560 JPEG
  without the original EXIF segment. Tests checked invalid files, explicit
  retry, URL cleanup, access changes, edits, counts, double taps, lost
  responses and targeted retries. Layout checks covered a reduced viewport
  while editing the last row, including focus and the import bar.
- Firefox occasionally reported cancelled HA frontend module loads during
  the initial redirect to login. This happened before the card module loaded.
  The dashboard, scan and dismissal then worked in the non-admin session.

The mobile checks use browser viewports and injected files. Native camera
launch, keyboard behavior on physical phones, live recognition and Bring!
synchronization remain unverified.

## Phase 7 verification

The pinned environment passed 118 Python tests, 14 card scenarios across two
browsers and 24 layout cases. The full dashboard run used Core 2026.12.2
and frontend 20261125.5. The [Core 2026.12.3 release notes](https://github.com/home-assistant/core/releases/tag/2026.12.3)
list frontend 20261125.6. That version was reviewed in the release notes only.

- **Import** — Shopper A used matching in Chromium. Four additions and one
  quantity update changed the existing milk from `2 Lactose` to `3 Lactose`.
  Shopper B used add-only mode in Firefox. Five additions left the original
  milk untouched and added a second one. No list read or candidate data
  reached that task. Both sessions cancelled a slow scan, reloaded a preview
  and submitted twice in quick succession. Only one approval reached HA.
  A separate test revoked access between writes and verified that restoring
  access allowed a targeted retry of the remaining item.
- **Data lifetime** — The simulated provider received the instructions,
  candidate data and temporary JPEG. After Core cleanup and shutdown the
  [privacy test](../tests/test_privacy.py) found no markers for the photo,
  bundled prompt, candidate, raw reading or draft ID in the inspected
  persistent files. Shopping OCR logged no payload and exposed no diagnostics
  platform. The default local Recorder retained the approved item name and
  description in a to-do service event. Real provider behavior remains open.
- **Layout** — The [browser matrix](../frontend/tests/matrix.test.mjs)
  combines Chromium and Firefox, desktop and phone, English and German,
  and light, dark and custom theme variables. It checks overflow, touch
  targets, keyboard focus, computed styles and browser errors. Large text
  in a 252 px column on a 320 px viewport exposed a horizontal overflow.
  The review grid now fits and prioritizes the destination name.
- **Installation** — A marked copy of the current code represented a prior
  version. The test restarted HA with the unmodified build, reloaded the
  config entry and checked the versioned URL, loaded code and picker
  registration once per page. Removing the entry left no registered module
  or dashboard resource. A fresh browser loaded no card module. The test
  does not exercise Marketplace delivery or removal of user-created cards.
