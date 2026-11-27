#!/usr/bin/env python3
"""Generate raster images through a compatible HeyRoute API endpoint."""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_CONFIG = Path(os.environ.get("HEYROUTE_IMAGEGEN_CONFIG", Path.home() / ".config" / "heyroute-imagegen" / "config.json")).expanduser()
GPT_MODELS = {
    "gpt-image-2.6",
    "gpt-image-2.6-4k",
    "gpt-image-2.6-flare",
    "gpt-image-2.6-flare-4k-pro",
    "gpt-image-2.6-sunburst",
    "gpt-image-2.6-sunburst-4k-pro",
    "gpt-image-2.5",
    "gpt-image-2.5-flare",
    "gpt-image-2.5-sunburst",
    "gpt-image-2",
}
BANANA_MODELS = {"nano-banana-2", "nano-banana-pro"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", help="Prompt text; use --prompt-file for long prompts")
    parser.add_argument("--prompt-file", type=Path)
    parser.add_argument("--model", default="gpt-image-2.6")
    parser.add_argument("--size", default="2048x2048")
    parser.add_argument("--quality", default="high", choices=("low", "medium", "high", "auto"))
    parser.add_argument("--format", default="png", choices=("png", "jpeg", "webp"))
    parser.add_argument("--output-dir", type=Path, default=Path("output/imagegen"))
    parser.add_argument("--output", help="Optional output filename; defaults to a model-based name")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--image", type=Path, action="append", default=[], help="Reference/edit image; repeat as needed")
    parser.add_argument("--dry-run", action="store_true", help="Validate settings without making a network request")
    args = parser.parse_args()
    if bool(args.prompt) == bool(args.prompt_file):
        parser.error("Provide exactly one of --prompt or --prompt-file")
    return args


def prompt_for(args: argparse.Namespace) -> str:
    prompt = args.prompt if args.prompt is not None else args.prompt_file.read_text(encoding="utf-8-sig")
    prompt = prompt.strip()
    if not prompt:
        raise ValueError("Prompt is empty")
    return prompt


def load_config(path: Path) -> tuple[str, str]:
    config = {}
    if path.is_file():
        config = json.loads(path.read_text(encoding="utf-8-sig"))
    key = os.environ.get("HEYROUTE_API_KEY") or config.get("key")
    url = os.environ.get("HEYROUTE_BASE_URL") or config.get("url")
    if not isinstance(key, str) or not key.strip() or not isinstance(url, str) or not url.strip():
        raise ValueError("Configure HEYROUTE_API_KEY and HEYROUTE_BASE_URL, or provide a JSON config with 'key' and 'url'")
    # Permit either a raw URL or Markdown link notation copied from a settings page.
    match = re.search(r"https?://[^\s)\]>]+", url)
    if not match:
        raise ValueError("The configured provider URL is invalid")
    parsed = urllib.parse.urlsplit(match.group(0).rstrip(".,"))
    root = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", ""))
    if not parsed.path.rstrip("/").endswith("/v1"):
        root += "/v1"
    return key.strip(), root


def image_url_bytes(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Codex-HeyRoute-Imagegen/1.0"})
    with urllib.request.urlopen(request, timeout=180) as response:
        return response.read()


def decode_payload(payload: object) -> bytes:
    def scan(value: object) -> bytes | None:
        if isinstance(value, dict):
            for key in ("b64_json", "image_base64", "base64", "result"):
                raw = value.get(key)
                if not isinstance(raw, str) or not raw:
                    continue
                if raw.startswith("data:image/") and "," in raw:
                    return base64.b64decode(raw.split(",", 1)[1])
                if raw.startswith(("https://", "http://")):
                    return image_url_bytes(raw)
                try:
                    decoded = base64.b64decode(raw, validate=True)
                    if decoded.startswith((b"\x89PNG", b"\xff\xd8", b"RIFF")):
                        return decoded
                except Exception:
                    pass
            for key in ("url", "image_url"):
                raw_url = value.get(key)
                if isinstance(raw_url, str) and raw_url.startswith(("https://", "http://")):
                    return image_url_bytes(raw_url)
            for nested in value.values():
                result = scan(nested)
                if result:
                    return result
        elif isinstance(value, list):
            for nested in value:
                result = scan(nested)
                if result:
                    return result
        return None

    result = scan(payload)
    if result:
        return result
    raise ValueError("Provider returned no supported image payload")


def verify_image(data: bytes) -> tuple[str, int, int]:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        if len(data) < 24:
            raise ValueError("Truncated PNG response")
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        return "png", width, height
    if data.startswith(b"\xff\xd8"):
        # Use Pillow when available to read JPEG dimensions; keep the core tool stdlib-only.
        try:
            from PIL import Image
            from io import BytesIO
            with Image.open(BytesIO(data)) as image:
                return "jpeg", image.width, image.height
        except Exception:
            return "jpeg", 0, 0
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        try:
            from PIL import Image
            from io import BytesIO
            with Image.open(BytesIO(data)) as image:
                return "webp", image.width, image.height
        except Exception:
            return "webp", 0, 0
    raise ValueError("Provider returned bytes that are not a PNG, JPEG, or WebP image")


def build_request(args: argparse.Namespace, prompt: str, key: str, root: str) -> tuple[str, bytes, str]:
    model = args.model
    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
    if model in BANANA_MODELS:
        endpoint = root + "/images/generations"
        headers["Content-Type"] = "application/json"
        body = {
            "model": model,
            "prompt": prompt,
            "size": args.size,
            "quality": args.quality,
            "n": 1,
            "response_format": "b64_json",
        }
        if args.image:
            raise ValueError("Reference-image editing for Banana has not been validated in this workflow")
        return endpoint, json.dumps(body, ensure_ascii=False).encode("utf-8"), headers

    if model not in GPT_MODELS:
        raise ValueError(f"Unsupported model alias for this skill: {model}")
    endpoint = root + "/responses"
    headers["Content-Type"] = "application/json"
    tool = {"type": "image_generation", "size": args.size, "quality": args.quality, "output_format": args.format}
    content = prompt
    if args.image:
        parts = [{"type": "input_text", "text": prompt}]
        for image_path in args.image:
            import mimetypes
            media = mimetypes.guess_type(image_path.name)[0] or "image/png"
            encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
            parts.append({"type": "input_image", "image_url": f"data:{media};base64,{encoded}"})
        content = [{"role": "user", "content": parts}]
    body = {"model": model, "input": content, "tools": [tool]}
    return endpoint, json.dumps(body, ensure_ascii=False).encode("utf-8"), headers


def main() -> int:
    args = parse_args()
    try:
        prompt = prompt_for(args)
        key, root = load_config(args.config)
        endpoint, body, headers = build_request(args, prompt, key, root)
        host = urllib.parse.urlsplit(endpoint).netloc
        if args.dry_run:
            print(json.dumps({
                "provider_host": host,
                "model": args.model,
                "endpoint_type": "images" if args.model in BANANA_MODELS else "responses",
                "size": args.size,
                "quality": args.quality,
                "format": args.format,
                "reference_images": len(args.image),
                "key_configured": bool(key),
            }, ensure_ascii=False, indent=2))
            return 0

        request = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=360) as response:
            status = response.status
            payload = json.loads(response.read())
        data = decode_payload(payload)
        actual_format, width, height = verify_image(data)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        filename = args.output or f"{args.model}.{actual_format}"
        image_path = args.output_dir / filename
        image_path.write_bytes(data)
        prompt_path = args.output_dir / f"{image_path.stem}.prompt.txt"
        prompt_path.write_text(prompt, encoding="utf-8")
        metadata_path = args.output_dir / f"{image_path.stem}.metadata.json"
        metadata = {
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "provider_host": host,
            "model": args.model,
            "endpoint_type": "images" if args.model in BANANA_MODELS else "responses",
            "http_status": status,
            "requested_size": args.size,
            "actual_size": [width, height],
            "requested_quality": args.quality,
            "requested_format": args.format,
            "actual_format": actual_format,
            "reference_image_count": len(args.image),
            "image_file": image_path.name,
            "prompt_file": prompt_path.name,
            "key_configured": True,
        }
        metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"image": str(image_path.resolve()), "size": [width, height], "format": actual_format,
                          "metadata": str(metadata_path.resolve())}, ensure_ascii=False))
        return 0
    except urllib.error.HTTPError as error:
        print(f"API returned HTTP {error.code}; credentials and raw response were withheld.", file=sys.stderr)
    except urllib.error.URLError as error:
        print(f"API network request failed ({type(error.reason).__name__}); credentials were withheld.", file=sys.stderr)
    except Exception as error:
        print(f"Image generation failed ({type(error).__name__}): {error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
