"""Strict, tolerant-to-format parser for newline-delimited Arduino telemetry."""
from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass
from typing import Any, Mapping


class ProtocolError(ValueError):
    """A serial line could not be normalized into a valid telemetry frame."""


DEFAULT_ALIASES: dict[str, tuple[str, ...]] = {
    "pedestrian_status": ("pedestrian_status", "pedestrian", "presence", "detected"),
    "warning_light_status": ("warning_light_status", "warning", "beacon", "warning_light"),
    "fsm_state": ("fsm_state", "state", "phase"),
    "distance_cm": ("distance_cm", "distance", "nearest_cm"),
    "sensor_a_cm": ("sensor_a_cm", "sensorA_cm", "sensor_a", "post_a_cm"),
    "sensor_b_cm": ("sensor_b_cm", "sensorB_cm", "sensor_b", "post_b_cm"),
    "hold_remaining_ms": ("hold_remaining_ms", "hold_ms", "remaining_ms"),
    "uptime_ms": ("uptime_ms", "uptime"),
    "red_light": ("red_light", "red"), "yellow_light": ("yellow_light", "yellow"),
    "green_light": ("green_light", "green"), "buzzer": ("buzzer", "buzzer_on"),
}


@dataclass(frozen=True)
class TelemetryFrame:
    pedestrian_status: str
    warning_light_status: str
    fsm_state: str = "IDLE"
    distance_cm: float | None = None
    sensor_a_cm: float | None = None
    sensor_b_cm: float | None = None
    hold_remaining_ms: int | None = None
    uptime_ms: int | None = None
    red_light: bool | None = None
    yellow_light: bool | None = None
    green_light: bool | None = None
    buzzer: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _bool(value: Any) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        token = value.strip().lower()
        if token in {"1", "true", "on", "yes", "detected", "active"}:
            return True
        if token in {"0", "false", "off", "no", "not_detected", "clear"}:
            return False
    raise ProtocolError(f"Invalid boolean value: {value}")


def _pick(payload: Mapping[str, Any], key: str, aliases: Mapping[str, tuple[str, ...] | list[str]]) -> Any:
    for name in aliases.get(key, (key,)):
        if name in payload:
            return payload[name]
    return None


def _measurement(payload: Mapping[str, Any], key: str, aliases: Mapping[str, tuple[str, ...] | list[str]], *, integer: bool = False) -> int | float | None:
    value = _pick(payload, key, aliases)
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ProtocolError(f"{key} must be numeric") from exc
    if not math.isfinite(number) or not 0 <= number <= 1_000_000:
        raise ProtocolError(f"{key} is outside the allowed range")
    return int(number) if integer else number


def _decode_line(line: str) -> dict[str, Any]:
    stripped = line.strip().lstrip("\ufeff")
    if not stripped:
        raise ProtocolError("Empty serial line")
    try:
        payload = json.loads(stripped)
        if not isinstance(payload, dict):
            raise ProtocolError("JSON frame must be an object")
        return payload
    except json.JSONDecodeError:
        # Supports key=value pairs separated by pipes or commas, and simple key:value pairs.
        payload: dict[str, Any] = {}
        for part in re.split(r"[|,;]", stripped):
            match = re.match(r"\s*([\w.-]+)\s*[:=]\s*(.*?)\s*$", part)
            if not match:
                raise ProtocolError("Line is neither JSON nor a supported key-value frame")
            payload[match.group(1)] = match.group(2)
        return payload


def parse_frame(line: str, aliases: Mapping[str, tuple[str, ...] | list[str]] | None = None) -> TelemetryFrame:
    """Parse and validate a canonical JSON or compatible key-value telemetry line."""
    merged = dict(DEFAULT_ALIASES)
    if aliases:
        merged.update(aliases)
    payload = _decode_line(line)
    pedestrian = _pick(payload, "pedestrian_status", merged)
    warning = _pick(payload, "warning_light_status", merged)
    if isinstance(pedestrian, bool) or pedestrian in (0, 1, "0", "1"):
        pedestrian = "DETECTED" if _bool(pedestrian) else "NOT_DETECTED"
    if isinstance(warning, bool) or warning in (0, 1, "0", "1"):
        warning = "ON" if _bool(warning) else "OFF"
    pedestrian = str(pedestrian or "").strip().upper()
    warning = str(warning or "").strip().upper()
    if pedestrian in {"TRUE", "YES", "PRESENT"}: pedestrian = "DETECTED"
    if pedestrian in {"FALSE", "NO", "CLEAR", "ABSENT"}: pedestrian = "NOT_DETECTED"
    if warning in {"TRUE", "YES", "ACTIVE"}: warning = "ON"
    if warning in {"FALSE", "NO", "INACTIVE"}: warning = "OFF"
    if pedestrian not in {"DETECTED", "NOT_DETECTED"}:
        raise ProtocolError("pedestrian_status must be DETECTED or NOT_DETECTED")
    if warning not in {"ON", "OFF"}:
        raise ProtocolError("warning_light_status must be ON or OFF")
    state = str(_pick(payload, "fsm_state", merged) or ("ACTIVE_WARNING" if warning == "ON" else "IDLE")).strip().upper()
    if state not in {"IDLE", "DETECTED", "ACTIVE_WARNING", "CLEARING"}:
        raise ProtocolError("fsm_state is not a supported state")
    return TelemetryFrame(
        pedestrian, warning, state,
        _measurement(payload, "distance_cm", merged),
        _measurement(payload, "sensor_a_cm", merged),
        _measurement(payload, "sensor_b_cm", merged),
        _measurement(payload, "hold_remaining_ms", merged, integer=True),
        _measurement(payload, "uptime_ms", merged, integer=True),
        _bool(_pick(payload, "red_light", merged)),
        _bool(_pick(payload, "yellow_light", merged)),
        _bool(_pick(payload, "green_light", merged)),
        _bool(_pick(payload, "buzzer", merged)),
    )
