"""Package only the Arduino library, examples and public docs (no vendor PDF/builds)."""
from pathlib import Path
import json
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
version = next(line.split("=", 1)[1] for line in (root / "library.properties").read_text().splitlines() if line.startswith("version="))
if json.loads((root / "library.json").read_text(encoding="utf-8"))["version"] != version:
    raise ValueError("library.json version differs from library.properties")
out = root / "dist" / f"NNC6521-{version}.zip"
out.parent.mkdir(exist_ok=True)
files = [root / name for name in ("library.properties", "library.json", "README.md", "keywords.txt")]
for directory in ("src", "examples", "docs", "extras"):
    files.extend(p for p in (root / directory).rglob("*") if p.is_file()
                 and not any(part in (".pio", "__pycache__", "logs") for part in p.parts)
                 and p.suffix not in (".pyc", ".log"))
with ZipFile(out, "w", ZIP_DEFLATED) as archive:
    for file in sorted(files):
        archive.write(file, "NNC6521/" + file.relative_to(root).as_posix())
print(out)
