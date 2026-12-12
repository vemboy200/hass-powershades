"""The PowerShades integration."""

from __future__ import annotations

import hashlib
import logging

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.typing import ConfigType
from pyowershades import (
    MODEL_RF_GATEWAY,
    OP_GET_DEVICE_ID,
    OP_GET_SERIAL,
    PowerShadesConnection,
    PowerShadesTimeoutError,
    parse_device_id_reply,
    parse_serial_reply,
)

from .const import DOMAIN, RF_GATEWAY_ISSUE_URL, TRUSTED_SERVER_HOSTNAMES
from .coordinator import PowerShadesConfigEntry, PowerShadesCoordinator
from .discovery import async_start_discovery
from .services import async_setup_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.COVER,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.UPDATE,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def _async_fetch_serial_info(
    hass: HomeAssistant,
    entry: PowerShadesConfigEntry,
    coordinator: PowerShadesCoordinator,
) -> None:
    """Fetch Get Serial Number, backfilling model (for entries that
    predate it being stored) and refreshing server_hostname.

    Called right after a successful first refresh, so the device is
    known reachable. Runs on every setup, not just for legacy entries
    missing a model - server_hostname needs re-checking every time,
    since it can change at any point after setup (see
    _async_check_server_hostname). Best-effort: silently keeps
    everything unchanged on lookup failure. The MAC address isn't
    backfilled this way - it's only ever known when a device is found
    via DHCP discovery, which already carries the sender's MAC for free.
    """
    try:
        reply = await coordinator.connection.async_request(OP_GET_SERIAL)
    except PowerShadesTimeoutError:
        return
    parsed = parse_serial_reply(reply) if reply else None
    if parsed is None:
        return
    coordinator.server_hostname = parsed["server_hostname"]
    if entry.data.get("model") is None:
        coordinator.model = parsed["model"]
        _LOGGER.debug(
            "Backfilled model for shade %s: %s", entry.data["ip"], parsed["model"]
        )
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, "model": parsed["model"]}
        )


# model_version from Get Device ID. Config.NET treats 2 as Gen 2 (it only
# shows its PoE2 Web Server button then, and Gen 2 is the one with a web
# server) and everything else as Gen 1, for PoE shades and RF gateways
# alike - every generation branch in the app is == 2 vs. != 2. 0 = Gen 1 is
# also confirmed by the hardware's owner.
_MODEL_VERSION_GEN_2 = 2


async def _async_fetch_device_id_info(coordinator: PowerShadesCoordinator) -> None:
    """Fetch the active firmware bank's revision and hardware generation
    for the device info card.

    Neither is persisted to entry data (unlike model) - both are
    refreshed on every setup instead, since firmware can change after
    an update. Best-effort: silently leaves them unset on failure or
    (for firmware_version) an ambiguous active-bank flag.
    """
    try:
        reply = await coordinator.connection.async_request(OP_GET_DEVICE_ID)
    except PowerShadesTimeoutError:
        return
    device_id = parse_device_id_reply(reply)
    if device_id is None:
        return
    active_bank = device_id.status_bits & 3
    if active_bank == 1:
        coordinator.firmware_version = str(device_id.low_rev)
    elif active_bank == 2:
        coordinator.firmware_version = str(device_id.high_rev)
    coordinator.hw_version = (
        "Gen 2" if device_id.model_version == _MODEL_VERSION_GEN_2 else "Gen 1"
    )


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the PowerShades component."""
    async_setup_services(hass)
    async_start_discovery(hass)
    return True


def _rf_gateway_issue_id(entry: PowerShadesConfigEntry) -> str:
    """Return the repair issue ID for a device that is an RF Gateway."""
    return f"rf_gateway_unsupported_{entry.entry_id}"


def _async_check_rf_gateway(
    hass: HomeAssistant,
    entry: PowerShadesConfigEntry,
    coordinator: PowerShadesCoordinator,
) -> None:
    """Warn if this entry's device identifies as an RF Gateway.

    This integration is only built and tested against PoE shades - an RF
    Gateway responding to the same opcodes is untested territory (see
    docs/PROTOCOL.md's Channel field for why it can respond at all).
    Non-fixable/informational only; the user can dismiss it from the
    Repairs page like any other issue.
    """
    issue_id = _rf_gateway_issue_id(entry)
    if coordinator.model != MODEL_RF_GATEWAY:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="rf_gateway_unsupported",
        translation_placeholders={"name": entry.title},
        learn_more_url=RF_GATEWAY_ISSUE_URL,
    )


def _server_hostname_issue_prefix(entry: PowerShadesConfigEntry) -> str:
    """Return the start of every untrusted-hostname issue ID for an entry."""
    return f"untrusted_server_hostname_{entry.entry_id}"


def _server_hostname_issue_id(entry: PowerShadesConfigEntry, hostname: str) -> str:
    """Return the repair issue ID for one specific untrusted hostname.

    The hostname is part of the ID so that ignoring the issue (for a local
    server someone set on purpose) only covers that exact value. If the
    shade later reports any other untrusted hostname, that's a new issue
    and shows up again.
    """
    digest = hashlib.sha256(hostname.encode()).hexdigest()[:12]
    return f"{_server_hostname_issue_prefix(entry)}_{digest}"


def _async_delete_server_hostname_issues(
    hass: HomeAssistant, entry: PowerShadesConfigEntry, keep: str | None = None
) -> None:
    """Delete this entry's untrusted-hostname issues, except `keep`.

    The prefix also matches the ID used before the hostname was part of
    it, so that one is cleaned up too.
    """
    prefix = _server_hostname_issue_prefix(entry)
    for domain, issue_id in list(ir.async_get(hass).issues):
        if domain == DOMAIN and issue_id.startswith(prefix) and issue_id != keep:
            ir.async_delete_issue(hass, DOMAIN, issue_id)


def _async_check_server_hostname(
    hass: HomeAssistant,
    entry: PowerShadesConfigEntry,
    coordinator: PowerShadesCoordinator,
) -> None:
    """Warn if this device's Server Hostname setting isn't one of
    PowerShades' own servers.

    That setting (op 0x0B, Set Server Hostname) controls where the
    device's cloud-facing commands actually connect - Cloud Update
    Check/Trigger among them - and it's completely unauthenticated, like
    every other command in this protocol. Checked at every setup,
    independent of whether Check for Updates has ever been pressed, so a
    redirected device is surfaced proactively rather than only being
    discovered the next time someone tries to use the firmware update
    feature. Fixable via repairs.py's one-click reset to the factory
    value for the shade's generation (or the powershades.set_server_hostname
    service directly) - both call coordinator.async_set_server_hostname,
    which re-reads the device to confirm the write actually took before
    this issue is considered resolved.
    """
    hostname = coordinator.server_hostname
    if not hostname or hostname in TRUSTED_SERVER_HOSTNAMES.values():
        _async_delete_server_hostname_issues(hass, entry)
        return
    issue_id = _server_hostname_issue_id(entry, hostname)
    _async_delete_server_hostname_issues(hass, entry, keep=issue_id)
    expected = coordinator.expected_server_hostname
    if expected is None:
        # Get Device ID didn't answer this setup, so the generation (and
        # the right value to reset to) is unknown. The next setup checks
        # again.
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=True,
        severity=ir.IssueSeverity.CRITICAL,
        translation_key="untrusted_server_hostname",
        translation_placeholders={
            "name": entry.title,
            "hostname": hostname,
            "expected": expected,
        },
        data={"entry_id": entry.entry_id},
    )


async def async_setup_entry(hass: HomeAssistant, entry: PowerShadesConfigEntry) -> bool:
    """Set up PowerShades from a config entry."""
    connection = PowerShadesConnection(entry.data["ip"])
    await connection.async_connect()

    coordinator = PowerShadesCoordinator(hass, entry, connection)
    try:
        await coordinator.async_config_entry_first_refresh()
    except ConfigEntryNotReady:
        connection.close()
        raise

    entry.runtime_data = coordinator
    entry.async_on_unload(connection.close)

    await _async_fetch_serial_info(hass, entry, coordinator)
    await _async_fetch_device_id_info(coordinator)
    # Motor speed only feeds Gen 1-only entities (the speed controls), so
    # nothing else is sent it. A Gen 2 shade stopped moving from every
    # control right after this and a Feature Disables read were sent during
    # setup, until a factory reset (issue #17). Toggling its cloud switch
    # later read and wrote Feature Disables without breaking it, which
    # leaves the motor speed read as the main suspect: it carries no
    # payload, and its first payload byte is what picks get vs. set.
    if coordinator.hw_version == "Gen 1":
        await coordinator.async_fetch_motor_speed()
    _async_remove_cloud_switch(hass, entry, coordinator)
    _async_remove_non_gen1_speed_number(hass, entry, coordinator)
    _async_check_rf_gateway(hass, entry, coordinator)
    _async_check_server_hostname(hass, entry, coordinator)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


def _async_remove_cloud_switch(
    hass: HomeAssistant,
    entry: PowerShadesConfigEntry,
    coordinator: PowerShadesCoordinator,
) -> None:
    """Remove the retired Allow Cloud Connection switch from the registry.

    With cloud turned off, a Gen 1 shade stopped answering local commands
    every minute or two from its daily cloud check-in until cloud was
    turned back on, so the switch was removed rather than left as a trap.
    """
    ent_reg = er.async_get(hass)
    for owner in (coordinator.serial_number, entry.entry_id):
        if not owner:
            continue
        entity_id = ent_reg.async_get_entity_id(
            Platform.SWITCH, DOMAIN, f"{DOMAIN}_{owner}_allow_cloud_connection"
        )
        if entity_id is not None:
            ent_reg.async_remove(entity_id)


def _async_remove_non_gen1_speed_number(
    hass: HomeAssistant,
    entry: PowerShadesConfigEntry,
    coordinator: PowerShadesCoordinator,
) -> None:
    """Remove the Speed number left behind on shades known not to be Gen 1.

    Before v1.1.8 it was created on every shade, but on anything other
    than Gen 1 it could only show unknown and fail when set. Skipped
    while the generation is unknown, so a Gen 1 shade whose Get Device ID
    didn't answer this setup keeps its entity.
    """
    if coordinator.hw_version in (None, "Gen 1"):
        return
    ent_reg = er.async_get(hass)
    for owner in (coordinator.serial_number, entry.entry_id):
        if not owner:
            continue
        entity_id = ent_reg.async_get_entity_id(
            Platform.NUMBER, DOMAIN, f"{DOMAIN}_{owner}_motor_speed"
        )
        if entity_id is not None:
            ent_reg.async_remove(entity_id)


async def async_unload_entry(
    hass: HomeAssistant, entry: PowerShadesConfigEntry
) -> bool:
    """Unload a config entry."""
    # The untrusted-hostname issue is left in place on purpose: deleting it
    # here would also forget that the user ignored it, every time the entry
    # reloads. It goes away in async_remove_entry instead.
    ir.async_delete_issue(hass, DOMAIN, _rf_gateway_issue_id(entry))
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(
    hass: HomeAssistant, entry: PowerShadesConfigEntry
) -> None:
    """Clean up repair issues when a config entry is removed."""
    _async_delete_server_hostname_issues(hass, entry)
