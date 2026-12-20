"""Per-request discovery and bounded, explicit service calls for GPT Live."""

from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN

# Never send raw attributes (URLs, tokens, GPS coordinates, etc.) to the model.
ATTRIBUTES = (
    "device_class",
    "unit_of_measurement",
    "brightness",
    "rgb_color",
    "color_temp_kelvin",
    "min_color_temp_kelvin",
    "max_color_temp_kelvin",
    "supported_color_modes",
    "temperature",
    "current_temperature",
    "humidity",
    "current_humidity",
    "hvac_modes",
    "percentage",
    "current_position",
    "volume_level",
    "is_volume_muted",
    "media_title",
    "media_artist",
    "event_type",
)
POWER = {"turn_on", "turn_off"}
ACTIONS = {
    "light": POWER,
    "switch": POWER,
    "input_boolean": POWER,
    "scene": {"turn_on"},
    "fan": POWER | {"set_percentage"},
    "cover": {"open_cover", "close_cover", "stop_cover", "set_cover_position"},
    "climate": POWER | {"set_temperature", "set_hvac_mode"},
    "humidifier": POWER | {"set_humidity"},
    "media_player": POWER
    | {
        "media_play",
        "media_pause",
        "media_stop",
        "media_next_track",
        "media_previous_track",
        "volume_set",
        "volume_mute",
    },
    "vacuum": {"start", "pause", "stop", "return_to_base"},
}
# Only listed service fields are accepted. Target selectors never come from service data.
SINGLE = {
    "volume_set": "volume_level",
    "volume_mute": "is_volume_muted",
    "set_temperature": "temperature",
    "set_hvac_mode": "hvac_mode",
    "set_percentage": "percentage",
    "set_cover_position": "position",
    "set_humidity": "humidity",
}
LIGHT_FIELDS = {"brightness_pct", "rgb_color", "color_temp_kelvin", "transition"}
PAGE = 40


def visible(hass, state, entry, include_matter):
    """Assist policy plus optional Matter inventory, excluding the speaker itself."""
    if entry and (entry.disabled_by or entry.hidden_by or entry.platform == DOMAIN):
        return False
    if include_matter and entry and entry.platform == "matter":
        return True
    if state.domain not in ACTIONS and state.domain not in {
        "sensor",
        "binary_sensor",
        "event",
        "lock",
    }:
        return False
    return async_should_expose(hass, "conversation", state.entity_id)


def summary(state):
    values = {
        k: state.attributes[k]
        for k in ATTRIBUTES
        if state.attributes.get(k) is not None
    }
    return {
        "entity_id": state.entity_id,
        "name": state.name,
        "state": state.state,
        **values,
    }


def inventory(hass, params, include_matter):
    entities = er.async_get(hass)
    devices = dr.async_get(hass)
    areas = ar.async_get(hass)
    q = params.get("query", "").strip().casefold()
    area_query = params.get("area", "").strip().casefold()
    offset = params.get("offset", 0)
    if type(offset) is not int or offset < 0:
        raise ValueError("Invalid offset")
    rows = []
    for state in hass.states.async_all():
        if params.get("domain") and state.domain != params["domain"]:
            continue
        entry = entities.async_get(state.entity_id)
        if params.get("platform") and (
            not entry or entry.platform != params["platform"]
        ):
            continue
        if not visible(hass, state, entry, include_matter):
            continue
        device = (
            devices.async_get(entry.device_id) if entry and entry.device_id else None
        )
        area_id = (entry and entry.area_id) or (device and device.area_id)
        area = areas.async_get_area(area_id) if area_id else None
        if area_query and (
            not area
            or area_query
            not in {s.casefold() for s in [area.id, area.name, *area.aliases]}
        ):
            continue
        row = summary(state)
        if entry:
            row["platform"] = entry.platform
            if aliases := [
                a
                for a in er.async_get_entity_aliases(hass, entry)
                if a and a != state.name
            ]:
                row["aliases"] = aliases
        if area:
            row["area"] = area.name
            if area.aliases:
                row["area_aliases"] = sorted(area.aliases)
        if device:
            row["device"] = device.name_by_user or device.name
            row["model"] = device.model
            # Distinguish two controllers with the same model/name without exposing hardware identifiers.
            row["device_id"] = device.id
        if q and not any(
            q in str(row.get(k, "")).casefold()
            for k in (
                "entity_id",
                "device",
                "name",
                "model",
                "area",
                "area_aliases",
                "aliases",
                "device_id",
            )
        ):
            continue
        rows.append(row)
    rows.sort(
        key=lambda r: (r["entity_id"].split(".")[0] not in ACTIONS, r["entity_id"])
    )
    result = {"total": len(rows), "entities": rows[offset : offset + PAGE]}
    if offset + PAGE < len(rows):
        result["next_offset"] = offset + PAGE
    return result


def validate(domain, action, data):
    if action not in ACTIONS.get(domain, ()):
        raise ValueError("Action not allowed on this device")
    if not isinstance(data, dict):
        raise HomeAssistantError("Expected service data object")
    if field := SINGLE.get(action):
        if set(data) != {field}:
            raise ValueError(f"Expected only {field}")
    elif domain == "light" and action in POWER:
        allowed = LIGHT_FIELDS if action == "turn_on" else {"transition"}
        if (
            not data.keys() <= allowed
            or {"rgb_color", "color_temp_kelvin"} <= data.keys()
        ):
            raise ValueError("Unsupported or conflicting light settings")
    elif data:
        raise ValueError("This action takes no service data")
    # Check before dispatch. HA also validates each domain's service schema.
    bounds = {
        "brightness_pct": (0, 100),
        "transition": (0, 300),
        "volume_level": (0, 1),
        "position": (0, 100),
        "percentage": (0, 100),
        "humidity": (0, 100),
        "color_temp_kelvin": (1, 100000),
    }
    for key, value in data.items():
        if key == "rgb_color":
            if (
                not isinstance(value, list)
                or len(value) != 3
                or not all(type(v) is int and 0 <= v <= 255 for v in value)
            ):
                raise ValueError("Invalid RGB")
        elif key == "is_volume_muted":
            if not isinstance(value, bool):
                raise ValueError("Expected boolean")
        elif key == "hvac_mode":
            if not isinstance(value, str):
                raise ValueError("Expected HVAC mode")
        elif type(value) not in (int, float):
            raise ValueError("Expected number")
        elif key in bounds and not bounds[key][0] <= value <= bounds[key][1]:
            raise ValueError(f"{key} outside valid range")


async def control(hass, params, include_matter):
    ids = params.get("entity_ids")
    action = params.get("action")
    data = params.get("data", {})
    if (
        not isinstance(ids, list)
        or not 1 <= len(ids) <= 32
        or not all(isinstance(i, str) for i in ids)
    ):
        raise ValueError("Specify 1 to 32 entity_ids")
    if set(params) - {"entity_ids", "action", "data"} or not isinstance(action, str):
        raise ValueError("Expected entity_ids, action and optional data")
    ids = list(dict.fromkeys(ids))
    domain = ids[0].partition(".")[0]
    validate(domain, action, data)
    entities = er.async_get(hass)
    for entity_id in ids:
        state = hass.states.get(entity_id)
        entry = entities.async_get(entity_id)
        if (
            not state
            or state.entity_id != entity_id
            or state.domain != domain
            or not visible(hass, state, entry, include_matter)
            or (entry and entry.entity_category)
            or state.state == "unavailable"
        ):
            raise ValueError(
                "All targets must be available, exposed controls in the same domain"
            )
    await hass.services.async_call(
        domain, action, data, target={"entity_id": ids}, blocking=True
    )
    return {
        "accepted": True,
        "entities": [summary(s) for i in ids if (s := hass.states.get(i))],
    }


async def handle(hass, method, params, include_matter):
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise HomeAssistantError("Expected parameters object")
    if method == "hass.list":
        if any(
            k not in {"query", "area", "domain", "platform", "offset"}
            or (k != "offset" and not isinstance(v, str))
            for k, v in params.items()
        ):
            raise ValueError("Invalid inventory filters")
        return inventory(hass, params, include_matter)
    if method == "hass.control":
        return await control(hass, params, include_matter)
    raise ValueError("Unsupported request")
