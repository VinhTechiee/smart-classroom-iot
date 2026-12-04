"""Configure PlatformIO to run the authenticated OTA uploader."""

import os
import sys

from SCons.Script import COMMAND_LINE_TARGETS

Import("env")

if "upload" in COMMAND_LINE_TARGETS:
    password = os.environ.get("OTA_PASSWORD")
    if not password:
        raise RuntimeError("Set OTA_PASSWORD in your local environment before OTA upload.")

    env["ENV"]["OTA_PASSWORD"] = password
    # On Windows, the firewall rule belongs to the base interpreter.
    python_path = getattr(sys, "_base_executable", sys.executable) if os.name == "nt" else sys.executable
    env.Replace(
        OTA_PYTHON=python_path,
        UPLOADCMD='"$OTA_PYTHON" "$PROJECT_DIR/scripts/run_espota.py" "$UPLOADER" $UPLOADERFLAGS -f "$SOURCE"',
    )
    env.Append(UPLOADERFLAGS=["--port=3232"])
