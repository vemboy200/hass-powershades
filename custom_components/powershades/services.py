"""PowerShades services."""

from __future__ import annotations

import logging
import re

import probatio
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.util.json import JsonValueType

from .const import DOMAIN
from .coordinator import PowerShadesConfigEntry, PowerShadesCoordinator

# Letters, digits, dots, hyphens and underscores: what a DNS hostname (or an
# IPv4 address) is made of. Rejects a pasted URL, a trailing slash, a port
# or spaces, which the shade would otherwise store and then fail to resolve.
_HOSTNAME_RE = re.compile(r"[A-Za-z0-9._-]+")

# Phones type curly quotes by default, and the shade only stores ASCII.
_STRAIGHT_QUOTES = str.maketrans("\u2018\u2019\u201c\u201d", "''\"\"")

_LOGGER = logging.getLogger(__name__)

SERVICE_SCHEMA = probatio.Schema({probatio.Required(ATTR_ENTITY_ID): cv.entity_id})


def _get_entry(hass: HomeAssistant, entity_id: str) -> PowerShadesConfigEntry | None:
    """Return the config entry a PowerShades entity belongs to."""
    entity = er.async_get(hass).async_get(entity_id)
    if entity is None or entity.platform != DOMAIN or entity.config_entry_id is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entity_not_found",
            translation_placeholders={"entity_id": entity_id},
        )
    return hass.config_entries.async_get_entry(entity.config_entry_id)


def _get_coordinator(hass: HomeAssistant, call: ServiceCall) -> PowerShadesCoordinator:
    """Resolve the coordinator for the entity targeted by a service call."""
    entity_id = call.data[ATTR_ENTITY_ID]
    entry = _get_entry(hass, entity_id)
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="entry_not_loaded",
            translation_placeholders={"entity_id": entity_id},
        )
    return entry.runtime_data


def _parse_shade_name(name: str) -> str:
    """Return the name stripped, or raise if the shade can't store it."""
    name = name.strip()
    if not name or len(name) > 50 or not name.isascii():
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_shade_name",
        )
    return name


async def _async_sync_shade_names(call: ServiceCall) -> ServiceResponse:
    """Copy the names set in Home Assistant onto the shades themselves.

    One shade at a time. A shade that fails doesn't stop the rest: the
    reason is logged and all the failed ones are named in one error.
    """
    hass = call.hass
    entries: list[PowerShadesConfigEntry]
    if ATTR_ENTITY_ID in call.data:
        # Several entities can belong to the same shade.
        found = [_get_entry(hass, entity_id) for entity_id in call.data[ATTR_ENTITY_ID]]
        entries = list({entry.entry_id: entry for entry in found if entry}.values())
    else:
        entries = hass.config_entries.async_entries(
            DOMAIN, include_ignore=False, include_disabled=False
        )

    device_registry = dr.async_get(hass)
    renamed: list[JsonValueType] = []
    unchanged: list[JsonValueType] = []
    not_named: list[JsonValueType] = []
    failed: list[str] = []
    for entry in entries:
        device = device_registry.async_get_device_by_identifier(
            (DOMAIN, entry.entry_id), entry.entry_id
        )
        if device is None or not device.name_by_user:
            not_named.append(entry.title)
            continue
        label = device.name_by_user
        if entry.state is not ConfigEntryState.LOADED:
            _LOGGER.warning("Could not rename shade %s: it is not loaded", label)
            failed.append(label)
            continue
        try:
            name = _parse_shade_name(label.translate(_STRAIGHT_QUOTES))
            changed = await entry.runtime_data.async_sync_shade_name(name)
        except HomeAssistantError as err:
            _LOGGER.warning("Could not rename shade %s: %s", label, err)
            failed.append(label)
            continue
        (renamed if changed else unchanged).append(name)

    if failed:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="sync_names_failed",
            translation_placeholders={"shades": ", ".join(failed)},
        )
    return {"renamed": renamed, "unchanged": unchanged, "not_named": not_named}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Set up PowerShades services.

    Only the shade names and the server hostname have services. Every
    former service that did the same as a button entity (toggle, jog,
    step, limits) took no parameters, so there's nothing a service adds
    over just pressing the button.
    """

    async def set_shade_name(call: ServiceCall) -> None:
        name = _parse_shade_name(call.data["name"])
        await _get_coordinator(hass, call).async_set_shade_name(name)

    hass.services.async_register(
        DOMAIN,
        "set_shade_name",
        set_shade_name,
        schema=SERVICE_SCHEMA.extend({probatio.Required("name"): cv.string}),
    )

    hass.services.async_register(
        DOMAIN,
        "sync_shade_names",
        _async_sync_shade_names,
        schema=probatio.Schema({probatio.Optional(ATTR_ENTITY_ID): cv.entity_ids}),
        supports_response=SupportsResponse.OPTIONAL,
    )

    async def set_server_hostname(call: ServiceCall) -> None:
        hostname = call.data["hostname"].strip()
        if len(hostname) > 120 or not _HOSTNAME_RE.fullmatch(hostname):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_server_hostname",
            )
        coordinator = _get_coordinator(hass, call)
        await coordinator.async_set_server_hostname(hostname)
        # Local import: __init__.py imports async_setup_services from
        # this module at load time, so importing back from it at module
        # level here would be circular. By the time a service actually
        # runs, __init__ has long finished loading.
        from . import _async_check_server_hostname

        _async_check_server_hostname(hass, coordinator.config_entry, coordinator)

    # Admin-only: it changes where the shade's own cloud connection goes.
    async_register_admin_service(
        hass,
        DOMAIN,
        "set_server_hostname",
        set_server_hostname,
        schema=SERVICE_SCHEMA.extend({probatio.Required("hostname"): cv.string}),
    )
