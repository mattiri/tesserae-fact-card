"""Build the zip for Tesserae's **Widgets → Upload widget**.

The zip holds one folder named after the widget, with only what the widget
needs at runtime. Tests, tools, screenshots and documentation stay out.

Usage:  python3 tools/build_zip.py
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WIDGET_ID = "fact_card"
FILES = ("plugin.json", "server.py", "client.js")


def main() -> None:
    manifest = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
    out = ROOT / f"{WIDGET_ID}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.write(ROOT / name, f"{WIDGET_ID}/{name}")
        for path in sorted((ROOT / "strings").glob("*.json")):
            archive.write(path, f"{WIDGET_ID}/strings/{path.name}")
    print(f"{out} ({out.stat().st_size} bytes), version {manifest['version']}")


if __name__ == "__main__":
    main()
