"""The Android app is the same program without the parts that need Windows, see android/README.md.

`ACTIVE` is also true on the PC when TEMPESTEDIT_PHONE is 1, to try the phone's pages there.
"""

from __future__ import annotations

import os
import sys

ACTIVE = sys.platform == "android" or os.environ.get("TEMPESTEDIT_PHONE") == "1"

# What needs programs or libraries that do not exist for phones: LibreOffice, Calibre, 7-Zip, the text
# recognition of Windows, and the encoders for HEIC and JPEG XL.
NO_OPERATIONS = ("document.", "ebook.", "archive.", "pdf.ocr")
NO_PICTURES = ("heic", "jxl")


def lacks(operation: str) -> bool:
    return ACTIVE and operation.startswith(NO_OPERATIONS)
