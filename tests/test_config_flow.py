"""Verify setup, settings and lifecycle through Core's flow managers."""

import json
from pathlib import Path
from time import time

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Context
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers.translation import async_get_translations

from custom_components.shopping_ocr import const
from custom_components.shopping_ocr.const import DOMAIN

PRIMARY = "ai_task.practice_vision"
SECOND = "ai_task.second_vision"
LIST = "todo.practice"


async def start(hass):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )


async def open_option(hass, entry, step):
    manager = hass.config_entries.options
    menu = await manager.async_init(entry.entry_id)
    assert menu["type"] is FlowResultType.MENU
    assert set(menu["menu_options"]) == {"settings", "prompt", "reset", "diagnostics"}
    return await manager.async_configure(menu["flow_id"], {"next_step_id": step})


async def save_option(hass, entry, step, data):
    form = await open_option(hass, entry, step)
    result = await hass.config_entries.options.async_configure(form["flow_id"], data)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    return result


async def test_task_filter_and_lost_capabilities(hass):
    form = await start(hass)
    schema = form["data_schema"]
    assert schema.schema["ai_task"].config["include_entities"] == [PRIMARY, SECOND]
    assert schema({"ai_task": PRIMARY})["send_items"] is True
    # A task that has never been run has state "unknown" and is still eligible.
    assert hass.states.get(PRIMARY).state == "unknown"
    hass.states.async_set(PRIMARY, "unknown", {"supported_features": 1})
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"ai_task": PRIMARY}
    )
    assert result["errors"] == {"ai_task": "invalid_task"}
    assert not hass.config_entries.async_entries(DOMAIN)
    hass.states.async_set(SECOND, STATE_UNAVAILABLE)
    assert (await start(hass))["reason"] == "no_task"


async def test_lifecycle_and_task_change(hass, entry):
    assert entry.runtime_data.send_items is True
    assert entry.runtime_data.prompt == const.DEFAULT_PROMPT
    assert (await start(hass))["reason"] == "single_instance_allowed"
    await save_option(hass, entry, "settings", {"ai_task": SECOND, "send_items": False})
    assert not entry.runtime_data.send_items
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert not hasattr(entry, "runtime_data")
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert entry.options == {"ai_task": SECOND, "send_items": False}
    assert entry.state is ConfigEntryState.LOADED


async def test_matching_opt_out_at_setup(hass):
    form = await start(hass)
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"ai_task": SECOND, "send_items": False}
    )
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.runtime_data.send_items is False
    settings = await open_option(hass, entry, "settings")
    assert settings["data_schema"]({"ai_task": SECOND})["send_items"] is False
    hass.states.async_set(PRIMARY, STATE_UNAVAILABLE)
    result = await hass.config_entries.options.async_configure(
        settings["flow_id"], {"ai_task": PRIMARY, "send_items": True}
    )
    assert result["errors"] == {"ai_task": "invalid_task"}
    assert entry.options == {"ai_task": SECOND, "send_items": False}


async def test_prompt_upgrade_cancel_and_reset(hass, entry, monkeypatch):
    assert "prompt" not in entry.options
    monkeypatch.setattr(const, "DEFAULT_PROMPT", "New bundled version")
    await hass.config_entries.async_reload(entry.entry_id)
    assert entry.runtime_data.prompt == "New bundled version"
    form = await open_option(hass, entry, "prompt")
    assert form["data_schema"].schema["prompt"].config["multiline"]
    assert form["data_schema"]({})["prompt"] == "New bundled version"
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"prompt": "  "}
    )
    assert result["errors"] == {"prompt": "empty_prompt"}
    custom = "Keep the original units.\nPreserve accents."
    await hass.config_entries.options.async_configure(
        form["flow_id"], {"prompt": custom}
    )
    await save_option(hass, entry, "settings", {"ai_task": SECOND, "send_items": False})
    monkeypatch.setattr(const, "DEFAULT_PROMPT", "Latest bundled version")
    await hass.config_entries.async_reload(entry.entry_id)
    assert entry.runtime_data.prompt == custom
    reset = await open_option(hass, entry, "reset")
    hass.config_entries.options.async_abort(reset["flow_id"])
    assert entry.runtime_data.prompt == custom
    await save_option(hass, entry, "reset", {})
    assert entry.runtime_data.prompt == "Latest bundled version"
    assert entry.options == {"ai_task": SECOND, "send_items": False}
    await save_option(hass, entry, "prompt", {"prompt": const.DEFAULT_PROMPT})
    assert "prompt" not in entry.options


async def test_access_revocation(hass, entry):
    user = next(
        user for user in await hass.auth.async_get_users() if user.name == "Shopper A"
    )
    context = Context(user_id=user.id)
    check = entry.runtime_data.async_check_access
    assert await check(context, LIST) == PRIMARY
    await hass.auth.async_update_user(user, group_ids=[])
    with pytest.raises(Unauthorized):
        await check(context, LIST)
    with pytest.raises(Unauthorized):
        await check(Context(), LIST)


async def test_temporary_field_logging_is_opt_in(hass, entry, monkeypatch):
    original = dict(entry.options)
    form = await open_option(hass, entry, "diagnostics")
    assert form["data_schema"]({}) == {"log_fields": False}
    hass.config_entries.options.async_abort(form["flow_id"])
    before = time()
    await save_option(hass, entry, "diagnostics", {"log_fields": True})
    until = entry.options["log_fields_until"]
    assert before + 86400 <= until <= time() + 86400
    assert entry.options == {**original, "log_fields_until": until}
    await hass.config_entries.async_reload(entry.entry_id)
    with monkeypatch.context() as patch:
        patch.setattr("custom_components.shopping_ocr.config_flow.time", lambda: until)
        expired = await open_option(hass, entry, "diagnostics")
        assert expired["data_schema"]({}) == {"log_fields": False}
        hass.config_entries.options.async_abort(expired["flow_id"])
    form = await open_option(hass, entry, "diagnostics")
    assert form["data_schema"]({}) == {"log_fields": True}
    await hass.config_entries.options.async_configure(
        form["flow_id"], {"log_fields": False}
    )
    assert entry.options == original


async def test_disabled_user_loses_access(hass, entry):
    user = next(
        user for user in await hass.auth.async_get_users() if user.name == "Shopper B"
    )
    context = Context(user_id=user.id)
    await hass.auth.async_update_user(user, is_active=False)
    with pytest.raises(Unauthorized):
        await entry.runtime_data.async_check_access(context, LIST)


async def test_unavailable_task_or_list_never_switches_target(hass, entry):
    user = next(
        user for user in await hass.auth.async_get_users() if user.name == "Shopper B"
    )
    context = Context(user_id=user.id)
    check = entry.runtime_data.async_check_access
    hass.states.async_set("todo.other", "0")
    for list_id in ("todo.other", "todo.missing", LIST):
        if list_id == LIST:
            hass.states.async_set(LIST, STATE_UNAVAILABLE)
        with pytest.raises(HomeAssistantError) as error:
            await check(context, list_id)
        assert error.value.translation_key == "list_unavailable"
    hass.states.async_set(PRIMARY, STATE_UNAVAILABLE)
    with pytest.raises(HomeAssistantError) as error:
        await check(context, LIST)
    assert error.value.translation_key == "task_unavailable"
    assert entry.options["ai_task"] == PRIMARY
    form = await open_option(hass, entry, "settings")
    assert form["errors"] == {"ai_task": "invalid_task"}


async def test_translations(hass, entry):
    component = Path(const.__file__).parent
    source = json.loads((component / "strings.json").read_text())

    def keys(tree):
        return {
            k: keys(v) if isinstance(v, dict) else bool(v.strip())
            for k, v in tree.items()
        }

    for locale, button in (("en", "Restore default"), ("de", "Wiederherstellen")):
        content = json.loads(
            (component / "translations" / f"{locale}.json").read_text()
        )
        assert keys(source) == keys(content)
        if locale == "en":
            assert source == content
        texts = await async_get_translations(hass, locale, "options", [DOMAIN])
        assert texts["component.shopping_ocr.options.step.reset.submit"] == button
        prefix = "component.shopping_ocr.options.step.diagnostics"
        assert "24" in texts[f"{prefix}.data.log_fields"]
        warning = texts[f"{prefix}.data_description.log_fields"]
        assert "Bring!" in warning
        assert ("all users" if locale == "en" else "aller Nutzer") in warning
