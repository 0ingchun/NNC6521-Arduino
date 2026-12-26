"""Compile all examples with PlatformIO; never upload to hardware."""
import argparse
from pathlib import Path
import subprocess
import tempfile
import shutil

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", default="atmelavr@5.1.0")
    parser.add_argument("--board", default="uno")
    parser.add_argument("--pio", default="pio")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="nnc6521-build-") as temporary:
        project = Path(temporary)
        (project / "src").mkdir()
        (project / "platformio.ini").write_text(
            "[env:check]\n"
            f"platform = {args.platform}\nboard = {args.board}\n"
            "framework = arduino\n"
            f"lib_deps = NNC6521=symlink://{ROOT.as_posix()}\n",
            encoding="utf-8",
        )
        for sketch in sorted((ROOT / "examples").glob("*/*.ino")):
            print(f"\nCompiling {sketch.parent.name} for {args.board}", flush=True)
            # Examples declare everything before use; no Arduino auto-prototypes needed.
            (project / "src" / "main.cpp").write_text(
                '#include <Arduino.h>\n' + sketch.read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            for header in sketch.parent.glob("*.h"):
                shutil.copy2(header, project / "src" / header.name)
            subprocess.run([args.pio, "run", "--project-dir", str(project)], check=True)


if __name__ == "__main__":
    main()
