"""Validate a firmware image before it is uploaded to CoreIOT as an OTA package (T14).

    python coreiot/tools/ota_package.py --env yolo_uno_coreiot_110 --version 1.1.0
    python coreiot/tools/ota_package.py --image path/firmware.bin --partitions path/partitions.bin --version 1.1.0

The check is read-only and offline. It refuses an image that is not an ESP32-S3
application, does not fit the target build's OTA slot, or has an invalid
version, so a package built for the wrong board is caught before upload. On
success it prints the metadata CoreIOT needs (title, version, size, SHA-256),
the request bodies for the CoreIOT 4.2 REST API, and the NVS values Person A's
OTA client uses to approve exactly this image (fw_size, fw_sha256).
No token is read or printed; placeholders such as ${otaLabProfileId} stay as text.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "firmware" / ".pio" / "build"
DEFAULT_TITLE = "smart-classroom-yolouno"  # FW TITLE in firmware/src/coreiot_ota.cpp (Person A)

IMAGE_MAGIC = 0xE9
CHIP_IDS = {0x0000: "ESP32", 0x0002: "ESP32-S2", 0x0005: "ESP32-C3", 0x0009: "ESP32-S3", 0x000C: "ESP32-C2",
            0x000D: "ESP32-C6", 0x0010: "ESP32-H2"}
ESP32_S3 = 0x0009
APP_DESC_OFFSET = 24 + 8  # esp_image_header_t + first esp_image_segment_header_t
APP_DESC_MAGIC = 0xABCD5432
PARTITION_MAGIC = b"\xaa\x50"
VERSION = re.compile(r"\d{1,6}\.\d{1,6}\.\d{1,6}\Z")


class PackageError(ValueError):
    pass


@dataclass(frozen=True)
class Partition:
    label: str
    type: int
    subtype: int
    offset: int
    size: int


@dataclass(frozen=True)
class PackageReport:
    title: str
    version: str
    image: str
    size: int
    sha256: str
    chip: str
    app_project: str
    app_version: str
    app_build_date: str
    ota_slot_bytes: int
    ota_slots: list[str]
    slot_headroom_bytes: int


def parse_partitions(data: bytes) -> list[Partition]:
    """Parse an ESP-IDF binary partition table (32-byte entries, magic 0xAA50)."""
    entries = []
    for offset in range(0, len(data) - 31, 32):
        entry = data[offset:offset + 32]
        if entry[:2] != PARTITION_MAGIC:
            break
        label = entry[12:28].split(b"\0", 1)[0].decode("ascii", "replace")
        entries.append(Partition(label, entry[2], entry[3], int.from_bytes(entry[4:8], "little"),
                                 int.from_bytes(entry[8:12], "little")))
    if not entries:
        raise PackageError("partitions.bin contains no partition entries")
    return entries


def ota_slots(partitions: list[Partition]) -> list[Partition]:
    """Application partitions with subtype ota_0..ota_15 (0x10-0x1F)."""
    slots = [p for p in partitions if p.type == 0x00 and 0x10 <= p.subtype <= 0x1F]
    if len(slots) < 2:
        raise PackageError("the partition table has fewer than two OTA app slots; OTA is not possible")
    return slots


def _text(field: bytes) -> str:
    return field.split(b"\0", 1)[0].decode("ascii", "replace")


def inspect_image(image: bytes, expected_chip: int = ESP32_S3) -> dict:
    if len(image) < APP_DESC_OFFSET + 128:
        raise PackageError("file is too small to be an ESP-IDF application image")
    if image[0] != IMAGE_MAGIC:
        raise PackageError("not an ESP-IDF application image (magic byte is not 0xE9)")
    chip = int.from_bytes(image[12:14], "little")
    if chip != expected_chip:
        raise PackageError(f"image is built for {CHIP_IDS.get(chip, hex(chip))}, not {CHIP_IDS[expected_chip]}")
    desc = image[APP_DESC_OFFSET:APP_DESC_OFFSET + 256]
    if int.from_bytes(desc[:4], "little") != APP_DESC_MAGIC:
        raise PackageError("application descriptor missing (not an app image, maybe a bootloader or merged image)")
    return {
        "chip": CHIP_IDS[chip],
        "app_version": _text(desc[16:48]),
        "app_project": _text(desc[48:80]),
        "app_build_date": f"{_text(desc[96:112])} {_text(desc[80:96])}".strip(),
    }


def validate(image_path: Path, partitions_path: Path, *, title: str, version: str) -> PackageReport:
    if not VERSION.fullmatch(version):
        raise PackageError("version must be MAJOR.MINOR.PATCH, e.g. 1.1.0")
    if not title or len(title) > 64 or not re.fullmatch(r"[A-Za-z0-9._-]+", title):
        raise PackageError("title must be 1-64 characters from A-Z a-z 0-9 . _ -")
    image = image_path.read_bytes()
    details = inspect_image(image)
    slots = ota_slots(parse_partitions(partitions_path.read_bytes()))
    capacity = min(slot.size for slot in slots)
    if len(image) > capacity:
        raise PackageError(f"image is {len(image)} bytes but the OTA slot holds {capacity} bytes")
    return PackageReport(
        title=title, version=version, image=str(image_path), size=len(image),
        sha256=hashlib.sha256(image).hexdigest(), ota_slot_bytes=capacity,
        ota_slots=[f"{slot.label}@0x{slot.offset:X}" for slot in slots],
        slot_headroom_bytes=capacity - len(image), **details,
    )


def coreiot_requests(report: PackageReport) -> dict:
    """Bodies for POST /api/otaPackage and the follow-up binary upload (CoreIOT 4.2.0PE OpenAPI)."""
    return {
        "createPackage": {
            "method": "POST", "path": "/api/otaPackage",
            "body": {
                "title": report.title, "version": report.version, "tag": f"{report.title}-{report.version}",
                "type": "FIRMWARE", "usesUrl": False,
                "deviceProfileId": {"entityType": "DEVICE_PROFILE", "id": "${otaLabProfileId}"},
                "additionalInfo": {"description": f"{report.chip} app image, {report.size} bytes"},
            },
        },
        "uploadBinary": {
            "method": "POST",
            "path": f"/api/otaPackage/${{otaPackageId}}?checksumAlgorithm=SHA256&checksum={report.sha256}",
            "multipartField": "file", "file": Path(report.image).name,
        },
        "assignToOneDevice": "Entities > Devices > classroom-ota-board > Firmware: select this package "
                             "(or set firmwareId on that device only; keep the profile assignment empty)",
        "nvsApproval": {"fw_size": report.size, "fw_sha256": report.sha256},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--env", help="PlatformIO environment built under firmware/.pio/build, e.g. yolo_uno_coreiot_110")
    source.add_argument("--image", type=Path, help="Application image (firmware.bin)")
    parser.add_argument("--partitions", type=Path, help="partitions.bin of the same build (required with --image)")
    parser.add_argument("--version", required=True, help="Package version, MAJOR.MINOR.PATCH")
    parser.add_argument("--title", default=DEFAULT_TITLE, help=f"Package title (default {DEFAULT_TITLE})")
    args = parser.parse_args(argv)
    if args.env:
        if not re.fullmatch(r"[A-Za-z0-9_]+", args.env):
            parser.error("--env must be a PlatformIO environment name")
        image, partitions = BUILD / args.env / "firmware.bin", BUILD / args.env / "partitions.bin"
    else:
        if args.partitions is None:
            parser.error("--image needs --partitions from the same build")
        image, partitions = args.image, args.partitions
    try:
        report = validate(image, partitions, title=args.title, version=args.version)
    except FileNotFoundError as exc:
        print(f"REFUSED: {exc.filename} not found (build the environment first)", file=sys.stderr)
        return 2
    except PackageError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"evidence": "ota package validation", "package": asdict(report),
                      "coreiot": coreiot_requests(report)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
