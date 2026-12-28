"""Boot isolated Core instances without binding Home Assistant's usual port."""

import tempfile
from unittest.mock import AsyncMock

import pytest
from homeassistant.components.http import HomeAssistantHTTP

from .instance import configure, instance
from .photos import authenticated_shoppers


@pytest.fixture
def config_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    for method in ("async_bind", "start", "stop"):
        monkeypatch.setattr(HomeAssistantHTTP, method, AsyncMock())
    return tmp_path


@pytest.fixture
async def hass(config_dir):
    async with instance(config_dir) as hass:
        yield hass


@pytest.fixture
async def entry(hass):
    return await configure(hass)


@pytest.fixture
async def shoppers(hass, entry):
    async with authenticated_shoppers(hass) as users:
        yield users
