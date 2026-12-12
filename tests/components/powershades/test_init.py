"""Tests for setting up and unloading the PowerShades integration."""

import struct
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from pyowershades import (
    OP_DISABLES,
    OP_GET_DEBUG_INFO,
    OP_GET_DEVICE_ID,
    OP_GET_SERIAL,
    OP_GET_STATUS,
    OP_POE_MOTOR_PARAMS,
    PowerShadesConnection,
    PowerShadesTimeoutError,
    build_packet,
)
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.powershades import _server_hostname_issue_id
from custom_components.powershades.const import DOMAIN, TRUSTED_SERVER_HOSTNAMES
from custom_components.powershades.coordinator import PowerShadesCoordinator

from .conftest import (
    TEST_IP,
    TEST_NAME,
    TEST_SERIAL,
    debug_info_packet,
    device_id_packet,
    motor_params_packet,
    serial_packet,
    status_packet,
)


async def test_setup_entry_success(hass: HomeAssistant, config_entry) -> None:
    """A working device sets up successfully with a coordinator and entities."""
    assert config_entry.state is ConfigEntryState.LOADED
    assert isinstance(config_entry.runtime_data, PowerShadesCoordinator)
    assert config_entry.runtime_data.data.position == 50

    assert len(hass.states.async_all("cover")) == 1
    assert len(hass.states.async_all("button")) > 0


async def test_setup_entry_not_ready(hass: HomeAssistant) -> None:
    """The entry retries setup if the device doesn't respond."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"ip": TEST_IP, "serial": TEST_SERIAL, "name": TEST_NAME, "model": 1},
        unique_id=str(TEST_SERIAL),
    )
    entry.add_to_hass(hass)

    async def fake_request(op, payload=b"", timeout=None, retries=None):
        raise PowerShadesTimeoutError("no reply")

    with (
        patch.object(PowerShadesConnection, "async_connect", AsyncMock()),
        patch.object(
            PowerShadesConnection,
            "async_request",
            AsyncMock(side_effect=fake_request),
        ),
        patch.object(PowerShadesConnection, "close") as mock_close,
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_RETRY
    mock_close.assert_called_once()


async def test_unload_entry(hass: HomeAssistant, config_entry) -> None:
    """Unloading the entry unloads platforms and closes the connection."""
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.NOT_LOADED

    cover_states = hass.states.async_all("cover")
    assert len(cover_states) == 1
    assert cover_states[0].state == "unavailable"

    PowerShadesConnection.close.assert_called_once()


async def test_setup_entry_fills_in_missing_model(hass: HomeAssistant) -> None:
    """A first-time setup with no stored model backfills it."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"ip": TEST_IP, "serial": TEST_SERIAL, "name": TEST_NAME},
        unique_id=str(TEST_SERIAL),
    )
    entry.add_to_hass(hass)

    # model, pad, pad, direction, serial low, serial high, dhcp_enabled
    serial_payload = struct.pack("<BBBBIIB", 1, 0, 0, 0, TEST_SERIAL, 0, 0)
    serial_payload += b"\x00" * (24 - 8 - len(serial_payload))
    serial_packet = build_packet(OP_GET_SERIAL, payload=serial_payload)

    async def fake_request(op, payload=b"", timeout=None, retries=None):
        if op == OP_GET_STATUS:
            return status_packet()
        if op == OP_GET_SERIAL:
            return serial_packet
        if op == OP_GET_DEBUG_INFO:
            return debug_info_packet()
        return build_packet(op)

    with (
        patch.object(PowerShadesConnection, "async_connect", AsyncMock()),
        patch.object(
            PowerShadesConnection,
            "async_request",
            AsyncMock(side_effect=fake_request),
        ),
        patch.object(PowerShadesConnection, "close"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.data["model"] == 1


async def test_setup_entry_fetches_firmware_version(hass: HomeAssistant) -> None:
    """Setup fetches the active bank's firmware revision, not persisted."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"ip": TEST_IP, "serial": TEST_SERIAL, "name": TEST_NAME, "model": 1},
        unique_id=str(TEST_SERIAL),
    )
    entry.add_to_hass(hass)

    device_id_reply = device_id_packet(low_rev=97, high_rev=109, status_bits=2)

    async def fake_request(op, payload=b"", timeout=None, retries=None):
        if op == OP_GET_STATUS:
            return status_packet()
        if op == OP_GET_DEVICE_ID:
            return device_id_reply
        if op == OP_GET_DEBUG_INFO:
            return debug_info_packet()
        return build_packet(op)

    with (
        patch.object(PowerShadesConnection, "async_connect", AsyncMock()),
        patch.object(
            PowerShadesConnection,
            "async_request",
            AsyncMock(side_effect=fake_request),
        ),
        patch.object(PowerShadesConnection, "close"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    coordinator = entry.runtime_data
    assert coordinator.firmware_version == "109"
    assert coordinator.device_info["sw_version"] == "109"
    assert coordinator.hw_version == "Gen 1"
    assert coordinator.device_info["hw_version"] == "Gen 1"


@pytest.mark.parametrize(
    ("model_version", "expected_hw_version"),
    [
        (0, "Gen 1"),
        (2, "Gen 2"),
        # Config.NET treats anything but 2 as Gen 1.
        (5, "Gen 1"),
    ],
)
async def test_setup_entry_fetches_hw_version(
    hass: HomeAssistant, model_version: int, expected_hw_version: str
) -> None:
    """Setup derives the hardware generation from Get Device ID's
    model_version the way Config.NET does: 2 is Gen 2, anything else
    Gen 1."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"ip": TEST_IP, "serial": TEST_SERIAL, "name": TEST_NAME, "model": 1},
        unique_id=str(TEST_SERIAL),
    )
    entry.add_to_hass(hass)

    device_id_reply = device_id_packet(model_version=model_version)

    async def fake_request(op, payload=b"", timeout=None, retries=None):
        if op == OP_GET_STATUS:
            return status_packet()
        if op == OP_GET_DEVICE_ID:
            return device_id_reply
        if op == OP_GET_DEBUG_INFO:
            return debug_info_packet()
        return build_packet(op)

    with (
        patch.object(PowerShadesConnection, "async_connect", AsyncMock()),
        patch.object(
            PowerShadesConnection,
            "async_request",
            AsyncMock(side_effect=fake_request),
        ),
        patch.object(PowerShadesConnection, "close"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    coordinator = entry.runtime_data
    assert coordinator.hw_version == expected_hw_version


async def test_setup_entry_warns_on_rf_gateway(hass: HomeAssistant) -> None:
    """A device that identifies as an RF Gateway raises a repair issue."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"ip": TEST_IP, "serial": TEST_SERIAL, "name": TEST_NAME, "model": 100},
        unique_id=str(TEST_SERIAL),
    )
    entry.add_to_hass(hass)

    async def fake_request(op, payload=b"", timeout=None, retries=None):
        if op == OP_GET_STATUS:
            return status_packet()
        if op == OP_GET_DEBUG_INFO:
            return debug_info_packet()
        return build_packet(op)

    with (
        patch.object(PowerShadesConnection, "async_connect", AsyncMock()),
        patch.object(
            PowerShadesConnection,
            "async_request",
            AsyncMock(side_effect=fake_request),
        ),
        patch.object(PowerShadesConnection, "close"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    issue_registry = ir.async_get(hass)
    issue = issue_registry.async_get_issue(
        DOMAIN, f"rf_gateway_unsupported_{entry.entry_id}"
    )
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.WARNING
    assert not issue.is_fixable


async def test_setup_entry_no_rf_gateway_issue_for_poe_shade(
    hass: HomeAssistant, config_entry
) -> None:
    """A normal PoE Shade never gets the RF Gateway repair issue."""
    issue_registry = ir.async_get(hass)
    assert (
        issue_registry.async_get_issue(
            DOMAIN, f"rf_gateway_unsupported_{config_entry.entry_id}"
        )
        is None
    )


async def test_unload_entry_clears_rf_gateway_issue(hass: HomeAssistant) -> None:
    """Unloading an RF Gateway entry clears its repair issue."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"ip": TEST_IP, "serial": TEST_SERIAL, "name": TEST_NAME, "model": 100},
        unique_id=str(TEST_SERIAL),
    )
    entry.add_to_hass(hass)

    async def fake_request(op, payload=b"", timeout=None, retries=None):
        if op == OP_GET_STATUS:
            return status_packet()
        if op == OP_GET_DEBUG_INFO:
            return debug_info_packet()
        return build_packet(op)

    with (
        patch.object(PowerShadesConnection, "async_connect", AsyncMock()),
        patch.object(
            PowerShadesConnection,
            "async_request",
            AsyncMock(side_effect=fake_request),
        ),
        patch.object(PowerShadesConnection, "close"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        issue_registry = ir.async_get(hass)
        issue_id = f"rf_gateway_unsupported_{entry.entry_id}"
        assert issue_registry.async_get_issue(DOMAIN, issue_id)

        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()

    assert issue_registry.async_get_issue(DOMAIN, issue_id) is None


async def test_setup_entry_warns_on_untrusted_server_hostname(
    hass: HomeAssistant,
) -> None:
    """A device pointed at a server other than PowerShades' own raises a
    critical repair issue."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"ip": TEST_IP, "serial": TEST_SERIAL, "name": TEST_NAME, "model": 1},
        unique_id=str(TEST_SERIAL),
    )
    entry.add_to_hass(hass)

    async def fake_request(op, payload=b"", timeout=None, retries=None):
        if op == OP_GET_STATUS:
            return status_packet()
        if op == OP_GET_DEBUG_INFO:
            return debug_info_packet()
        if op == OP_GET_SERIAL:
            return serial_packet(server_hostname="evil.example.com")
        if op == OP_GET_DEVICE_ID:
            return device_id_packet()
        return build_packet(op)

    with (
        patch.object(PowerShadesConnection, "async_connect", AsyncMock()),
        patch.object(
            PowerShadesConnection,
            "async_request",
            AsyncMock(side_effect=fake_request),
        ),
        patch.object(PowerShadesConnection, "close"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.runtime_data.server_hostname == "evil.example.com"

    issue_registry = ir.async_get(hass)
    issue = issue_registry.async_get_issue(
        DOMAIN, _server_hostname_issue_id(entry, "evil.example.com")
    )
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.CRITICAL
    assert issue.is_fixable
    assert issue.data == {"entry_id": entry.entry_id}
    assert issue.translation_placeholders == {
        "name": entry.title,
        "hostname": "evil.example.com",
        "expected": TRUSTED_SERVER_HOSTNAMES["Gen 1"],
    }


@pytest.mark.parametrize(
    ("model_version", "hostname", "translation_key", "expected"),
    [
        # Both of PowerShades' own hostnames are fine on any generation.
        (0, "dashboard.powershades.com", None, None),
        (0, "cloudserver.powershades.com", None, None),
        (2, "cloudserver.powershades.com", None, None),
        (2, "dashboard.powershades.com", None, None),
        # Anything else offers the factory value for the shade's generation.
        (
            0,
            "evil.example.com",
            "untrusted_server_hostname",
            "dashboard.powershades.com",
        ),
        # The write is only confirmed on Gen 1, so Gen 2 gets the
        # explain-only issue instead of the Fix button.
        (
            2,
            "evil.example.com",
            "untrusted_server_hostname_manual",
            "cloudserver.powershades.com",
        ),
        # Get Device ID didn't answer, so there's no right value to offer.
        (None, "evil.example.com", None, None),
    ],
)
async def test_server_hostname_issue_per_generation(
    hass: HomeAssistant,
    model_version: int | None,
    hostname: str,
    translation_key: str | None,
    expected: str | None,
) -> None:
    """Either PowerShades hostname is trusted on any shade; anything else
    raises the issue, fixed by resetting to the shade's own generation's
    factory value. Skipped while the generation is unknown."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"ip": TEST_IP, "serial": TEST_SERIAL, "name": TEST_NAME, "model": 1},
        unique_id=str(TEST_SERIAL),
    )
    entry.add_to_hass(hass)

    async def fake_request(op, payload=b"", timeout=None, retries=None):
        if op == OP_GET_STATUS:
            return status_packet()
        if op == OP_GET_DEBUG_INFO:
            return debug_info_packet()
        if op == OP_GET_SERIAL:
            return serial_packet(server_hostname=hostname)
        if op == OP_GET_DEVICE_ID:
            if model_version is None:
                raise PowerShadesTimeoutError("no reply")
            return device_id_packet(model_version=model_version)
        return build_packet(op)

    with (
        patch.object(PowerShadesConnection, "async_connect", AsyncMock()),
        patch.object(
            PowerShadesConnection,
            "async_request",
            AsyncMock(side_effect=fake_request),
        ),
        patch.object(PowerShadesConnection, "close"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    issue = ir.async_get(hass).async_get_issue(
        DOMAIN, _server_hostname_issue_id(entry, hostname)
    )
    if translation_key is None:
        assert issue is None
        return
    assert issue is not None
    assert issue.translation_key == translation_key
    assert issue.is_fixable is (translation_key == "untrusted_server_hostname")
    assert issue.translation_placeholders["expected"] == expected


async def test_setup_entry_no_issue_for_trusted_server_hostname(
    hass: HomeAssistant, config_entry
) -> None:
    """A device pointed at PowerShades' own server never gets the issue
    (the config_entry fixture's default is the trusted hostname)."""
    assert (
        config_entry.runtime_data.server_hostname == TRUSTED_SERVER_HOSTNAMES["Gen 1"]
    )

    assert not _hostname_issue_ids(hass, config_entry)


async def test_setup_entry_no_issue_when_hostname_never_configured(
    hass: HomeAssistant,
) -> None:
    """An empty/unset hostname (the vendor's own default) isn't treated
    as evidence of tampering."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"ip": TEST_IP, "serial": TEST_SERIAL, "name": TEST_NAME, "model": 1},
        unique_id=str(TEST_SERIAL),
    )
    entry.add_to_hass(hass)

    async def fake_request(op, payload=b"", timeout=None, retries=None):
        if op == OP_GET_STATUS:
            return status_packet()
        if op == OP_GET_DEBUG_INFO:
            return debug_info_packet()
        if op == OP_GET_SERIAL:
            return serial_packet(server_hostname="")
        return build_packet(op)

    with (
        patch.object(PowerShadesConnection, "async_connect", AsyncMock()),
        patch.object(
            PowerShadesConnection,
            "async_request",
            AsyncMock(side_effect=fake_request),
        ),
        patch.object(PowerShadesConnection, "close"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.runtime_data.server_hostname is None

    assert not _hostname_issue_ids(hass, entry)


def _hostname_request(hostnames: list[str]):
    """Fake device whose Server Hostname is read from `hostnames[0]`, so a
    test can change it between setups."""

    async def fake_request(op, payload=b"", timeout=None, retries=None):
        if op == OP_GET_STATUS:
            return status_packet()
        if op == OP_GET_DEBUG_INFO:
            return debug_info_packet()
        if op == OP_GET_SERIAL:
            return serial_packet(server_hostname=hostnames[0])
        if op == OP_GET_DEVICE_ID:
            return device_id_packet()
        return build_packet(op)

    return fake_request


def _hostname_issue_ids(hass: HomeAssistant, entry: MockConfigEntry) -> set[str]:
    """Return every untrusted-hostname issue ID for an entry."""
    prefix = f"untrusted_server_hostname_{entry.entry_id}"
    return {
        issue_id
        for domain, issue_id in ir.async_get(hass).issues
        if domain == DOMAIN and issue_id.startswith(prefix)
    }


async def test_ignored_hostname_issue_survives_reload_until_hostname_changes(
    hass: HomeAssistant,
) -> None:
    """Ignoring the issue sticks across reloads for that exact hostname,
    and a different untrusted hostname raises a new, visible issue."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"ip": TEST_IP, "serial": TEST_SERIAL, "name": TEST_NAME, "model": 1},
        unique_id=str(TEST_SERIAL),
    )
    entry.add_to_hass(hass)
    hostnames = ["192.168.1.238"]
    issue_registry = ir.async_get(hass)

    with (
        patch.object(PowerShadesConnection, "async_connect", AsyncMock()),
        patch.object(
            PowerShadesConnection,
            "async_request",
            AsyncMock(side_effect=_hostname_request(hostnames)),
        ),
        patch.object(PowerShadesConnection, "close"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        local_id = _server_hostname_issue_id(entry, "192.168.1.238")
        assert _hostname_issue_ids(hass, entry) == {local_id}
        ir.async_ignore_issue(hass, DOMAIN, local_id, True)

        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

        issue = issue_registry.async_get_issue(DOMAIN, local_id)
        assert issue is not None
        assert issue.dismissed_version is not None

        hostnames[0] = "evil.example.com"
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

    evil_id = _server_hostname_issue_id(entry, "evil.example.com")
    assert _hostname_issue_ids(hass, entry) == {evil_id}
    issue = issue_registry.async_get_issue(DOMAIN, evil_id)
    assert issue is not None
    assert issue.dismissed_version is None


async def test_setup_entry_removes_legacy_hostname_issue(
    hass: HomeAssistant,
) -> None:
    """The issue ID from before the hostname was part of it is replaced."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"ip": TEST_IP, "serial": TEST_SERIAL, "name": TEST_NAME, "model": 1},
        unique_id=str(TEST_SERIAL),
    )
    entry.add_to_hass(hass)
    legacy_id = f"untrusted_server_hostname_{entry.entry_id}"
    ir.async_create_issue(
        hass,
        DOMAIN,
        legacy_id,
        is_fixable=True,
        severity=ir.IssueSeverity.CRITICAL,
        translation_key="untrusted_server_hostname",
        data={"entry_id": entry.entry_id},
    )

    with (
        patch.object(PowerShadesConnection, "async_connect", AsyncMock()),
        patch.object(
            PowerShadesConnection,
            "async_request",
            AsyncMock(side_effect=_hostname_request(["evil.example.com"])),
        ),
        patch.object(PowerShadesConnection, "close"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert _hostname_issue_ids(hass, entry) == {
        _server_hostname_issue_id(entry, "evil.example.com")
    }


async def test_remove_entry_clears_server_hostname_issue(hass: HomeAssistant) -> None:
    """Unloading keeps the untrusted-hostname issue (so an ignore isn't
    lost); removing the entry clears it."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"ip": TEST_IP, "serial": TEST_SERIAL, "name": TEST_NAME, "model": 1},
        unique_id=str(TEST_SERIAL),
    )
    entry.add_to_hass(hass)

    with (
        patch.object(PowerShadesConnection, "async_connect", AsyncMock()),
        patch.object(
            PowerShadesConnection,
            "async_request",
            AsyncMock(side_effect=_hostname_request(["evil.example.com"])),
        ),
        patch.object(PowerShadesConnection, "close"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        issue_id = _server_hostname_issue_id(entry, "evil.example.com")

        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        assert _hostname_issue_ids(hass, entry) == {issue_id}

        await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()

    assert not _hostname_issue_ids(hass, entry)


async def test_setup_entry_skips_gen1_only_reads_on_gen2(
    hass: HomeAssistant,
) -> None:
    """A Gen 2 shade never gets the motor speed read, which only feeds
    Gen 1-only entities, and no shade gets a Feature Disables read any
    more (issue #17)."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"ip": TEST_IP, "serial": TEST_SERIAL, "name": TEST_NAME, "model": 1},
        unique_id=str(TEST_SERIAL),
    )
    entry.add_to_hass(hass)

    async def fake_request(op, payload=b"", timeout=None, retries=None):
        if op == OP_GET_STATUS:
            return status_packet()
        if op == OP_GET_DEBUG_INFO:
            return debug_info_packet()
        if op == OP_GET_DEVICE_ID:
            return device_id_packet(model_version=2)
        if op == OP_POE_MOTOR_PARAMS:
            return motor_params_packet()
        return build_packet(op)

    request = AsyncMock(side_effect=fake_request)
    with (
        patch.object(PowerShadesConnection, "async_connect", AsyncMock()),
        patch.object(PowerShadesConnection, "async_request", request),
        patch.object(PowerShadesConnection, "close"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    sent_ops = [call.args[0] for call in request.call_args_list]
    assert OP_GET_SERIAL in sent_ops
    assert OP_DISABLES not in sent_ops
    assert OP_POE_MOTOR_PARAMS not in sent_ops

    coordinator = entry.runtime_data
    assert coordinator.motor_speed_percent is None


@pytest.mark.parametrize(
    ("model_version", "expected_url"),
    [
        (0, None),
        (2, f"http://{TEST_IP}"),
    ],
)
async def test_configuration_url_only_on_gen2(
    hass: HomeAssistant, model_version: int, expected_url: str | None
) -> None:
    """Only Gen 2 shades, which have a built-in web UI, get a Visit link
    on their device page."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"ip": TEST_IP, "serial": TEST_SERIAL, "name": TEST_NAME, "model": 1},
        unique_id=str(TEST_SERIAL),
    )
    entry.add_to_hass(hass)

    async def fake_request(op, payload=b"", timeout=None, retries=None):
        if op == OP_GET_STATUS:
            return status_packet()
        if op == OP_GET_DEBUG_INFO:
            return debug_info_packet()
        if op == OP_GET_DEVICE_ID:
            return device_id_packet(model_version=model_version)
        return build_packet(op)

    with (
        patch.object(PowerShadesConnection, "async_connect", AsyncMock()),
        patch.object(
            PowerShadesConnection,
            "async_request",
            AsyncMock(side_effect=fake_request),
        ),
        patch.object(PowerShadesConnection, "close"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, str(TEST_SERIAL)), entry.entry_id
    )
    assert device is not None
    assert device.configuration_url == expected_url
