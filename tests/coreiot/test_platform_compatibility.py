"""Exported CoreIOT assets match the deployed platform's REST schema (CoreIOT 4.2.0PE OpenAPI subset).

This is an offline schema check. It does not prove the tenant imports or runs the
assets; that remains a signed-in tenant test (docs/PERSON_C_ACCEPTANCE_TESTS.md).
"""

import json
import re
import unittest
from pathlib import Path

from coreiot.tools import build_exports, ota_package

ROOT = Path(__file__).resolve().parents[2]
EXPORTS = ROOT / "coreiot" / "exports"
API = json.loads((EXPORTS / "platform" / "coreiot-api.subset.json").read_text(encoding="utf-8"))
SCHEMAS = API["schemas"]


def load(path: str):
    return json.loads((EXPORTS / path).read_text(encoding="utf-8"))


class PlatformCompatibilityTests(unittest.TestCase):
    def test_snapshot_is_the_coreiot_42_platform(self):
        self.assertEqual(API["version"], "4.2.0PE")

    def test_notification_assets_use_supported_fields_and_triggers(self):
        rule = load("notifications/high-humidity.notification-rule.json")
        self.assertLessEqual(set(rule), set(SCHEMAS["NotificationRule"]))
        trigger = SCHEMAS["AlarmNotificationRuleTriggerConfig"]
        self.assertIn(rule["triggerConfig"]["triggerType"], trigger["triggerType"])
        self.assertLessEqual(set(rule["triggerConfig"]["notifyOn"]), set(trigger["notifyOn"]))
        self.assertLessEqual(set(rule["triggerConfig"]["alarmSeverities"]), set(trigger["alarmSeverities"]))
        web = load("notifications/high-humidity.notification-template.json")["configuration"]["deliveryMethodsTemplates"]["WEB"]
        self.assertLessEqual(set(web), set(SCHEMAS["WebDeliveryMethodNotificationTemplate"]))

    def test_widget_type_fields_are_accepted_by_post_widget_type(self):
        widget = load("widgets/smart-classroom-command-control.widget.json")
        self.assertLessEqual(set(widget), set(SCHEMAS["WidgetTypeDetails"]))
        self.assertIn("POST /api/widgetType", API["endpoints"])
        self.assertRegex(widget["fqn"], r"^[a-z0-9_]+$")

    def test_dashboards_reference_only_system_widgets_or_the_exported_tenant_widget(self):
        widget_fqn = "tenant." + load("widgets/smart-classroom-command-control.widget.json")["fqn"]
        for path in sorted((EXPORTS / "dashboards").glob("*.json")):
            dashboard = json.loads(path.read_text(encoding="utf-8"))
            self.assertLessEqual(set(dashboard), set(SCHEMAS["Dashboard"]) | {"configuration", "title"}, path.name)
            for widget in dashboard["configuration"]["widgets"].values():
                fqn = widget["typeFullFqn"]
                self.assertTrue(fqn.startswith("system.") or fqn == widget_fqn, f"{path.name}: {fqn}")

    def test_ota_requests_match_the_ota_package_api(self):
        body_fields = set(SCHEMAS["SaveOtaPackageInfoRequest"])
        report = ota_package.PackageReport(
            title=ota_package.DEFAULT_TITLE, version="1.1.0", image="firmware.bin", size=1, sha256="0" * 64,
            chip="ESP32-S3", app_project="", app_version="", app_build_date="", ota_slot_bytes=2, ota_slots=[],
            slot_headroom_bytes=1,
        )
        requests = ota_package.coreiot_requests(report)
        self.assertLessEqual(set(requests["createPackage"]["body"]), body_fields)
        self.assertIn(requests["createPackage"]["body"]["type"], SCHEMAS["SaveOtaPackageInfoRequest"]["type"])
        upload = API["endpoints"]["POST /api/otaPackage/{otaPackageId}"]
        self.assertIn("SHA256", upload["checksumAlgorithm"]["enum"])
        self.assertIn("firmwareId", SCHEMAS["Device"])  # per-device assignment exists

    def test_device_api_endpoints_used_by_person_a_ota_client_exist(self):
        firmware = API["endpoints"]["GET /api/v1/{deviceToken}/firmware"]
        self.assertTrue(firmware["title"]["required"] and firmware["version"]["required"])
        attributes = API["endpoints"]["GET /api/v1/{deviceToken}/attributes"]
        self.assertIn("sharedKeys", attributes)
        # Recorded risk: the published schema marks clientKeys required, while the firmware and
        # tests/coreiot/ota_delivery.py send only sharedKeys. Verify on the virtual OTA device.
        self.assertTrue(attributes["clientKeys"]["required"])
        source = (ROOT / "firmware/src/coreiot_ota.cpp").read_text(encoding="utf-8")
        self.assertIn("/attributes?sharedKeys=", source)
        self.assertIn("/firmware?title=", source)

    def test_exports_are_current_and_free_of_secrets(self):
        self.assertEqual(build_exports.build(check=True), [])
        for path in EXPORTS.rglob("*.json"):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text), path.name)

    def test_secret_scanner_detects_tokens_and_unreplaced_ids(self):
        self.assertTrue(build_exports.secret_findings("x.json", '{"token": "A1b2C3d4E5f6G7h8"}'))
        self.assertTrue(build_exports.secret_findings("x.json", '"url": "https://app.coreiot.io/api/v1/abcdEFGH12345678"'))
        self.assertTrue(build_exports.secret_findings("notifications/high-humidity.notification-target.json", '{"usersIds": ["a"]}'))
        self.assertEqual(build_exports.secret_findings("x.json", '{"token": "${token}"}'), [])


if __name__ == "__main__":
    unittest.main()
