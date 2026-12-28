# Shopping OCR product specification

This document defines version 1. The [roadmap](roadmap.md) tracks implementation
and test coverage. The examples use fictional products and lists.

## Scope

A household member imports one handwritten shopping list from one photo into
one existing Bring! list. The import needs a single review and confirmation.
Use the household's existing Home Assistant (HA) AI Task and Bring! integrations.
There is no separate login, model API key, companion service or required mobile
app. Authorized non-admin users can complete the entire scan after setup.

Version 1 targets Bring! through HA's to-do interface. Other list providers,
multi-photo scans, splitting a photo across stores, category or icon management,
background imports, offline queues and scan history are out of scope.

## Configuration

One integration serves multiple cards. All settings are available through the
HA UI. Use the user's HA language for the English and German interface. Preserve
the language of product names and handwritten text.

| Where | Setting | Behavior |
| --- | --- | --- |
| Integration settings | AI task | Choose an existing task that supports data generation and attachments. Configure the underlying model in its provider integration. Never switch tasks automatically. |
| Integration settings | Send Bring! items to the AI task | On by default. Explain that this sends names and full descriptions of open and recently used items on the selected list. |
| Integration settings | Recognition prompt | Show the complete editable recognition instructions and examples in a multiline field. Keep the output contract and list injection outside that field. |
| Integration settings | Restore default prompt | Offer a dedicated action with confirmation. Restore the current bundled prompt and leave other settings intact. Updates replace an unchanged default and preserve custom text. |
| Integration settings | Error diagnostics | Keep field logging off by default. Allow an administrator to enable it for 24 hours or turn it off early. Warn next to the switch that items from all users can remain in the Home Assistant log beyond that period. |
| Visual card editor | Title and icon | Customize each card independently. |
| Visual card editor | Default list and optional additional lists | Offer only Bring! lists. Start with the default. Hide the picker when only one list is available. |

## Scan

1. Show the destination, chosen AI task and matching setting before capture.
   The compact card offers separate camera and gallery controls. Hint at the
   rear camera on phones.
2. Select one image. Start recognition immediately without a separate preview
   confirmation. Keep a local preview available for comparison during review.
3. Check access and destination availability before sending the photo to the
   provider. Stop on failure. An empty list is valid.
4. Make one AI request for this attempt. Show progress and allow cancellation.
   Keep the destination fixed. Changing it requires discarding the scan and
   taking or selecting a photo again.

| Matching | Sent with the photo and recognition instructions | Available proposals |
| --- | --- | --- |
| On | Distinct name and description pairs from open and recently used entries, with temporary references | Add, skip, adjust a quantity, reactivate, add a distinct variant or ask for review |
| Off | No list data | Add included lines as new items. No local matching, duplicate check against Bring! or existing-item picker. Duplicates are possible. |

The [AI contract](ai-contract.md) defines product interpretation, the behavior
of each proposal and the data sent to the model. In either mode, nothing is
written during recognition, review or cancellation.

## Review

Open a full-screen review on phones. Preserve the order of the handwritten
lines. Keep the destination, selected change count and import button visible.
Show the proposed name and description, selected state and intended change in
each row. Make the original reading, matched item and original photo accessible
without losing edits. Show old and proposed values together for updates.

- Select clear additions, reactivations and quantity changes by default.
  Leave unchanged existing items unchecked and label them as already present.
- Display crossed-out lines with a strike-through and exclude them by default.
  Allow a single tap to include one again.
- Require a decision on uncertain or ambiguous lines before import. The user
  can confirm, correct or exclude them. Present possible repeats together for
  a single decision about the intended quantity. Never sum them automatically.
- Allow direct edits to the name and description and manual additions for
  missed products. Changing the name detaches the old match. With matching on,
  offer a simple choice from the initial list or a new item. Editing requires
  no further AI request.
- Keep variants separate by default. The user can explicitly choose to edit an
  existing entry instead. An edit that would rename an existing entry requires
  a new item or selection of another existing label.

One tap on **Import 3 items** confirms the three selected changes. The count
excludes unchanged, excluded and unresolved lines. Disable import when there
are no changes, a required decision is outstanding or a submission is in flight.
There is no second confirmation dialog.

### Visual design

Use the active HA theme for surfaces, text, controls and status colors. Inherit
HA typography, including in form fields. Use spacing, alignment, generous touch
targets and a clear hierarchy to separate the item, detail and proposed change.
Pair each status color with an icon and text. Support narrow dashboard columns,
desktop widths, large fonts, keyboard navigation and visible focus. Keep the
last row reachable above the action bar and the on-screen keyboard.

## Import and recovery

Apply the approved rows in sequence. Do **not** refresh, reread or reconcile
the list before a normal import. The user accepts that a concurrent edit may
cause a duplicate, a failed update or a replaced quantity. Permission checks
and protection against repeat taps still apply.

| Situation | What the user sees and can do |
| --- | --- |
| Success | Close review and briefly show counts for additions, updates and items already present. Count reactivations as additions to the active list. |
| Unsupported or unreadable photo | Explain the problem and offer a new capture or selection. |
| AI timeout, invalid response or no readable products | Keep the local photo and offer an explicit retry or a new photo. Never retry a paid request automatically. |
| Missing access or unavailable destination | Explain which prerequisite failed. Do not start a new AI call or queue a write for later. |
| Definite write failure | Stop at the failed row. Keep review open and distinguish successful, skipped, failed and unattempted rows. Allow a targeted retry that excludes successful rows. |
| Unknown write result, such as a timeout | Stop. Check the list before offering a retry for the affected write. If the result remains unclear, keep it marked uncertain and ask the user to verify it. Never replay a batch. |

A draft expires at most 15 minutes after creation. Closing the review, fully
reloading the card or restarting HA discards it. A brief interruption can
resume while the same card and draft remain active. Closing after submission
cannot undo completed writes. There is no persistent recovery history.
