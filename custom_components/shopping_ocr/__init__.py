"""Shared settings, bundled dashboard card and access checks for Shopping OCR."""

from pathlib import Path

from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components.ai_task import AITaskEntityFeature
from homeassistant.components.frontend import add_extra_js_url, remove_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_SUPPORTED_FEATURES, STATE_UNAVAILABLE
from homeassistant.core import Context, HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from . import const
from .api import CardSettingsView, DraftView, ImportView, ScanView
from .const import CONF_AI_TASK, CONF_PROMPT, CONF_SEND_ITEMS, DOMAIN
from .drafts import Drafts

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
CARD = "shopping-ocr-card.js"
CARD_PATH = f"/{DOMAIN}/{CARD}"
REQUIRED_FEATURES = (
    AITaskEntityFeature.GENERATE_DATA | AITaskEntityFeature.SUPPORT_ATTACHMENTS
)


def is_compatible_task(state: State | None) -> bool:
    """A task may have an unknown last-run timestamp until its first use."""
    if state is None or state.domain != "ai_task" or state.state == STATE_UNAVAILABLE:
        return False
    features = state.attributes.get(ATTR_SUPPORTED_FEATURES, 0)
    return (
        isinstance(features, int) and features & REQUIRED_FEATURES == REQUIRED_FEATURES
    )


class ShoppingOCR:
    """Read current options for each new request, even after an options change."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.drafts = Drafts(hass)

    @property
    def prompt(self) -> str:
        return self.entry.options.get(CONF_PROMPT, const.DEFAULT_PROMPT)

    @property
    def task_id(self) -> str:
        return self.entry.options[CONF_AI_TASK]

    @property
    def send_items(self) -> bool:
        return self.entry.options[CONF_SEND_ITEMS]

    async def async_check_access(self, context: Context, list_id: str) -> str:
        """Check the current caller and destination, then return the selected task."""
        task_id = self.task_id
        user = (
            await self.hass.auth.async_get_user(context.user_id)
            if context.user_id
            else None
        )
        if (
            not user
            or not user.is_active
            or not user.permissions.check_entity(task_id, POLICY_CONTROL)
            or not user.permissions.check_entity(list_id, POLICY_READ)
            or not user.permissions.check_entity(list_id, POLICY_CONTROL)
        ):
            raise Unauthorized(context=context)
        if not is_compatible_task(self.hass.states.get(task_id)):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="task_unavailable"
            )
        entity = er.async_get(self.hass).async_get(list_id)
        state = self.hass.states.get(list_id)
        if (
            entity is None
            or entity.platform != "bring"
            or state is None
            or state.domain != "todo"
            or state.state == STATE_UNAVAILABLE
        ):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="list_unavailable"
            )
        return task_id


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register routes once. Each request looks up the current loaded entry."""
    bundle = Path(__file__).parent / "www" / CARD
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_PATH, str(bundle), False)]
    )
    hass.http.register_view(CardSettingsView)
    hass.http.register_view(ScanView)
    hass.http.register_view(DraftView)
    hass.http.register_view(ImportView)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry[ShoppingOCR]
) -> None:
    """Allow dependent entities to become available after startup."""
    entry.runtime_data = ShoppingOCR(hass, entry)
    version = (await async_get_integration(hass, DOMAIN)).version
    url = f"{CARD_PATH}?v={version}"
    add_extra_js_url(hass, url)
    entry.async_on_unload(lambda: remove_extra_js_url(hass, url))


async def async_unload_entry(
    hass: HomeAssistant, entry: ConfigEntry[ShoppingOCR]
) -> None:
    """Core cancels the entry's background scans and releases runtime_data."""
    entry.runtime_data.drafts.clear()
