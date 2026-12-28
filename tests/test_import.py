"""Exercise review and import against the real HA services and a local Bring! client."""

import asyncio
from types import SimpleNamespace

import pytest
from aiohttp import ClientResponseError
from bring_api import BringRequestException
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.components import ai_task
from homeassistant.components.todo.const import DATA_COMPONENT
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError

from custom_components.shopping_ocr import drafts, importer

from .instance import SyntheticTask, configure, instance
from .photos import LIST, authenticated_shoppers, clean_core_files, jpeg

pytestmark = pytest.mark.allow_hosts(["127.0.0.1"])
YES = {"selected": True}
NO = {"selected": False}


def line(name, spec="", match="new", ref="NONE", *, uncertain=False, crossed=False):
    return {
        "raw": name,
        "name": name,
        "specification": spec,
        "ref": ref,
        "match": match,
        "uncertain": uncertain,
        "crossed_out": crossed,
    }


@pytest.fixture
async def shop(hass, shoppers, monkeypatch):
    client = hass.data[DATA_COMPONENT].get_entity(LIST).coordinator.bring
    state = SimpleNamespace(
        client=client,
        items=client.get_list.return_value.items,
        calls=[],
        files=[],
        owner=shoppers[0],
        other=shoppers[1],
    )

    @callback
    def observe(event):
        if event.data["domain"] == "todo":
            state.calls.append(event)

    async def generate(self, task, chat_log):
        state.files.append(task.attachments[0].path)
        return ai_task.GenDataTaskResult(
            conversation_id=chat_log.conversation_id, data={"lines": state.lines}
        )

    async def start(*lines):
        state.lines = list(lines)
        response = await state.owner.upload(jpeg())
        assert response.status == 201
        return await response.json()

    state.start = start
    unsubscribe = hass.bus.async_listen(EVENT_CALL_SERVICE, observe)
    monkeypatch.setattr(SyntheticTask, "_async_generate_data", generate)
    yield state
    unsubscribe()
    if state.files:
        await clean_core_files(hass, state.files)
    assert all(call.context.user_id == state.owner.user.id for call in state.calls)


def actions(shop):
    return [(e.data["service"], e.data["service_data"]) for e in shop.calls]


def statuses(preview):
    return [row["status"] for row in preview["import"]["rows"]]


async def test_exact_actions_and_results(shop):
    shop.items.purchase.append(
        SimpleNamespace(uuid="milk-id", itemId="Milk", specification="1 L")
    )
    shop.items.recently.append(
        SimpleNamespace(uuid="egg-id", itemId="Eggs", specification="10")
    )
    preview = await shop.start(
        line("Bread"),
        line("Tea", "Green", "different_variant", "O2"),
        line("Tea", "3", "quantity_change", "O2"),
        line("Rice", "", "reactivate", "R1"),
        line("Eggs", "6", "reactivate", "R2"),
        line("Milk", "1 L", "existing", "O1"),
        line("Butter", crossed=True),
    )
    assert len(shop.calls) == 1
    response = await shop.owner.submit(
        preview,
        rows=[YES, YES, YES, YES, YES, NO, NO],
        manual=[{"name": "Apples", "specification": "1 kg"}],
    )
    assert response.status == 200
    result = await response.json()
    assert result["revision"] == 2
    assert result["import"]["state"] == "complete"
    assert result["import"]["counts"] == {"added": 5, "updated": 1, "existing": 1}
    assert statuses(result) == ["succeeded"] * 5 + ["skipped"] * 2 + ["succeeded"]
    assert result["import"]["retryable"] == []
    assert "egg-id" not in await response.text()
    assert await (await shop.owner.get(preview["scan_id"])).json() == result
    assert len(shop.files) == 1
    assert actions(shop) == [
        ("get_items", {"entity_id": LIST, "status": ["needs_action", "completed"]}),
        ("add_item", {"entity_id": LIST, "item": "Bread", "description": ""}),
        ("add_item", {"entity_id": LIST, "item": "Tea", "description": "Green"}),
        ("update_item", {"entity_id": LIST, "item": "a", "description": "3"}),
        (
            "update_item",
            {
                "entity_id": LIST,
                "item": "b",
                "description": "",
                "status": "needs_action",
            },
        ),
        (
            "update_item",
            {
                "entity_id": LIST,
                "item": "egg-id",
                "description": "6",
                "status": "needs_action",
            },
        ),
        ("add_item", {"entity_id": LIST, "item": "Apples", "description": "1 kg"}),
    ]
    assert not shop.items.recently
    assert [(r.itemId, r.specification) for r in shop.items.purchase] == [
        ("Tea", "3"),
        ("Milk", "1 L"),
        ("Bread", ""),
        ("Tea", "Green"),
        ("Rice", ""),
        ("Eggs", "6"),
        ("Apples", "1 kg"),
    ]


async def test_reactivate_only_the_first_identical_recent_item(shop):
    shop.items.recently.append(
        SimpleNamespace(uuid="other", itemId="Rice", specification="1 kg")
    )
    preview = await shop.start(line("Rice", "", "reactivate", "R1"))
    assert len(preview["candidates"]["recent_items"]) == 1
    invalid = await shop.owner.submit(preview, rows=[{**YES, "target_ref": "R2"}])
    assert invalid.status == 400
    result = await shop.owner.submit(preview, rows=[YES])
    assert statuses(await result.json()) == ["succeeded"]
    assert actions(shop)[-1][1]["item"] == "b"
    assert [item.uuid for item in shop.items.recently] == ["other"]


async def test_hidden_duplicate_is_not_evidence_of_a_new_addition(shop):
    shop.items.purchase.append(
        SimpleNamespace(uuid="other", itemId="Tea", specification="2")
    )
    preview = await shop.start(line("Tea", "2"))
    assert len(preview["candidates"]["open_items"]) == 1
    shop.client.save_item.side_effect = TimeoutError
    result = await shop.owner.submit(preview, rows=[YES])
    assert statuses(await result.json()) == ["uncertain"]
    assert actions(shop)[-1][0] == "get_items"


async def test_edits_and_explicit_choices(shop):
    preview = await shop.start(
        line("Tea", "4", "quantity_change", "O1"),
        line("Tea", "Green", "different_variant", "O1"),
        line("Rice", "", "ambiguous", "NONE", uncertain=True),
        line("Apples", crossed=True),
    )
    response = await shop.owner.submit(
        preview,
        rows=[
            {**YES, "name": "Coffee"},
            {**YES, "target_ref": "O1", "specification": "4 Green"},
            {**YES, "target_ref": "R1", "confirmed": True},
            YES,
        ],
    )
    assert response.status == 200
    rows = (await response.json())["import"]["rows"]
    assert [r["target_ref"] for r in rows] == ["NONE", "O1", "R1", "NONE"]
    assert [r["operation"] for r in rows] == [
        "add",
        "update",
        "reactivate",
        "add",
    ]
    assert [(r.itemId, r.specification) for r in shop.items.purchase] == [
        ("Tea", "4 Green"),
        ("Coffee", "4"),
        ("Rice", ""),
        ("Apples", ""),
    ]


async def test_add_only_cannot_be_switched_by_later_settings(hass, entry, shop):
    original = entry.options
    hass.config_entries.async_update_entry(
        entry, options={**original, "send_items": False}
    )
    preview = await shop.start(
        line("Tea", "2"), line("Rice", "2 kg", "ambiguous", uncertain=True)
    )
    hass.config_entries.async_update_entry(entry, options=original)
    confirm = {**YES, "confirmed": True}
    assert (
        await shop.owner.submit(preview, rows=[{**YES, "target_ref": "O1"}, confirm])
    ).status == 400
    assert not shop.calls
    assert (await shop.owner.submit(preview, rows=[YES, confirm])).status == 200
    assert [service for service, _ in actions(shop)] == ["add_item", "add_item"]


async def test_reject_entire_invalid_review_before_writes(shop):
    preview = await shop.start(
        line("Bread"), line("Tea", "3", "quantity_change", "O1", uncertain=True)
    )
    confirm = {**YES, "confirmed": True}
    for bad in (
        YES,
        {**confirm, "target_ref": "O99"},
        {**confirm, "target_ref": "a"},
        {**confirm, "name": "New", "target_ref": "O1"},
        {**confirm, "uid": "a"},
        {**confirm, "operation": "remove"},
        {**confirm, "name": " "},
        {**confirm, "specification": 3},
        {**confirm, "confirmed": 1},
    ):
        assert (await shop.owner.submit(preview, rows=[YES, bad])).status == 400
    for body in (
        {"rows": [YES]},
        {"rows": [NO, NO]},
        {"rows": [YES, confirm], "manual": [{"name": ""}]},
        {"rows": [YES, confirm], "revision": True},
        {
            "rows": [
                {**YES, "name": "Tea", "target_ref": "O1", "specification": "8"},
                confirm,
            ]
        },
    ):
        assert (await shop.owner.submit(preview, **body)).status == 400
    assert len(shop.calls) == 1
    assert await (await shop.owner.get(preview["scan_id"])).json() == preview
    assert (await shop.owner.submit(preview, rows=[YES, confirm])).status == 200


async def test_access_target_revision_and_cancellation(hass, shop):
    preview = await shop.start(line("Bread"))
    assert (await shop.other.submit(preview, rows=[YES])).status == 404
    assert (
        await shop.owner.submit(preview, entity_id="todo.other", rows=[YES])
    ).status == 409
    assert (await shop.owner.submit(preview, revision=2, rows=[YES])).status == 409
    assert (await shop.owner.submit(preview, retry=True, indices=[0])).status == 409
    await hass.auth.async_update_user(shop.owner.user, group_ids=[])
    assert (await shop.owner.submit(preview, rows=[YES])).status == 403
    assert (await shop.owner.delete(preview["scan_id"])).status == 204
    assert (await shop.owner.submit(preview, rows=[YES])).status == 404
    assert len(shop.calls) == 1


async def test_permission_loss_stops_the_next_write(hass, shop):
    preview = await shop.start(line("Bread"), line("Apples"))
    save = shop.client.save_item.side_effect

    async def revoke_after_save(*args):
        await save(*args)
        await hass.auth.async_update_user(shop.owner.user, group_ids=[])

    shop.client.save_item.side_effect = revoke_after_save
    result = await shop.owner.submit(preview, rows=[YES, YES])
    assert result.status == 403
    assert (await shop.owner.get(preview["scan_id"])).status == 403
    assert shop.client.save_item.await_count == 1
    await hass.auth.async_update_user(shop.owner.user, group_ids=[GROUP_ID_USER])
    progress = await (await shop.owner.get(preview["scan_id"])).json()
    assert statuses(progress) == ["succeeded", "failed"]
    assert progress["import"]["retryable"] == [1]
    shop.client.save_item.side_effect = save
    result = await shop.owner.submit(progress, retry=True, indices=[1])
    assert statuses(await result.json()) == ["succeeded", "succeeded"]
    assert [call.args[1] for call in shop.client.save_item.await_args_list] == [
        "Bread",
        "Apples",
    ]


async def test_expiry_and_reload_discard_approvals(hass, entry, shop, monkeypatch):
    assert drafts.DRAFT_LIFETIME == 900
    with monkeypatch.context() as patch:
        patch.setattr(drafts, "DRAFT_LIFETIME", 0.02)
        preview = await shop.start(line("Bread"))
        await asyncio.sleep(0.04)
        assert (await shop.owner.submit(preview, rows=[YES])).status == 404
    preview = await shop.start(line("Rice"))
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert (await shop.owner.submit(preview, rows=[YES])).status == 404
    assert [service for service, _ in actions(shop)] == ["get_items", "get_items"]


async def test_restart_preserves_configuration_but_discards_reviews(
    config_dir, monkeypatch
):
    files = []

    async def generate(self, task, chat_log):
        files.append(task.attachments[0].path)
        return ai_task.GenDataTaskResult(
            conversation_id=chat_log.conversation_id, data={"lines": [line("Bread")]}
        )

    monkeypatch.setattr(SyntheticTask, "_async_generate_data", generate)
    async with instance(config_dir) as first:
        entry = await configure(first)
        async with authenticated_shoppers(first) as users:
            owner_id = users[0].user.id
            preview = await (await users[0].upload(jpeg())).json()
            assert (await users[0].get(preview["scan_id"])).status == 200
        await clean_core_files(first, files)

    async with instance(config_dir) as second, authenticated_shoppers(second) as users:
        (restored,) = second.config_entries.async_loaded_entries("shopping_ocr")
        assert restored.entry_id == entry.entry_id
        assert users[0].user.id == owner_id
        assert (await users[0].get(preview["scan_id"])).status == 404
        assert (await users[0].submit(preview, rows=[YES])).status == 404
        client = second.data[DATA_COMPONENT].get_entity(LIST).coordinator.bring
        client.save_item.assert_not_awaited()
        client.batch_update_list.assert_not_awaited()


async def test_double_tap_and_disconnect_during_approved_import(shop):
    preview = await shop.start(line("Bread"), line("Apples"))
    entered, release, done = asyncio.Event(), asyncio.Event(), asyncio.Event()
    save = shop.client.save_item.side_effect

    async def pause(*args):
        if args[1] == "Bread":
            entered.set()
            await release.wait()
        await save(*args)
        if args[1] == "Apples":
            done.set()

    shop.client.save_item.side_effect = pause
    async with asyncio.timeout(5):
        request = asyncio.create_task(shop.owner.submit(preview, rows=[YES, YES]))
        await entered.wait()
        progress = await (await shop.owner.get(preview["scan_id"])).json()
        assert progress["import"]["state"] == "running"
        assert statuses(progress) == ["writing", "pending"]
        assert progress["import"]["retryable"] == []
        assert (await shop.owner.submit(preview, rows=[YES, YES])).status == 409
        assert (
            await shop.owner.submit(progress, retry=True, indices=[1])
        ).status == 409
        assert (await shop.owner.delete(preview["scan_id"])).status == 409
        request.cancel()
        with pytest.raises(asyncio.CancelledError):
            await request
        release.set()
        await done.wait()
        while True:
            result = await (await shop.owner.get(preview["scan_id"])).json()
            if result["import"]["state"] != "running":
                break
    assert statuses(result) == ["succeeded", "succeeded"]
    assert (await shop.owner.submit(result, rows=[YES, YES])).status == 409
    assert (await shop.owner.submit(result, retry=True, indices=[0])).status == 400
    assert shop.client.save_item.await_count == 2


async def test_definite_failure_and_targeted_retry(shop, caplog):
    preview = await shop.start(
        line("Bread"), line("Oil"), line("Water"), line("Butter")
    )
    save = shop.client.save_item.side_effect

    async def reject(*args):
        if args[1] == "Oil":
            raise ServiceValidationError("private rejection")
        await save(*args)

    shop.client.save_item.side_effect = reject
    response = await shop.owner.submit(preview, rows=[YES, YES, NO, YES])
    assert response.status == 200
    result = await response.json()
    assert "private rejection" not in await response.text()
    assert "private rejection" not in caplog.text
    assert result["import"]["state"] == "partial"
    assert result["import"]["retryable"] == [1, 3]
    assert statuses(result) == ["succeeded", "failed", "skipped", "pending"]
    assert [service for service, _ in actions(shop)] == [
        "get_items",
        "add_item",
        "add_item",
    ]
    assert (await shop.other.submit(result, retry=True, indices=[1])).status == 404
    assert (await shop.owner.submit(preview, retry=True, indices=[1])).status == 409
    assert (await shop.owner.submit(result, rows=[YES] * 4)).status == 409
    for bad in ([0, 1], [1, 1], [2], [4], [-1], [True], [], ["1"]):
        assert (await shop.owner.submit(result, retry=True, indices=bad)).status == 400
    assert (
        await shop.owner.submit(result, retry=True, indices=[1], rows=[YES])
    ).status == 400
    shop.client.save_item.side_effect = save
    resumed = await (await shop.owner.submit(result, retry=True, indices=[1])).json()
    assert statuses(resumed) == ["succeeded", "succeeded", "skipped", "pending"]
    assert resumed["revision"] == 3
    assert (await shop.owner.submit(result, retry=True, indices=[1])).status == 409
    final = await (await shop.owner.submit(resumed, retry=True, indices=[3])).json()
    assert final["import"]["state"] == "complete"
    assert final["import"]["counts"]["added"] == 3
    assert [call.args[1] for call in shop.client.save_item.await_args_list] == [
        "Bread",
        "Oil",
        "Oil",
        "Butter",
    ]
    assert len(shop.files) == 1


@pytest.mark.parametrize("operation", ["add", "update", "reactivate"])
async def test_confirmed_effect_after_lost_acknowledgement(shop, operation):
    proposal = {
        "add": line("Bread"),
        "update": line("Tea", "3", "quantity_change", "O1"),
        "reactivate": line("Rice", "", "reactivate", "R1"),
    }[operation]
    preview = await shop.start(proposal, line("Oil"))
    method = (
        shop.client.save_item if operation == "add" else shop.client.batch_update_list
    )
    original = method.side_effect

    async def lose_acknowledgement(*args):
        await original(*args)
        # Match the wrapped timeout reported by the Bring! library.
        raise BringRequestException("connection failed") from TimeoutError()

    method.side_effect = lose_acknowledgement
    response = await shop.owner.submit(preview, rows=[YES, YES])
    result = await response.json()
    assert statuses(result) == ["observed", "pending"]
    assert result["import"]["retryable"] == [1]
    assert len(shop.calls) == 3
    assert actions(shop)[-1][0] == "get_items"
    assert (await shop.owner.submit(result, retry=True, indices=[0])).status == 400
    method.side_effect = original
    final = await (await shop.owner.submit(result, retry=True, indices=[1])).json()
    assert statuses(final) == ["observed", "succeeded"]
    assert final["import"]["state"] == "complete"
    assert len(shop.calls) == 4
    assert len(shop.files) == 1


@pytest.mark.parametrize("matching", [True, False])
async def test_inconclusive_timeout_never_replays_even_with_existing_name(
    hass, entry, shop, monkeypatch, matching
):
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "send_items": matching}
    )
    preview = await shop.start(line("Bread"), line("Tea", "2"), line("Butter"))
    save = shop.client.save_item.side_effect

    async def timeout(*args):
        if args[1] == "Tea":
            await asyncio.Future()
        await save(*args)

    monkeypatch.setattr(importer, "ACTION_TIMEOUT", 0.25)
    shop.client.save_item.side_effect = timeout
    response = await shop.owner.submit(preview, rows=[YES, YES, YES])
    assert response.status == 200
    result = await response.json()
    assert statuses(result) == ["succeeded", "uncertain", "pending"]
    assert result["import"]["retryable"] == [2]
    assert [service for service, _ in actions(shop)].count("get_items") == (
        2 if matching else 0
    )
    assert (await shop.owner.submit(result, retry=True, indices=[1, 2])).status == 400
    final = await (await shop.owner.submit(result, retry=True, indices=[2])).json()
    assert statuses(final) == ["succeeded", "uncertain", "succeeded"]
    assert final["import"]["state"] == "partial"
    assert final["import"]["retryable"] == []
    assert [call.args[1] for call in shop.client.save_item.await_args_list] == [
        "Bread",
        "Tea",
        "Butter",
    ]


async def test_revoked_access_stops_later_rows(hass, shop):
    preview = await shop.start(line("Bread"), line("Butter"))
    save = shop.client.save_item.side_effect
    groups = [g.id for g in shop.owner.user.groups]

    async def revoke(*args):
        await save(*args)
        await hass.auth.async_update_user(shop.owner.user, group_ids=[])

    shop.client.save_item.side_effect = revoke
    assert (await shop.owner.submit(preview, rows=[YES, YES])).status == 403
    assert shop.client.save_item.await_count == 1
    await hass.auth.async_update_user(shop.owner.user, group_ids=groups)
    progress = await (await shop.owner.get(preview["scan_id"])).json()
    assert statuses(progress) == ["succeeded", "failed"]
    assert progress["import"]["retryable"] == [1]


async def test_unresolved_choice_and_duplicate_updates_must_be_resolved(shop):
    preview = await shop.start(line("Tea", "3", "ambiguous", "O1"), line("Oil"))
    for bad in (
        YES,
        {**YES, "confirmed": True},
        {**YES, "target_ref": "O1"},
    ):
        assert (await shop.owner.submit(preview, rows=[bad, YES])).status == 400
    assert len(shop.calls) == 1
    result = await shop.owner.submit(
        preview, rows=[{**YES, "confirmed": True, "target_ref": "NONE"}, YES]
    )
    assert statuses(await result.json()) == ["succeeded", "succeeded"]
    assert [service for service, _ in actions(shop)] == [
        "get_items",
        "add_item",
        "add_item",
    ]


async def test_prior_identical_addition_cannot_confirm_a_later_timeout(shop):
    preview = await shop.start(line("Bread"), line("Bread"))
    save = shop.client.save_item.side_effect

    async def lose_second(*args):
        if shop.client.save_item.await_count == 2:
            raise TimeoutError
        await save(*args)

    shop.client.save_item.side_effect = lose_second
    result = await (await shop.owner.submit(preview, rows=[YES, YES])).json()
    assert statuses(result) == ["succeeded", "uncertain"]
    assert result["import"]["retryable"] == []
    assert result["import"]["counts"]["added"] == 1
    assert (await shop.owner.submit(result, retry=True, indices=[1])).status == 400
    assert shop.client.save_item.await_count == 2


@pytest.mark.parametrize(
    ("http_status", "expected"), [(400, "failed"), (504, "uncertain")]
)
async def test_wrapped_http_errors_and_unavailable_recovery(
    shop, monkeypatch, http_status, expected
):
    preview = await shop.start(line("Oil"))
    reads = []

    async def unavailable(*args):
        reads.append(True)
        raise TimeoutError

    async def reject(*args):
        cause = ClientResponseError(
            SimpleNamespace(real_url="https://example.invalid"), (), status=http_status
        )
        raise BringRequestException("request error") from cause

    monkeypatch.setattr(importer, "async_read_candidates", unavailable)
    shop.client.save_item.side_effect = reject
    result = await (await shop.owner.submit(preview, rows=[YES])).json()
    assert statuses(result) == [expected]
    assert result["import"]["retryable"] == ([0] if expected == "failed" else [])
    assert len(reads) == (expected == "uncertain")
    assert shop.client.save_item.await_count == 1


async def test_unload_during_write_stops_the_batch(hass, entry, shop):
    preview = await shop.start(line("Oil"), line("Tea"))
    entered = asyncio.Event()

    async def pause(*args):
        entered.set()
        await asyncio.Future()

    shop.client.save_item.side_effect = pause
    async with asyncio.timeout(5):
        request = asyncio.create_task(shop.owner.submit(preview, rows=[YES, YES]))
        await entered.wait()
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert (await request).status == 503
    assert shop.client.save_item.await_count == 1
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert (await shop.owner.submit(preview, rows=[YES, YES])).status == 404
