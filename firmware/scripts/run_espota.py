"""Pass the OTA password to Espressif's uploader without placing it on the command line."""

import logging
import os
import runpy
import sys


if __name__ == "__main__":
    uploader_path, *options = sys.argv[1:]
    uploader = runpy.run_path(uploader_path)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    # The vendor uploader logs its full option set in debug mode.
    options = [option for option in options if option not in ("--debug", "-d")]
    sys.exit(uploader["main"]([*options, "--auth", os.environ["OTA_PASSWORD"]]))
