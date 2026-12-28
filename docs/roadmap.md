# Shopping OCR roadmap

Work through the phases in order. Each package includes its own checks. Mark it
complete when the evidence in the last column exists. Keep private trial details
outside this repository.

**In progress** — 8.1, verify recognition on a phone. Compare a clear
repeat purchase with two plausible variants and repeated lines in the photo.
Obtain separate approval for each live operation.

## 1. Repository and design

| Done | Package | Acceptance criteria |
| --- | --- | --- |
| [x] | 1.1 Project boundaries | Git resolves this directory as its own root on `main`. Contributor guidance, README, ignore rules and the MIT license are present. Private material is excluded. |
| [x] | 1.2 Design baseline | The [specification](specification.md), [architecture](architecture.md) and [AI contract](ai-contract.md) cover both matching modes, review, recovery and data lifetime. Document links resolve and example data is synthetic. |

## 2. Local test environment and integration

The [development guide](development.md) covers the pinned environment, test
commands and disposable frontend. These checks use synthetic data.

| Done | Package | Acceptance criteria |
| --- | --- | --- |
| [x] | 2.1 Reproducible local setup | Pin a compatible Python and HA Core test environment, initially targeting 2026.12.2. Document setup and test commands. Start a disposable instance with two non-admin users and simulated AI Task and Bring! integrations, without production credentials. |
| [x] | 2.2 Integration lifecycle | Load, unload and reload `shopping_ocr` cleanly. The UI offers compatible tasks, rejects missing capabilities and preserves the chosen task. Exercise unavailable and revoked access. |
| [x] | 2.3 Settings | Verify matching defaults to on. Edit and reset the prompt, cancel a reset and simulate an upgrade with default and customized prompts. Check English and German strings. |

## 3. Photo handoff

The [verification notes](development.md#phase-3-verification) cover the
authenticated HTTP tests, image isolation and Core's temporary files.

| Done | Package | Acceptance criteria |
| --- | --- | --- |
| [x] | 3.1 Authenticated upload | A synthetic JPEG reaches the fake task once with the caller's context. Invalid content, excessive size or dimensions, unavailable lists and denied permissions produce zero calls to the provider. |
| [x] | 3.2 Private media and cleanup | Run concurrent scans as two users. Neither can resolve the other's image or draft even with its reference. Verify cleanup on success, failure, cancellation, timeout, disconnect and unload. Distinguish Core's temporary files from integration-owned bytes. |

## 4. Recognition and response validation

The [local checks](development.md#phase-4-verification) exercise the real HA
interfaces and simulated AI responses. Live model evaluation remains in 8.1.

| Done | Package | Acceptance criteria |
| --- | --- | --- |
| [x] | 4.1 Request construction | Inspect synthetic requests with matching on, off and an empty list. Include a list with more than 40 rows, equal names with different descriptions and custom products. Verify the response schema allows only the references in the request and `NONE`. No real identifiers enter the prompt. |
| [x] | 4.2 Recognition fixtures | Cover every [worked example](ai-contract.md#examples-for-the-prompt-and-evaluation), German handwriting, decimal commas, units, crossed-out lines, repeats, headings and errands. Separate expected readings from simulated model responses. |
| [x] | 4.3 Response handling | Exercise all six match types. Reject malformed data, wrong types, invented references and invalid mode/status combinations. Empty results, timeouts and invalid responses produce zero writes and no automatic second AI request. |

## 5. Bring! import

The [verification notes](development.md#phase-5-verification) cover the HA
actions, the stateful Bring! test client and interrupted imports.

| Done | Package | Acceptance criteria |
| --- | --- | --- |
| [x] | 5.1 Draft ownership | Preview and cancellation produce zero writes. Reject mismatched users, targets, revisions, expired drafts, revoked permissions and repeated approval. Verify the 15-minute limit and restart behavior. |
| [x] | 5.2 Action mapping | Check the exact arguments for additions, separate variants, quantity changes and reactivations with and without a quantity. Updates preserve labels and use stored UIDs. Matching off produces only additions. A normal import performs no second list read or AI call. |
| [x] | 5.3 Interrupted imports | Simulate failure after successful rows, a timeout after a successful write and an inconclusive reread. Verify that progress is visible, the batch stops and a targeted retry never repeats successful or unresolved writes. |

## 6. Card and visual editor

| Done | Package | Acceptance criteria |
| --- | --- | --- |
| [x] | 6.1 Card setup | Build the TypeScript/Lit card and add it through the picker without YAML. Configure two cards with different lists. Verify the single-list case, default selection, icon, title, task and disclosure of data sharing. |
| [x] | 6.2 Camera and gallery | Check both input paths, rotation, downscaling, metadata removal, unsupported files and object URL cleanup. A photo starts analysis automatically. A new destination requires a new scan. |
| [x] | 6.3 Review and import | Inspect the original, edit and detach a match, add a missing product, exclude a line, resolve ambiguity and restore a struck-out item. Verify row order, count, one confirmation, success summary and partial failure handling. |

## 7. End-to-end verification

The [verification results](development.md#phase-7-verification) cover a
local installation, synthetic providers and a simulated version change.

| Done | Package | Acceptance criteria |
| --- | --- | --- |
| [x] | 7.1 Local integration test | Complete both modes as a non-admin against test doubles. Exercise slow responses, repeated taps, cancellation, reload and loss of permissions. Verify that default logs, diagnostics and persistent state contain no scan payloads. Test the scope and expiry of [optional field logging](architecture.md#invalid-response-warnings). Inspect Core and provider behavior separately. |
| [x] | 7.2 Browser matrix | Use fresh Chromium and Firefox contexts at phone and desktop sizes. Check both locales, light, dark and custom themes, large text, keyboard focus, touch controls, computed styles, overflow and browser errors. |
| [x] | 7.3 Bundled card | Exercise local install, upgrade, reload and removal. Verify the card loads once, a version change refreshes the module and removal leaves no stale resource. |

## 8. Authorized private trials

These packages require separate, explicit approval for each live operation.
Record what will be sent or changed, the destination and how to undo changes
before requesting approval. Use synthetic examples first.

| Done | Package | Acceptance criteria |
| --- | --- | --- |
| [ ] | 8.1 Installation and recognition | Verify an approved installation and camera/gallery behavior on a target phone. Run an approved real task with a synthetic photo, then with approved candidate data. Check vision and structured output together, omissions, hallucinations and variant handling. |
| [ ] | 8.2 Test list | Review exact writes to an approved test destination. Verify the result in Bring!, including clearing old quantities. Repeat the preview to assess matching. Obtain separate approval for cleanup. |

## 9. Release preparation

| Done | Package | Acceptance criteria |
| --- | --- | --- |
| [ ] | 9.1 User documentation | Document prerequisites, verified versions, installation, setup, data sharing, prompt reset, limitations, troubleshooting, upgrades and removal. Distinguish tested providers from unverified ones. |
| [x] | 9.2 Release candidate | Build a [versioned Marketplace package](development.md#build-the-marketplace-package) containing the integration and card. Validate the package and inspect it for private material. Record test evidence and remaining limitations. Publication requires explicit approval. |
