"""OTA package validation (T14, Person C side): wrong-board and oversize images are refused."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from coreiot.tools import ota_package as tool

BUILD = Path(tool.BUILD)


def image(size=4096, chip=0x0009, magic=0xE9, desc=True) -> bytes:
    data = bytearray(size)
    data[0] = magic
    data[12:14] = chip.to_bytes(2, "little")
    if desc:
        offset = tool.APP_DESC_OFFSET
        data[offset:offset + 4] = tool.APP_DESC_MAGIC.to_bytes(4, "little")
        data[offset + 16:offset + 21] = b"1.2.3"
        data[offset + 48:offset + 55] = b"project"
    return bytes(data)


def partitions(*slots: int) -> bytes:
    entries = [(1, 2, 0x9000, 0x5000, b"nvs")]  # data/nvs
    entries += [(0, 0x10 + index, 0x10000 + index * 0x330000, size, f"app{index}".encode())
                for index, size in enumerate(slots)]
    out = bytearray()
    for kind, subtype, offset, size, label in entries:
        out += tool.PARTITION_MAGIC + bytes([kind, subtype]) + offset.to_bytes(4, "little") + size.to_bytes(4, "little")
        out += label.ljust(16, b"\0") + bytes(4)
    return bytes(out + b"\xff" * 32)


class OtaPackageTests(unittest.TestCase):
    def files(self, image_bytes, table_bytes):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        image_path = Path(directory.name) / "firmware.bin"
        table_path = Path(directory.name) / "partitions.bin"
        image_path.write_bytes(image_bytes)
        table_path.write_bytes(table_bytes)
        return image_path, table_path

    def test_valid_esp32_s3_image_reports_metadata_and_requests(self):
        img, table = self.files(image(5000), partitions(3342336, 3342336))
        report = tool.validate(img, table, title=tool.DEFAULT_TITLE, version="1.1.0")
        self.assertEqual((report.size, report.chip, report.ota_slot_bytes), (5000, "ESP32-S3", 3342336))
        self.assertEqual(len(report.sha256), 64)
        self.assertEqual((report.app_version, report.app_project), ("1.2.3", "project"))
        requests = tool.coreiot_requests(report)
        self.assertEqual(requests["createPackage"]["body"]["type"], "FIRMWARE")
        self.assertIn("checksumAlgorithm=SHA256", requests["uploadBinary"]["path"])
        self.assertIn(report.sha256, requests["uploadBinary"]["path"])
        self.assertEqual(requests["nvsApproval"], {"fw_size": 5000, "fw_sha256": report.sha256})
        self.assertIn("${otaLabProfileId}", json.dumps(requests))

    def test_wrong_board_or_not_an_application_is_refused(self):
        table = partitions(3342336, 3342336)
        for data, message in (
            (image(chip=0x0000), "built for ESP32, not ESP32-S3"),
            (image(chip=0x0005), "ESP32-C3"),
            (image(magic=0x00), "magic byte"),
            (image(desc=False), "descriptor missing"),
            (b"\xe9" * 40, "too small"),
        ):
            img, tbl = self.files(data, table)
            with self.subTest(message=message), self.assertRaisesRegex(tool.PackageError, message):
                tool.validate(img, tbl, title=tool.DEFAULT_TITLE, version="1.1.0")

    def test_image_must_fit_the_smallest_ota_slot(self):
        img, table = self.files(image(8193), partitions(8192, 9000))
        with self.assertRaisesRegex(tool.PackageError, "OTA slot holds 8192"):
            tool.validate(img, table, title=tool.DEFAULT_TITLE, version="1.1.0")

    def test_partition_table_without_two_ota_slots_is_refused(self):
        for table in (partitions(3342336), b"\xff" * 64):
            img, tbl = self.files(image(), table)
            with self.assertRaises(tool.PackageError):
                tool.validate(img, tbl, title=tool.DEFAULT_TITLE, version="1.1.0")

    def test_version_and_title_are_validated(self):
        img, table = self.files(image(), partitions(3342336, 3342336))
        for title, version in ((tool.DEFAULT_TITLE, "1.1"), (tool.DEFAULT_TITLE, "v1.1.0"), ("bad title", "1.1.0"), ("", "1.0.0")):
            with self.subTest(title=title, version=version), self.assertRaises(tool.PackageError):
                tool.validate(img, table, title=title, version=version)

    def test_cli_exit_codes(self):
        img, table = self.files(image(chip=0), partitions(3342336, 3342336))
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(tool.main(["--image", str(img), "--partitions", str(table), "--version", "1.1.0"]), 1)
            self.assertEqual(tool.main(["--env", "does_not_exist", "--version", "1.1.0"]), 2)
        self.assertIn("REFUSED", err.getvalue())
        self.assertEqual(out.getvalue(), "")

    @unittest.skipUnless((BUILD / "yolo_uno_coreiot_110" / "firmware.bin").is_file(),
                         "Person A's yolo_uno_coreiot_110 build is not present (run pio run -d firmware -e yolo_uno_coreiot_110)")
    def test_person_a_release_build_is_a_valid_yolouno_package(self):
        report = tool.validate(BUILD / "yolo_uno_coreiot_110" / "firmware.bin",
                               BUILD / "yolo_uno_coreiot_110" / "partitions.bin",
                               title=tool.DEFAULT_TITLE, version="1.1.0")
        self.assertEqual((report.chip, report.ota_slot_bytes), ("ESP32-S3", 3342336))
        self.assertGreater(report.slot_headroom_bytes, 0)


if __name__ == "__main__":
    unittest.main()
