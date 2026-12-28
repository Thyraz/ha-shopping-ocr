# Integration and card architecture

The design uses [Home Assistant Core 2026.12.2](https://github.com/home-assistant/core/tree/2026.12.2/homeassistant/components)
as a source reference for the interfaces below. The [local environment](development.md)
exercises setup, photo handoff, list reads, request construction, review
and import through the HA to-do actions against that version. Real model
evaluation, cloud writes and Marketplace installation still need the
[planned tests](roadmap.md).

## Components

| Component | Responsibility |
| --- | --- |
| TypeScript/Lit card (`custom:shopping-ocr-card`) | Capture, local preview, review, editing and explicit approval |
| Python integration (`shopping_ocr`) | Configuration, authorization, temporary image handoff, AI request, validation, draft ownership and sequential writes |
| Selected HA AI Task | Interpret the image and propose matches under the [AI contract](ai-contract.md) |
| HA Bring! integration | Read and change one shopping list through the to-do actions |

```text
Card                   Shopping OCR                Home Assistant
  |-- photo + list ------->|-- check access and availability
  |                        |-- read candidates ------> Bring! (matching on)
  |                        |-- one request ----------> AI Task
  |<-- draft + proposals --|<-- structured result ----|
  |   review locally       |
  |-- approved edits ----->|-- validate draft and access
  |                        |-- approved rows --------> Bring!
  |<-- row outcomes -------|
```

### Setup and distribution

Use one UI-configured entry with a native [options flow](https://contributors.home-assistant.io/core/integrations/options-flow/).
Keep a reference to the selected AI task, the matching preference and any
custom prompt. Store an override only when the text differs from the bundled
default. Provide separate edit and restore actions through the settings menu.
The [product specification](specification.md#configuration) assigns list and
display settings to the visual card editor.

Offer tasks that advertise **both** data generation and attachment support.
Check both capabilities in the backend. The selected entity determines the
provider and model. Flags alone cannot establish that the model accepts an
image and a structured response together.

The repository layout keeps build inputs separate from the files
installed by Home Assistant.

| Path | Purpose |
| --- | --- |
| `custom_components/shopping_ocr/` | Python integration, manifest and localized UI strings under `translations/` |
| `frontend/src/` | TypeScript/Lit card and visual editor source |
| `custom_components/shopping_ocr/www/` | Compiled card in the release package |
| `tests/` | Synthetic fixtures and automated checks |
| `scripts/package.py` | Assemble the integration and compiled card |
| `dist/shopping_ocr.zip` | Generated release asset with the manifest at the archive root |
| `hacs.json` | Marketplace repository metadata |

The [build](development.md#build-the-marketplace-package) produces one
Marketplace package for both the integration and the card. Follow the
[bundled frontend guide](https://contributors.home-assistant.io/marketplace/guides/integrations/#bring-your-own-frontend-code)
for static serving, versioned module registration and unload. Only public code
and assets belong there. Avoid a second dashboard resource registration.

Use [HA card conventions](https://contributors.home-assistant.io/frontend/custom-ui/card/)
for the themed card surface and responsive sizing. Inherit typography in
controls. Register the card and its [visual editor](https://contributors.home-assistant.io/frontend/custom-ui/card-editor/)
so the card can be added without writing YAML. The integration serves only
the compiled module at `/shopping_ocr/shopping-ocr-card.js`, registers the URL
with its manifest version when the entry loads and unregisters it on unload.
The editor uses HA's form and selectors for `title`, `icon`, the default
`entity` and optional `additional_lists`. Each card has its own destination
and in-memory review. A change to the configured lists discards the scan.

## Analysis

1. The card corrects image orientation, resizes for legibility and re-encodes
   the image as JPEG without the original metadata. Report unsupported formats
   explicitly. Retain the local preview until dismissal.
2. Accept uploads through the authenticated HA session. Validate content,
   encoded size and decoded dimensions on the server. Check the caller's
   permissions for the task and list, including the ability to write. Verify
   that the target belongs to Bring! and is available. Propagate the caller's
   HA context to subsequent operations.
3. With matching enabled, call [`todo.get_items`](https://www.home-assistant.io/actions/todo.get_items/)
   once for the destination with both `needs_action` and `completed`.
   Read `response[entity_id]["items"]`. The [Bring! adapter](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/components/bring/todo.py#L73-L96)
   maps recently used items to `completed` and the free-text specification to
   `description`. Assign references only to [distinct choices](ai-contract.md#one-request-per-attempt).
   Keep the full set of rows and UIDs privately for write recovery. With
   matching off, skip this read and all local list matching.
4. Use the HA [`ai_task.generate_data` interface](https://www.home-assistant.io/actions/ai_task.generate_data/)
   with one attachment containing a temporary, single-use `media_content_id`
   and `media_content_type` set to `image/jpeg`. Supply an explicit task entity and
   [structured instructions](ai-contract.md#one-request-per-attempt).
   Validate the result before exposing any proposals.
5. Return the draft ID, revision, destination and reviewable rows. Keep
   authorization and the mapping to real Bring! UIDs on the server.

### Current HTTP interface

These routes use the existing HA login. The current scan returns a private
preview and never writes to the list. With matching enabled, the server
reads the list once and retains the private reference mapping for the draft.

| Request | Behavior |
| --- | --- |
| `GET /api/shopping_ocr/config` | Return the selected `task_id`, `send_items` flag and Bring! entity IDs in `lists`. Check the caller's read and control permissions. No prompt or product data is returned. |
| `POST /api/shopping_ocr/scans?entity_id=todo.practice` | Send a single JPEG as the raw body with `Content-Type: image/jpeg`. Returns 201 with `scan_id`, `revision`, `entity_id`, `lines` and `candidates`. |
| `GET /api/shopping_ocr/scans/{scan_id}` | Return the preview and any import progress to the owner after checking current access. Reuse the saved snapshot. |
| `DELETE /api/shopping_ocr/scans/{scan_id}` | Discard the owner's idle draft and return 204, even after losing list access. A running import returns 409. |
| `POST /api/shopping_ocr/scans/{scan_id}/apply` | Approve the [reviewed changes](#applying-changes) once and return the preview with row outcomes. |
| `POST /api/shopping_ocr/scans/{scan_id}/retry` | Explicitly retry a [subset of unfinished rows](#import-progress-and-recovery) with the latest revision. |

The card includes the displayed `task_id` and `send_items` as additional
scan query parameters. If either has changed, the server returns 409
before reading the list or calling the AI task. The card refreshes the
disclosure and requires a new photo selection.

The [validated lines](ai-contract.md#response) preserve the order, wording,
proposed changes and review flags from the AI task. With matching enabled,
`candidates` contains [the public snapshot](ai-contract.md#example-candidate-data),
including both arrays even when empty. With matching disabled it is `null`.
Bring! UIDs stay in server memory. Changing the AI entity or matching mode
during upload or the list read stops the scan before the AI request.

The server accepts up to 5 MiB, 4096 pixels per side and 12 million pixels
in total. It bounds streamed uploads even without a content length, decodes
the JPEG off the event loop and rechecks access before handing it to the task.
The card uses the browser's image decoder for orientation and re-encodes
the pixels on a canvas with a maximum long edge of 2560 pixels and a
5 MiB limit. This removes original metadata. Other clients are responsible
for their own metadata because the server passes the upload bytes to HA.

An invalid photo or destination returns 400, an oversized image 413 and an
unsupported content type 415. Missing login returns 401, denied access 403
and unavailable targets or incomplete list data 503. Foreign, expired and
missing drafts all return 404. An empty `lines` array returns 422 with
`error` set to `no_products`. A malformed result returns 502 with `error`
set to `invalid_response`. Other provider failures return 502 and timeouts
504. None of these errors creates a draft or retries the task. The 90-second
deadline includes the upload. Closing the HTTP request cancels the pending scan when
HA detects the disconnect. A late response cannot create a draft after
cancellation. A provider may still process an already submitted request.

### Photo and prompt lifetime

Use the existing HA login and a private media source scoped to the analysis.
The [Core attachment resolver](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/components/ai_task/task.py#L44-L116)
can use image bytes returned by `async_get_media_image`. Its callback does
not receive a user ID. The integration therefore grants a single read to the
exact asyncio task that called HA's Python `ai_task.async_generate_data`
interface with the caller's context. A different task cannot use the reference.
If Core moves resolution to a separate task, the handoff will fail closed.
HA may list the source name in its media browser. The source has no browsable
items or playback URLs.

| Owner | Lifetime and cleanup |
| --- | --- |
| Card | Keep the original photo local for comparison. Release its object URL on dismissal, replacement, user change, expiry or teardown. Retain a failed analysis for explicit retry for up to 15 minutes. No persistent browser storage. |
| Integration | Remove the in-memory image on first resolution. Discard any unclaimed image on completion, failure, cancellation, timeout or unload. Drafts contain no photo. |
| HA Core | Core saves a temporary file and schedules its removal during [chat session cleanup](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/helpers/chat_session.py#L29-L116). The integration relies on that cleanup. |
| Provider | The selected provider controls its own processing and retention. Its policies apply to the photo, instructions and any candidate data. |

In the pinned Core version, inactive chat sessions become eligible for
cleanup after five minutes. The periodic cleanup may run later. Discarding
a draft does not delete Core's file. Shutdown before cleanup or cancellation
while Core is still writing the file can leave a temporary file behind.

Shopping OCR provides no diagnostics download or scan history. It keeps
photos out of public paths, shared media and entity state. The only prompt
stored in the config entry is a user override. The [local privacy test](../tests/test_privacy.py)
checks synthetic markers in logs and files after Core cleanup and shutdown.

The AI task receives instructions and the attachment through a Core chat
session. The provider controls its own logs and retention. In the local HA
test, Recorder stored the approved product name and description in a
`call_service` event for `todo.add_item`. Deleting the scan does not erase
that event. The integration leaves the household's Recorder settings intact.

## Invalid response warnings

When validation rejects a task result, log one warning with the reason,
field and one-based position in the returned `lines` array, where known.
This position can differ from the physical line on the photo. The card
still receives HTTP 502 with `invalid_response`. Only an explicit retry
sends another request.

By default the warning contains no values. Saving **Error diagnostics**
with field logging enabled sets a new absolute expiry 24 hours ahead in
the integration options. A restart preserves the deadline. The option
must be active at upload and rejection. Turning it off or reaching the
deadline stops future detail logging for all cards.

During that window the warning can include known fields of the rejected
row and the referenced candidate's name, description and status for any
user. Text is escaped and limited to 256 characters per field. Unknown
keys and nested values are omitted. Shopping OCR does not log the photo,
prompt, provider exception, full response or Bring! IDs. Disabling the
option does not remove existing log entries.

## Draft lifecycle

Use separate operations for analysis, cancellation and applying a review. Bind
an opaque draft ID and revision to the initiating user and destination. Expire
the in-memory draft after 15 minutes at most. Discard it on cancellation or
restart. Drop stale results after the card closes or cancels an attempt.
The card releases the preview and requests deletion of an idle draft on
`pagehide` as well as when HA disconnects the card. A lost connection or
abrupt browser exit can prevent that request. Server expiry still applies.

Check ownership, revision, current permissions and the selected changes on
submission. Reject a switched destination, foreign references, unresolved
selected lines and duplicate submissions. Claim the revision before issuing
the first write so a double tap cannot start another batch. A retry applies
only to eligible unfinished rows and requires a fresh user action.

## Applying changes

Submit a JSON body with the preview's destination, revision and one decision
per recognized line in original order. For example, approve the first proposal,
correct the second, explicitly add the third as a new item, exclude the fourth
and append a manual addition.

```json
{
  "entity_id": "todo.practice",
  "revision": 1,
  "rows": [
    {"selected": true},
    {"selected": true, "specification": "500 g"},
    {"selected": true, "confirmed": true, "target_ref": "NONE"},
    {"selected": false}
  ],
  "manual": [{"name": "Apples", "specification": "1 kg"}]
}
```

- Only send `selected` on excluded lines. A selected line restores a
  crossed-out product. Uncertain and ambiguous lines require `confirmed`
  after a user decision. For an ambiguous match with candidates, supply
  `target_ref` explicitly.
- Optional `name` and `specification` edits replace the proposed text.
  A name change detaches the suggestion. Use `target_ref` to choose another
  item from the draft with that exact label, or `NONE` for a new item.
  A variant's AI reference alone never authorizes an update.
- The optional `manual` array takes a name and optional specification per
  addition. The server derives every operation and resolves stored UIDs.
  With matching off, all selected rows become additions.
- Invalid choices, multiple changes to one UID or an approval with no changes
  return 400 before any write. A changed destination, stale revision, running
  import or repeated approval returns 409. Use `application/json` for both
  requests. The body limit is 1 MiB.

The server checks access before accepting the review and before each action.
It translates the [reviewed proposals](ai-contract.md#from-proposal-to-reviewed-action)
into sequential calls with the owner's HA context. A normal import makes no
additional AI or `todo.get_items` call. HA's Bring! adapter performs its own
refresh after each successful write.

| Reviewed outcome | HA operation |
| --- | --- |
| New item, manual addition or separate variant | [`todo.add_item`](https://www.home-assistant.io/actions/todo.add_item/) with `item` set to the approved name and `description` to the final specification |
| Quantity change | [`todo.update_item`](https://www.home-assistant.io/actions/todo.update_item/) with `item` set to the stored UID and `description` to the full replacement |
| Reactivation | Same UID-based update with `status: needs_action` and the final `description`, including an explicit empty string to clear a stale quantity |
| Unchanged or excluded | No write |

Omitting the description [keeps its previous value](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/components/todo/services.py#L118-L144).
Avoid renaming an existing item because [Bring! can replace the row](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/components/bring/todo.py#L120-L200).

### Import progress and recovery

The server increments the revision before issuing the first action in each
attempt. An approved batch continues across a browser disconnect. Recover
progress with the draft GET route. Unloading cancels work and discards drafts.
Expiry stops further rows. Neither operation undoes an action already sent.

An accepted request returns 200 even for a partial import. Check `import.state`
for `running`, `partial` or `complete`. The `import.rows` array retains the
approved order followed by manual additions. Each row exposes its operation,
name, specification, temporary target reference and status. `import.counts`
reports `added` (including reactivations), `updated` and `existing`.

| Row status | Meaning |
| --- | --- |
| `skipped` | Excluded or already present |
| `pending` | No action attempted yet |
| `writing` | HA is processing the action |
| `succeeded` | HA acknowledged the action |
| `observed` | The requested change was visible after a lost acknowledgement |
| `failed` | Access check failed or the action was rejected |
| `uncertain` | No reliable evidence of the outcome. Ask the shopper to check Bring! manually. |

A write or recovery read has a 30-second timeout. Stop at the first rejection
or lost acknowledgement, even if a recovery read confirms the effect. Only
after an uncertain write with matching enabled, inspect the HA list once.
An update must have the stored UID, active status, name and final description.
An addition needs one matching active UID absent from the original snapshot
and no earlier indistinguishable addition. This establishes that the desired
result is visible, without proving which shopper created it.

The [Bring! synchronization interval](https://www.home-assistant.io/integrations/bring/#data-updates)
can leave the read inconclusive. With matching off there is no baseline, so
the server skips the read and leaves the outcome uncertain. Never repeat an
uncertain or completed row.

To retry, send the current `entity_id`, `revision` and a nonempty `indices`
array containing distinct zero-based positions from `import.retryable`.
Only failed and pending rows are eligible. The server uses the saved choices
in original order. A retry cannot change a choice or submit another review.
