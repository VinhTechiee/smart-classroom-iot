"""Extract the CoreIOT REST API facts our assets depend on from the platform's OpenAPI document.

    curl -o build/coreiot-public-openapi.json https://app.coreiot.io/v3/api-docs
    python coreiot/tools/api_subset.py build/coreiot-public-openapi.json coreiot/exports/platform/coreiot-api.subset.json

The snapshot is committed so tests/coreiot/test_platform_compatibility.py can
check the exported assets against the deployed platform's own schema offline.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ENDPOINTS = {
    "/api/v1/{deviceToken}/attributes": "get",
    "/api/v1/{deviceToken}/firmware": "get",
    "/api/v1/{deviceToken}/telemetry": "post",
    "/api/rpc/twoway/{deviceId}": "post",
    "/api/otaPackage": "post",
    "/api/otaPackage/{otaPackageId}": "post",
    "/api/notification/rule": "post",
    "/api/notification/template": "post",
    "/api/notification/target": "post",
    "/api/widgetType": "post",
    "/api/dashboard": "post",
    "/api/ruleChain": "post",
    "/api/ruleChain/metadata": "post",
    "/api/deviceProfile": "post",
    "/api/device": "post",
    "/api/plugins/telemetry/{entityType}/{entityId}/attributes/{scope}": "post",
}
SCHEMAS = ("NotificationRule", "WebDeliveryMethodNotificationTemplate", "AlarmNotificationRuleTriggerConfig",
           "WidgetTypeDetails", "SaveOtaPackageInfoRequest", "Device", "DeviceProfile", "Dashboard")


def properties(schemas: dict, name: str) -> dict:
    schema = schemas[name]
    result = dict(schema.get("properties", {}))
    for part in schema.get("allOf", []):
        if "$ref" in part:
            result.update(properties(schemas, part["$ref"].rsplit("/", 1)[-1]))
        result.update(part.get("properties", {}))
    return result


def extract(spec: dict) -> dict:
    schemas = spec["components"]["schemas"]
    endpoints = {}
    for path, method in ENDPOINTS.items():
        operation = spec["paths"][path][method]
        endpoints[f"{method.upper()} {path}"] = {
            parameter["name"]: {"in": parameter["in"], "required": bool(parameter.get("required")),
                                **({"enum": parameter["schema"]["enum"]} if "enum" in parameter.get("schema", {}) else {})}
            for parameter in operation.get("parameters", [])
        }
    fields = {}
    for name in SCHEMAS:
        props = properties(schemas, name)
        fields[name] = {key: value.get("enum") or value.get("items", {}).get("enum") or None for key, value in sorted(props.items())}
    return {
        "source": "CoreIOT public OpenAPI (https://app.coreiot.io/v3/api-docs)",
        "platform": spec["info"].get("title"),
        "version": spec["info"].get("version"),
        "endpoints": endpoints,
        "schemas": fields,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    spec = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    output = Path(argv[1])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(extract(spec), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {output} for {spec['info'].get('title')} {spec['info'].get('version')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
