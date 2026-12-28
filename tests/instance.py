"""Boot a disposable Core with synthetic providers and no real accounts."""

from contextlib import asynccontextmanager
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from unittest.mock import AsyncMock, patch

from bring_api import Bring, BringItemOperation
from homeassistant import bootstrap, config_entries, loader
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.components import ai_task, bring, http, onboarding
from homeassistant.components.ai_task import AITaskEntityFeature as Feature
from homeassistant.components.ai_task.const import DATA_COMPONENT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.shopping_ocr.const import DOMAIN

VISION = Feature.GENERATE_DATA | Feature.SUPPORT_ATTACHMENTS


class SyntheticTask(ai_task.AITaskEntity):
    """Provide deterministic local responses through the real AI Task platform."""

    def __init__(self, name, features):
        self._attr_name = name
        self._attr_unique_id = name
        self._attr_supported_features = features

    async def _async_generate_data(self, task, chat_log):
        return ai_task.GenDataTaskResult(
            conversation_id=chat_log.conversation_id, data={"lines": []}
        )


def simulated_bring(*, second_list=False):
    """Replace only the remote client, leaving HA's Bring! entities intact."""
    client = AsyncMock(spec=Bring)
    client.load_lists.return_value = SimpleNamespace(
        lists=[SimpleNamespace(listUuid="demo", name="Practice")]
    )
    client.get_activity.return_value = SimpleNamespace(timeline=[])
    client.get_all_user_settings.return_value = SimpleNamespace(userlistsettings=[])
    client.get_list.return_value = SimpleNamespace(
        status=SimpleNamespace(value="REGISTERED"),
        items=SimpleNamespace(
            purchase=[
                SimpleNamespace(
                    uuid="a", itemId="Tea", specification="2", attributes=[]
                )
            ],
            recently=[
                SimpleNamespace(
                    uuid="b", itemId="Rice", specification="1 kg", attributes=[]
                )
            ],
        ),
    )
    lists = {"demo": client.get_list.return_value}
    if second_list:
        # Match the browser demo to the handwritten test fixture.
        milk = lists["demo"].items.purchase[0]
        milk.itemId = "Milch"
        milk.specification = "2 Lactose"
        lists["demo"].items.recently[0].itemId = "Möhren"
        client.load_lists.return_value.lists.append(
            SimpleNamespace(listUuid="weekend", name="Weekend")
        )
        lists["weekend"] = SimpleNamespace(
            status=SimpleNamespace(value="REGISTERED"),
            items=SimpleNamespace(purchase=[], recently=[]),
        )
        client.get_list.side_effect = lists.__getitem__

    async def save(list_id, name, description, uid):
        assert uid
        items = lists[list_id].items
        items.purchase.append(
            SimpleNamespace(
                uuid=uid, itemId=name, specification=description, attributes=[]
            )
        )

    async def update(list_id, item, operation):
        assert operation == BringItemOperation.ADD
        items = lists[list_id].items
        current = next(
            row for row in items.purchase + items.recently if row.uuid == item["uuid"]
        )
        assert current.itemId == item["itemId"]
        current.specification = item["spec"]
        if current in items.recently:
            items.recently.remove(current)
            items.purchase.append(current)

    client.save_item.side_effect = save
    client.batch_update_list.side_effect = update
    return client


@asynccontextmanager
async def instance(config_dir: Path, *, port: int | None = None, recorder=False):
    """Boot a disposable Core, allowing a restart in the same test directory."""
    hass = HomeAssistant(str(config_dir))
    loader.async_setup(hass)
    hass.config.skip_pip = True
    config = {"http": {"server_host": ["127.0.0.1"]}}
    domains = {"ai_task"}
    if recorder:
        domains.add("recorder")
    if port is not None:
        config["http"]["server_port"] = port
        domains.update({"frontend", "brands", "labs", "logger", "recorder"})
    with (
        patch.object(bring, "async_get_clientsession", return_value=None),
        patch.object(
            bring, "Bring", return_value=simulated_bring(second_list=port is not None)
        ),
    ):
        try:
            with (
                patch.object(bootstrap, "DEFAULT_INTEGRATIONS", domains),
                patch.object(http, "async_get_source_ip", return_value="127.0.0.1"),
                patch.object(
                    onboarding.OnboardingStorage,
                    "async_load",
                    return_value={"done": list(onboarding.STEPS)},
                ),
            ):
                if await bootstrap.async_from_config_dict(config, hass) is not hass:
                    raise RuntimeError("Core initialization failed")

            if not any(user.is_owner for user in await hass.auth.async_get_users()):
                await hass.auth.async_create_user(
                    "Local owner", group_ids=[GROUP_ID_ADMIN]
                )
                for name in ("Shopper A", "Shopper B"):
                    await hass.auth.async_create_user(name, group_ids=[GROUP_ID_USER])

            await hass.data[DATA_COMPONENT].async_add_entities(
                [
                    SyntheticTask("Practice Vision", VISION),
                    SyntheticTask("Second Vision", VISION | Feature.GENERATE_IMAGE),
                    SyntheticTask("Text Only", Feature.GENERATE_DATA),
                    SyntheticTask(
                        "Evaluate Only", Feature.EVALUATE | Feature.SUPPORT_ATTACHMENTS
                    ),
                ]
            )
            if existing := hass.config_entries.async_entries("bring"):
                (entry,) = existing
            else:
                entry = config_entries.ConfigEntry(
                    domain="bring",
                    title="Practice list",
                    version=1,
                    minor_version=1,
                    data={"email": "demo@example.invalid", "password": ""},
                    options={},
                    unique_id="practice",
                    source=config_entries.SOURCE_USER,
                    discovery_keys=MappingProxyType({}),
                    subentries_data=None,
                )
                await hass.config_entries.async_add(entry)
            assert entry.state is config_entries.ConfigEntryState.LOADED
            await hass.async_start()
            await hass.async_block_till_done()
            yield hass
        finally:
            await hass.async_stop(force=True)


async def configure(hass):
    form = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"ai_task": "ai_task.practice_vision"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY, result
    entry = result["result"]
    await hass.async_block_till_done()
    assert entry.state is config_entries.ConfigEntryState.LOADED
    return entry
