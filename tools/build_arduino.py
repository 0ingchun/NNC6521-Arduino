"""Compile with installed Arduino cores; no uploads or package changes."""
import argparse
from pathlib import Path
import shutil
import subprocess
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {
    "stm32": "STMicroelectronics:stm32:GenF1:pnum=BLUEPILL_F103C8",
    "nrf52": "adafruit:nrf52:feather52840",
    "nrf5": "sandeepmistry:nRF5:Generic_nRF51822",
    "ch32": "WCH:ch32v:CH32V20x_EVT:pnum=CH32V203C8",
    "avr": "arduino:avr:uno",
    "esp32": "esp32:esp32:esp32",
    "esp32c6": "esp32:esp32:esp32c6:CDCOnBoot=default,UploadSpeed=115200",
    "esp8266": "esp8266:esp8266:nodemcuv2",
    "rp2040": "rp2040:rp2040:rpipico",
    "rp2350": "rp2040:rp2040:rpipico2",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--family", choices=TARGETS, required=True)
    parser.add_argument("--example", default="FullControl")
    parser.add_argument("--all-examples", action="store_true")
    parser.add_argument("--cli", default=shutil.which("arduino-cli"))
    parser.add_argument("--host-python", action="store_true", help="RP core: override three Python hooks with this working interpreter (no global changes)")
    args = parser.parse_args()
    cli = args.cli
    if not cli:
        candidate = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Arduino IDE/resources/app/lib/backend/resources/arduino-cli.exe"
        if candidate.is_file():
            cli = str(candidate)
    if not cli:
        parser.error("arduino-cli not found; use --cli PATH")
    sketches = sorted(p for p in (ROOT / "examples").iterdir() if p.is_dir()) if args.all_examples else [ROOT / "examples" / args.example]
    failed = False
    for sketch in sketches:
        dest = ROOT / "tmp" / "arduino-build" / args.family / sketch.name
        dest.mkdir(parents=True, exist_ok=True)
        command = [cli, "compile", "--fqbn", TARGETS[args.family], "--library", str(ROOT),
                   "--build-path", str(dest), "--jobs", "4", str(sketch)]
        if args.host_python:
            if args.family not in ("rp2040", "rp2350"):
                parser.error("--host-python is only for the RP2040 Arduino core")
            hooks = {
                "recipe.hooks.sketch.prebuild.pattern": '"{runtime.platform.path}/tools/signing.py" --mode header --publickey "{build.source.path}/public.key" --out "{build.path}/core/Updater_Signing.h"',
                "recipe.hooks.linking.prelink.1.pattern": '"{runtime.platform.path}/tools/simplesub.py" --input "{runtime.platform.path}/lib/{build.chip}/memmap_default.ld" --out "{build.path}/memmap_default.ld" --sub __FLASH_LENGTH__ {build.flash_length} --sub __EEPROM_START__ {build.eeprom_start} --sub __FS_START__ {build.fs_start} --sub __FS_END__ {build.fs_end} --sub __RAM_LENGTH__ {build.ram_length} --sub __PSRAM_LENGTH__ {build.psram_length}',
                "recipe.objcopy.bin.2.pattern": '"{runtime.platform.path}/tools/signing.py" --mode sign --privatekey "{build.source.path}/private.key" --bin "{build.path}/{build.project_name}.bin" --out "{build.path}/{build.project_name}.bin.signed"',
            }
            for key, value in hooks.items(): command.extend(["--build-property", f'{key}="{sys.executable}" -I {value}'])
        print(f"Building {args.family}: {sketch.name}", flush=True)
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        log = result.stdout.decode("utf-8", errors="replace")
        (dest / "compile.log").write_text(log, encoding="utf-8")
        print(log[-5000:] if result.returncode else "\n".join(log.splitlines()[-5:]), flush=True)
        print("FAIL" if result.returncode else "PASS", flush=True)
        failed |= result.returncode != 0
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
