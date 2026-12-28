"""Configure the shared AI task and recognition preferences in Home Assistant."""

from time import time
from typing import Any

import probatio
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from . import const, is_compatible_task
from .const import (
    CONF_AI_TASK,
    CONF_LOG_FIELDS_UNTIL,
    CONF_PROMPT,
    CONF_SEND_ITEMS,
    DOMAIN,
)


def _available_tasks(hass: HomeAssistant) -> list[str]:
    return sorted(
        state.entity_id
        for state in hass.states.async_all("ai_task")
        if is_compatible_task(state)
    )


def _settings_schema(tasks: list[str], send_items: bool) -> probatio.Schema:
    return probatio.Schema(
        {
            probatio.Required(CONF_AI_TASK): selector.EntitySelector(
                selector.EntitySelectorConfig(include_entities=tasks)
            ),
            probatio.Required(
                CONF_SEND_ITEMS, default=send_items
            ): selector.BooleanSelector(),
        }
    )


class ShoppingOCRConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create the single shared configuration."""

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return ShoppingOCROptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        tasks = _available_tasks(self.hass)
        if not tasks:
            return self.async_abort(reason="no_task")
        if user_input is not None and user_input[CONF_AI_TASK] in tasks:
            return self.async_create_entry(
                title="Shopping OCR", data={}, options=user_input
            )
        return self.async_show_form(
            step_id="user",
            data_schema=_settings_schema(tasks, True),
            errors={CONF_AI_TASK: "invalid_task"} if user_input else {},
        )


class ShoppingOCROptionsFlow(OptionsFlow):
    """Change one group of settings without overwriting the others."""

    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="init", menu_options=["settings", "prompt", "reset", "diagnostics"]
        )

    async def async_step_diagnostics(self, user_input=None) -> ConfigFlowResult:
        """Only an explicit opt-in permits recording rejected item values."""
        options = dict(self.config_entry.options)
        if user_input is not None:
            if user_input["log_fields"]:
                options[CONF_LOG_FIELDS_UNTIL] = time() + 24 * 60 * 60
            else:
                options.pop(CONF_LOG_FIELDS_UNTIL, None)
            return self.async_create_entry(data=options)
        active = options.get(CONF_LOG_FIELDS_UNTIL, 0) > time()
        return self.async_show_form(
            step_id="diagnostics",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        "log_fields", default=active
                    ): selector.BooleanSelector()
                }
            ),
        )

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        tasks = _available_tasks(self.hass)
        if not tasks:
            return self.async_abort(reason="no_task")
        options = self.config_entry.options
        if user_input is not None and user_input[CONF_AI_TASK] in tasks:
            return self.async_create_entry(data={**options, **user_input})
        current = options[CONF_AI_TASK]
        schema = _settings_schema(tasks, options[CONF_SEND_ITEMS])
        if current in tasks:
            schema = self.add_suggested_values_to_schema(
                schema, {CONF_AI_TASK: current}
            )
        return self.async_show_form(
            step_id="settings",
            data_schema=schema,
            errors={CONF_AI_TASK: "invalid_task"}
            if user_input or current not in tasks
            else {},
        )

    async def async_step_prompt(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        options = self.config_entry.options
        if user_input is not None and (prompt := user_input[CONF_PROMPT].strip()):
            updated = dict(options)
            if prompt == const.DEFAULT_PROMPT:
                updated.pop(CONF_PROMPT, None)
            else:
                updated[CONF_PROMPT] = prompt
            return self.async_create_entry(data=updated)
        return self.async_show_form(
            step_id="prompt",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_PROMPT,
                        default=options.get(CONF_PROMPT, const.DEFAULT_PROMPT),
                    ): selector.TextSelector(
                        selector.TextSelectorConfig(multiline=True)
                    ),
                }
            ),
            errors={CONF_PROMPT: "empty_prompt"} if user_input else {},
        )

    async def async_step_reset(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            updated = dict(self.config_entry.options)
            updated.pop(CONF_PROMPT, None)
            return self.async_create_entry(data=updated)
        return self.async_show_form(step_id="reset", data_schema=probatio.Schema({}))
