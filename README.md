# HeyRoute Image Generation Skill

A portable Codex skill and small Python CLI for generating or editing raster images through a HeyRoute-compatible OpenAI-style image API. Defaults to `gpt-image-2.6`. It also routes supported Nano Banana aliases through the Images endpoint.

## Requirements

- Python 3.10 or newer
- A HeyRoute-compatible API account, API key, and base URL
- No third-party Python packages for generation; the script uses Python standard library
- For JPEG/WebP dimension inspection, Pillow is optional. PNG works without it.

## Install the skill in Codex

1. Download or clone this repository.
2. Copy the repository folder into your Codex skills directory as `heyroute-imagegen`:
   - Windows: `%USERPROFILE%\.codex\skills\heyroute-imagegen`
   - macOS/Linux: `~/.codex/skills/heyroute-imagegen`
3. Restart Codex or reload skills.
4. Ask Codex to generate an image. The skill should activate when image generation is requested and native image generation is unavailable, or when you explicitly request the HeyRoute API.

The CLI can also be used directly without an AI agent.

## Configure credentials

Create a private JSON config in your home folder:

- Windows: `%USERPROFILE%\.config\heyroute-imagegen\config.json`
- macOS/Linux: `~/.config/heyroute-imagegen/config.json`

Copy `config.example.json` to that location and replace placeholders:

```json
{
  "key": "YOUR_API_KEY",
  "url": "https://heyroute.ai/v1"
}
```

Alternatively, set `HEYROUTE_API_KEY` and `HEYROUTE_BASE_URL` in the environment used to launch Codex. Set `HEYROUTE_IMAGEGEN_CONFIG` to use a different config-file path. Environment variables take precedence over JSON values.

Do not put real credentials in this repository, prompts, screenshots, or chat messages. Rotate a key immediately if it was published by mistake.

## Check configuration without spending API credits

```bash
python scripts/generate.py --prompt "A simple blue circle on a white background" --dry-run
```

The script prints provider host and whether credentials are configured. It does not send a request in dry-run mode.

## Generate an image

```bash
python scripts/generate.py \
  --prompt "A clean scientific illustration of a three-layer database cylinder" \
  --model gpt-image-2.6 \
  --size 2048x2048 \
  --quality high \
  --output-dir output/imagegen
```

Use `--prompt-file prompt.txt` for long prompts. Default model is `gpt-image-2.6`, size `2048x2048`, quality `high`, and format `png`.

To edit a reference image with GPT Image:

```bash
python scripts/generate.py --prompt-file edit.txt --image source.png --model gpt-image-2.6 --output-dir output/imagegen
```

The first `--image` is the edit target; further `--image` values are references. The current Nano Banana route does not support reference-image editing in this script.

## Supported model routes

- GPT Image aliases in `scripts/generate.py`: Responses API (`POST /responses`) with an `image_generation` tool.
- `nano-banana-2` and `nano-banana-pro`: Images API (`POST /images/generations`).

Model aliases and parameters depend on the provider and can change. A listed alias is not a service guarantee; verify with your configured account. The script never silently substitutes another model.

## Output and privacy

The CLI writes the image, prompt text, and sanitized metadata JSON. Metadata includes model, provider hostname, dimensions, and request settings. It excludes the API key and authorization header. Avoid placing private prompts or reference images in a public repository.

## Troubleshooting

- `Configure HEYROUTE_API_KEY...`: set both environment variables or create the private JSON config at the documented path.
- HTTP error: check account access, model alias, API URL, and provider-side request limits. The CLI omits raw response bodies to reduce credential leakage.
- No image payload: selected endpoint returned an unsupported response. Check provider documentation before changing models.
- Codex does not activate the skill: confirm folder name is `heyroute-imagegen`, `SKILL.md` is at the folder root, and restart Codex.

## License

MIT. See `LICENSE`.
