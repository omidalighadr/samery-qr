# Samery QR

[![QR CLI tests](https://github.com/omidalighadr/samery-qr/actions/workflows/tests.yml/badge.svg)](https://github.com/omidalighadr/samery-qr/actions/workflows/tests.yml)

A local Python CLI and API for decoding QR codes in images, including rotated and transparent labels, animated images, and arbitrary binary payloads. The decoder does not open embedded links.

## Install

Requires Python 3.12+. Install the released version with Git:

```sh
python -m pip install "git+https://github.com/omidalighadr/samery-qr.git@v0.2.0"
```

For the current options below, install the source on `main` with `python -m pip install .` from a local checkout. See the [v0.2.0 release](https://github.com/omidalighadr/samery-qr/releases/tag/v0.2.0).

## Quick start

```sh
samery-qr image.png
samery-qr --json image.png
samery-qr --count sheet.png
samery-qr --json - < "photos/QR code.jpg"
```

Use `samery-qr --version` to check the running CLI. PNG and JPEG are supported, including rotated images. For direct use from the checkout, run `python scan_qr.py`.

## Output and scanning options

| Option | Behavior |
| --- | --- |
| `--json` | JSON array of decoded strings, preserving embedded line breaks. |
| `--plain-text --json` | Preserve decoded control characters in JSON. |
| `--base64-json` | JSON array of original payload bytes encoded in Base64. |
| `--count` | Number of detections; zero is a valid result. |
| `--null` | UTF-8 payloads separated by NUL; rejects embedded zero bytes. |
| `--allow-empty` | JSON output may return an empty array for a readable image. |
| `--frame N` | Scan a one-based image frame; default is 1. |
| `--all-frames` | Scan every frame in order. |
| `--unique`, `--unique-bytes` | Deduplicate by decoded payload or original bytes. |
| `--quiet` | Validate via exit status without printing payloads. |

`--allow-empty` requires JSON output and cannot be combined with `--require-single`. Avoid assuming detections follow visual reading order. Count requirements are evaluated before deduplication.

```sh
samery-qr --all-frames --json --unique animation.gif
samery-qr --count --unique-bytes sheet.png
samery-qr --null --expect-count 3 sheet.png > payloads.bin
```

## Validate a label

| Requirement | Option |
| --- | --- |
| Exactly one code | `--require-single` |
| Exactly N detections | `--expect-count N` |
| Exact decoded string | `--expect-text TEXT` |
| Exact UTF-8 text file | `--expect-file PATH` |
| Exact original bytes | `--expect-bytes-file PATH` |
| SHA-256 of original bytes | `--expect-sha256 HEX` |

```sh
samery-qr --quiet --require-single --expect-text "https://example.com/qr" label.png
samery-qr --quiet --require-single --expect-bytes-file expected.bin label.png
samery-qr --quiet --require-single --expect-sha256 "$DIGEST" label.png
```

Text validation compares decoded characters, including case, whitespace and control characters. A literal marker such as `<NUL>` cannot match an actual control character. Use an expectation file for long or multiline values; its trailing newline is part of the expected payload. A digest checks content integrity.

## Python API

```python
from scan_qr import decode_qr, decode_qr_bytes

text = decode_qr("photo.png")
raw = decode_qr_bytes("photo.png")

with open("label.png", "rb") as source:
    values = decode_qr(source, frame=None)
```

Both functions accept paths or caller-owned binary streams. A valid image with no readable code returns an empty list. Use `frame=None` to scan all frames; invalid image inputs raise an error.

## Exit codes and troubleshooting

| Result | What to check |
| --- | --- |
| 0 | Scan or validation completed successfully. |
| 1 | No readable QR code or a requirement was unmet. Try the original image with its contrast and border intact; use `--count` to debug counts. |
| 2 | Image or arguments could not be read. Check the file, permissions, and input stream. |

Use JSON for arbitrary decoded text, including control characters. For a result file that must survive a failed scan, write to a temporary file and replace the destination only after success:

```sh
result=$(mktemp ./qr-result.XXXXXX) || exit 1
if samery-qr --json image.png > "$result"; then
  mv "$result" decoded.json
else
  rm -f "$result"
fi
```

## Practical workflows

- [Remove repeated detections from an animation](docs/animation.md)
- [Export the first binary payload](docs/binary-export.md)
- [Check a label with an exact text file](docs/text-label.md)
- [Handle images with no QR code](docs/blank-images.md)
- [Inspect a particular image frame](docs/selected-frame.md)

## Development

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install . ruff==0.12.0
ruff check .
ruff format --check .
python -m unittest discover -s tests -v
```

CI runs on Python 3.12 and 3.13. Tests use generated QR images and verify exact payloads, transparent backgrounds, frame handling, validation, binary output and CLI errors.

Uses Pillow and ZXing-C++. The CLI workflow was inspired by [unqr](https://github.com/xeptore/unqr).
