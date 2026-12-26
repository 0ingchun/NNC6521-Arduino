"""Execute a UTF-8 JavaScript file using the local EasyEDA API gateway."""
import argparse
import json
import urllib.request
import urllib.error
from pathlib import Path


def execute(code):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for port in range(49620, 49630):
        base = f"http://127.0.0.1:{port}"
        try:
            health = json.load(opener.open(base + "/health", timeout=0.4))
        except Exception:
            continue
        if health.get("service") != "easyeda-bridge":
            continue
        if not health.get("edaConnected"):
            raise RuntimeError("EasyEDA gateway is running but no editor is connected")
        request = urllib.request.Request(base + "/execute",
            data=json.dumps({"code": code}).encode(),
            headers={"Content-Type": "application/json"})
        try:
            result = json.load(opener.open(request, timeout=120))
        except urllib.error.HTTPError as error:
            raise RuntimeError(error.read().decode('utf-8', errors='replace')) from error
        if not result.get("success"):
            raise RuntimeError(json.dumps(result, ensure_ascii=False))
        return result.get("result")
    raise RuntimeError("EasyEDA bridge was not found")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("script", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = execute(args.script.read_text(encoding="utf-8-sig"))
    data = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(data, encoding="utf-8")
        print(args.output)
    else:
        print(data)
