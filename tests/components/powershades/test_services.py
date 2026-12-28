"""Tests for the PowerShades services."""

from unittest.mock import AsyncMock

import pytest
from homeassistant.auth.models import User
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from pyowershades import (
    GET_SHADE_NAME_PAYLOAD,
    OP_GET_SERIAL,
    OP_GET_SHADE_NAME,
    OP_SET_SERVER_HOSTNAME,
    PowerShadesTimeoutError,
    build_set_name_payload,
    build_set_server_hostname_payload,
)
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.powershades import _server_hostname_issue_id
from custom_components.powershades.const import DOMAIN, TRUSTED_SERVER_HOSTNAMES

from .conftest import serial_packet, shade_name_packet

ENTITY_ID = "cover.powershade_bedroom_shade"


async def test_set_server_hostname_calls_coordinator(
    hass: HomeAssistant, config_entry
) -> None:
    """The service sends the write and confirmation read through the
    coordinator, like calling async_set_server_hostname directly."""
    coordinator = config_entry.runtime_data

    async def fake_request(op, payload=b"", timeout=None, retries=None):
        if op == OP_GET_SERIAL:
            return serial_packet(server_hostname="dashboard.powershades.com")
        return b""

    coordinator.connection.async_request = AsyncMock(side_effect=fake_request)

    await hass.services.async_call(
        DOMAIN,
        "set_server_hostname",
        {"entity_id": ENTITY_ID, "hostname": "dashboard.powershades.com"},
        blocking=True,
    )

    coordinator.connection.async_request.assert_any_call(
        OP_SET_SERVER_HOSTNAME,
        build_set_server_hostname_payload("dashboard.powershades.com"),
    )
    assert coordinator.server_hostname == "dashboard.powershades.com"


@pytest.mark.parametrize(
    "hostname",
    [
        "",
        "   ",
        "a" * 121,
        "not-ascii-é",
        "cloudserver.powershades.com/",
        "https://cloudserver.powershades.com",
        "cloudserver.powershades.com:443",
        "cloudserver powershades.com",
    ],
)
async def test_set_server_hostname_rejects_invalid_input(
    hass: HomeAssistant, config_entry, hostname: str
) -> None:
    """Empty, over-length, non-ASCII, or non-hostname values (a URL, a
    trailing slash, a port, spaces) are rejected before anything is sent
    to the device."""
    coordinator = config_entry.runtime_data
    coordinator.connection.async_request.reset_mock()

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "set_server_hostname",
            {"entity_id": ENTITY_ID, "hostname": hostname},
            blocking=True,
        )

    coordinator.connection.async_request.assert_not_called()


async def test_set_server_hostname_clears_untrusted_repair_issue(
    hass: HomeAssistant, config_entry
) -> None:
    """Correcting the hostname via the service clears the
    untrusted-server-hostname repair issue right away, not just on the
    next reload - this is the whole point of the service."""
    coordinator = config_entry.runtime_data
    coordinator.server_hostname = "evil.example.com"
    from custom_components.powershades import _async_check_server_hostname

    _async_check_server_hostname(hass, config_entry, coordinator)
    await hass.async_block_till_done()

    issue_registry = ir.async_get(hass)
    issue_id = _server_hostname_issue_id(config_entry, "evil.example.com")
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is not None

    async def fake_request(op, payload=b"", timeout=None, retries=None):
        if op == OP_GET_SERIAL:
            return serial_packet(server_hostname=TRUSTED_SERVER_HOSTNAMES["Gen 1"])
        return b""

    coordinator.connection.async_request = AsyncMock(side_effect=fake_request)

    await hass.services.async_call(
        DOMAIN,
        "set_server_hostname",
        {"entity_id": ENTITY_ID, "hostname": TRUSTED_SERVER_HOSTNAMES["Gen 1"]},
        blocking=True,
    )

    assert issue_registry.async_get_issue(DOMAIN, issue_id) is None


async def test_set_server_hostname_requires_admin(
    hass: HomeAssistant, config_entry, hass_read_only_user: User
) -> None:
    """A non-admin user can't redirect a shade's cloud connection."""
    coordinator = config_entry.runtime_data
    coordinator.connection.async_request = AsyncMock()

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "set_server_hostname",
            {"entity_id": ENTITY_ID, "hostname": "dashboard.powershades.com"},
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )

    coordinator.connection.async_request.assert_not_called()


def fake_name_device(stored: str, *, keeps_name: bool = False):
    """Return an async_request side effect that stores the shade's name,
    or ignores the write when keeps_name is set."""
    state = {"name": stored, "writes": 0}

    async def fake_request(op, payload=b"", timeout=None, retries=None):
        if op == OP_GET_SHADE_NAME and payload != GET_SHADE_NAME_PAYLOAD:
            state["writes"] += 1
            if not keeps_name:
                state["name"] = next(
                    name
                    for name in state["candidates"]
                    if build_set_name_payload(name) == payload
                )
        return shade_name_packet(state["name"])

    return fake_request, state


def name_in_home_assistant(hass: HomeAssistant, entry, name: str | None) -> None:
    """Give the shade's device a name the way the UI does."""
    registry = dr.async_get(hass)
    device = registry.async_get_device_by_identifier(
        (DOMAIN, entry.entry_id), entry.entry_id
    )
    registry.async_update_device(device.id, name_by_user=name)


async def sync_names(hass: HomeAssistant, data: dict | None = None):
    """Call the sync_shade_names action."""
    return await hass.services.async_call(
        DOMAIN, "sync_shade_names", data or {}, blocking=True, return_response=True
    )


@pytest.fixture
async def second_entry(hass: HomeAssistant, config_entry) -> MockConfigEntry:
    """Set up a second shade next to the first one."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="PowerShade Second",
        data={"ip": "192.168.1.51", "serial": 678, "name": "Second", "model": 1},
        unique_id="678",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.mark.parametrize("data", [{}, {"entity_id": ENTITY_ID}])
@pytest.mark.parametrize(
    ("ha_name", "expected"),
    [
        ("Kitchen Left", "Kitchen Left"),
        (" Sam\u2019s \u201croom\u201d ", 'Sam\'s "room"'),
    ],
)
async def test_sync_shade_names_renames(
    hass: HomeAssistant, config_entry, data, ha_name: str, expected: str
) -> None:
    """The Home Assistant name is written to the shade, with curly quotes
    straightened, and stays as it was in Home Assistant."""
    fake_request, state = fake_name_device("PoE Shade")
    state["candidates"] = [expected]
    config_entry.runtime_data.connection.async_request = fake_request
    name_in_home_assistant(hass, config_entry, ha_name)

    assert await sync_names(hass, data) == {
        "renamed": [expected],
        "unchanged": [],
        "not_named": [],
    }
    assert state["name"] == expected
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, config_entry.entry_id), config_entry.entry_id
    )
    assert device.name_by_user == ha_name


async def test_sync_shade_names_skips(
    hass: HomeAssistant, config_entry, second_entry
) -> None:
    """Nothing is written to a shade that already has the name, or to one
    that was never named in Home Assistant."""
    first_request, first = fake_name_device("Kitchen Left")
    second_request, second = fake_name_device("PoE Shade")
    config_entry.runtime_data.connection.async_request = first_request
    second_entry.runtime_data.connection.async_request = second_request
    name_in_home_assistant(hass, config_entry, "Kitchen Left")

    assert await sync_names(hass) == {
        "renamed": [],
        "unchanged": ["Kitchen Left"],
        "not_named": ["PowerShade Second"],
    }
    assert first["writes"] == second["writes"] == 0


@pytest.mark.parametrize("problem", ["timeout", "keeps_name", "invalid", "not_loaded"])
async def test_sync_shade_names_continues_after_failure(
    hass: HomeAssistant, config_entry, second_entry, problem: str
) -> None:
    """A shade that fails is named in the error, and the next one is still
    renamed."""
    first_request, first = fake_name_device("PoE Shade", keeps_name=True)
    if problem == "timeout":
        first_request = AsyncMock(side_effect=PowerShadesTimeoutError)
    config_entry.runtime_data.connection.async_request = first_request
    bad_name = "Caf\u00e9" if problem == "invalid" else "Kitchen Left"
    name_in_home_assistant(hass, config_entry, bad_name)
    if problem == "not_loaded":
        await hass.config_entries.async_unload(config_entry.entry_id)

    second_request, second = fake_name_device("PoE Shade")
    second["candidates"] = ["Kitchen Right"]
    second_entry.runtime_data.connection.async_request = second_request
    name_in_home_assistant(hass, second_entry, "Kitchen Right")

    with pytest.raises(HomeAssistantError) as err:
        await sync_names(hass)

    assert err.value.translation_key == "sync_names_failed"
    assert err.value.translation_placeholders == {"shades": bad_name}
    assert first["writes"] == (1 if problem == "keeps_name" else 0)
    assert second["name"] == "Kitchen Right"


async def test_sync_shade_names_only_picked_shades(
    hass: HomeAssistant, config_entry, second_entry
) -> None:
    """With entities given, other shades are left alone."""
    first_request, first = fake_name_device("PoE Shade")
    first["candidates"] = ["Kitchen Left"]
    config_entry.runtime_data.connection.async_request = first_request
    second_request, second = fake_name_device("PoE Shade")
    second_entry.runtime_data.connection.async_request = second_request
    name_in_home_assistant(hass, config_entry, "Kitchen Left")
    name_in_home_assistant(hass, second_entry, "Kitchen Right")

    result = await sync_names(hass, {"entity_id": [ENTITY_ID]})

    assert result["renamed"] == ["Kitchen Left"]
    assert second["writes"] == 0


async def test_sync_shade_names_rejects_other_entities(
    hass: HomeAssistant, config_entry
) -> None:
    """An entity from elsewhere stops the action before any write."""
    with pytest.raises(ServiceValidationError):
        await sync_names(hass, {"entity_id": [ENTITY_ID, "cover.garage"]})
