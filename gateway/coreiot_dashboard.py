"""Read a device's Latest telemetry from CoreIOT for the PC dashboard."""

import json
import logging
from http import HTTPStatus
from math import isfinite
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import UUID

from ai.humidity import MAX_SAMPLE_GAP_MS
from ai.sensors import ANALYSIS_SOURCES


LOGGER = logging.getLogger(__name__)
BOOLEAN_FIELDS = {"motion", "lamp", "door", "doorAuto", "mockMode"}


def telemetry_value(field: str, value: object) -> str | bool | float | None:
    if field in BOOLEAN_FIELDS:
        if type(value) is bool:
            return value
        if value in ("true", "false"):
            return value == "true"
        return None
    if field == "fwVersion" or field in ANALYSIS_SOURCES:
        return value if isinstance(value, str) and value.strip() else None
    if type(value) not in (str, int, float):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if isfinite(number) else None


class CoreIotDashboard:
    def __init__(self, device_id: str, values: dict[str, str], fields: tuple[str, ...]):
        url = values.get("COREIOT_TENANT_URL", "https://app.coreiot.io")
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.query or parsed.fragment or any(char.isspace() for char in url)
        ):
            raise ValueError("COREIOT_TENANT_URL must be an HTTPS URL without credentials, query or fragment")
        try:
            entity = UUID(values.get("COREIOT_DEVICE_UUID", ""))
        except ValueError as exc:
            raise ValueError("Set COREIOT_DEVICE_UUID to the UUID of the device in CoreIOT") from exc
        authorization = values.get("COREIOT_REST_AUTH", "").strip()
        scheme, _, credential = authorization.partition(" ")
        if scheme not in ("Bearer", "ApiKey") or not credential or any(not "!" <= char <= "~" for char in credential):
            raise ValueError("COREIOT_REST_AUTH must contain a Bearer token or ApiKey")

        query = urlencode({"keys": ",".join(fields)})
        self.url = f"{url.rstrip('/')}/api/plugins/telemetry/DEVICE/{entity}/values/timeseries?{query}"
        self.authorization = authorization
        self.device_id = device_id
        self.fields = fields
        self.readings = {field: None for field in fields}
        self.received_at = None
        self.checked_at = None
        self.error = None

    def refresh(self):
        request = Request(self.url, headers={"Accept": "application/json"})
        request.add_unredirected_header("X-Authorization", self.authorization)
        with urlopen(request, timeout=5) as response:
            points = json.load(response)
        if not isinstance(points, dict):
            raise ValueError("CoreIOT returned an invalid telemetry response")

        readings = {field: None for field in self.fields}
        timestamps = {}
        for field in self.fields:
            entries = points.get(field)
            if not isinstance(entries, list) or not entries or not isinstance(entries[0], dict):
                continue
            point = entries[0]
            timestamp = point.get("ts")
            value = telemetry_value(field, point.get("value"))
            if value is not None and type(timestamp) is int and 0 < timestamp <= 8_640_000_000_000_000:
                readings[field] = value
                timestamps[field] = timestamp
        self.received_at = max(
            (timestamp for field, timestamp in timestamps.items() if field not in ANALYSIS_SOURCES),
            default=None,
        )
        for field, sensor in ANALYSIS_SOURCES.items():
            if field in timestamps and (
                sensor not in timestamps or self.received_at - timestamps[field] > MAX_SAMPLE_GAP_MS
            ):
                readings[field] = None
        self.readings = readings

    def sensors(self) -> dict:
        now = monotonic()
        if self.checked_at is None or now - self.checked_at >= 3:
            self.checked_at = now
            try:
                self.refresh()
                self.error = None
            except HTTPError as exc:
                self.error = {401: "unauthorized", 403: "forbidden", 404: "device_not_found"}.get(exc.code, "unavailable")
                LOGGER.warning("CoreIOT Latest telemetry returned HTTP %s", exc.code)
                exc.close()
            except (OSError, ValueError):
                self.error = "unavailable"
                LOGGER.warning("Could not read CoreIOT Latest telemetry")
        return {
            "deviceId": self.device_id, **self.readings, "receivedAt": self.received_at,
            "source": "coreiot", "connected": self.error is None, "connectionError": self.error,
            "controlsEnabled": False,
        }

    def set_actuator(self, method: str, value: bool) -> tuple[HTTPStatus, dict]:
        return HTTPStatus.FORBIDDEN, {"ok": False, "error": "read_only"}
