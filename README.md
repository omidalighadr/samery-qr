# Samery QR

A Python command-line tool that reads QR codes from images. It prints decoded text locally without opening any links. Text mode separates results with newlines. Use `--json` to distinguish separate results from line breaks inside a single QR code.

## Setup

Use Python 3.12 or newer. CI tests Python 3.12 and 3.13.

### Install the released version

With Git installed, run this in your Python environment:

```sh
python -m pip install "git+https://github.com/omidalighadr/samery-qr.git@v0.2.0"
samery-qr --help
```

See the [v0.2.0 release](https://github.com/omidalighadr/samery-qr/releases/tag/v0.2.0) for release notes.

### Install from a local checkout

From the repository root:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install .
```

## Usage

```sh
samery-qr path/to/image.png
```

Run `python scan_qr.py` from the checkout if you prefer invoking the source directly.

PNG and JPEG work, including rotated images. Output goes to standard output; errors go to standard error. Exit codes are `0` for a decoded QR code, `1` when no readable QR is found, and `2` when the image or arguments cannot be read.

### Read from a pipe

Pass `-` to read image bytes from standard input. This works with `--json` too:

```sh
samery-qr --json - < "photos/QR code.jpg"
```

The `-` argument expects image bytes from a pipe or redirection. For a file
already on disk, pass the path directly, as in `samery-qr --json "QR code.jpg"`.

### JSON output

Use `--json` to get an array of decoded strings, which preserves line breaks and separates multiple codes:

```sh
samery-qr --json path/to/image.png
```

```json
["https://example.com/qr"]
```

Errors still use standard error and the same exit codes. On `main`, add
`--allow-empty` with `--json` to return `[]` and exit 0 for a readable
image without QR codes. It still reports unreadable files as errors.

### Count QR codes

```sh
samery-qr --count path/to/image.png
```

Count mode prints a number and succeeds for any readable image, including a
count of zero. It can read from a pipe and cannot be combined with `--json`.

### Use QR results in a shell pipeline

`--null` writes each payload as UTF-8 followed by a zero byte. This keeps a
payload with embedded line breaks intact. Use Base64 JSON if a payload contains a
zero byte.

```sh
samery-qr --count --expect-count 3 sheet.png
samery-qr --null --expect-count 3 sheet.png > payloads.bin
```

Both commands check that the image has exactly three readable codes before
printing results. The count check runs before any `--unique` filtering.

### Require a single result

Use `--require-single` when a script needs exactly one QR code. If there are
zero or multiple results, it exits with code 1 and leaves stdout empty. This
works with text, JSON and count output.

### Save the decoded text

Quote paths that contain spaces. Use shell redirection to save the decoded text to a file:

```sh
samery-qr "photos/QR code.jpg" > decoded.txt
```

If no code is found, try the original image or crop around the QR code while keeping its white border.

Uses Pillow for image loading and ZXing-C++ for QR decoding. The small CLI workflow was inspired by [unqr](https://github.com/xeptore/unqr).


### Preserve an existing result file

The shell opens and truncates a redirected file before starting the scanner.
To keep a previous result when a scan fails, write to a temporary file and move
it after the command exits successfully.

```sh
result=$(mktemp ./qr-result.XXXXXX) || exit 1
if samery-qr --json image.png > "$result"; then
  mv "$result" decoded.json
else
  rm -f "$result"
fi
```

### Separate scanning from opening a link

The scanner only decodes text. A payload can contain a URL, contact info, a
Wi-Fi configuration, or arbitrary text. Inspect the result before passing it
to a browser or another program. QR text printed to a terminal can also
contain control characters. Use JSON mode when recording arbitrary payloads.

### Read animated and multi-page images

The default is the first frame. On `main`, choose a one-based frame number
or scan every frame in sequence:

```sh
samery-qr --frame 2 --json animation.gif
samery-qr --all-frames --count document.tiff
samery-qr --all-frames --json --unique animation.gif
```

With `--all-frames`, the count checks include every detection across frames.
Use `--unique` to remove repeated payloads after those checks.

### Work with binary QR payloads

Some QR codes carry arbitrary bytes rather than readable text.
Use `--base64-json` on `main` to preserve each original payload as a Base64
string in a JSON array. For example, decode the first payload with Python:

```sh
samery-qr --base64-json image.png | python -c 'import json,base64,sys; print(base64.b64decode(json.load(sys.stdin)[0]).hex())'
```

For a label-validation script, compare the code against expected binary
content and use the exit code without printing its payload:

```sh
samery-qr --quiet --require-single --expect-bytes-file expected.bin label.png
```

The Python API also provides `decode_qr_bytes(source)`, returning a list
of byte strings. It accepts the same frame selector as `decode_qr`.

### Handle multiple detected codes

With several visible QR codes, use JSON for the individual payloads and
`--count` when you only need the number of detections. If two printed codes
contain the same text, detection count and distinct payload count can differ.
Avoid assuming that results follow the visual reading order.

### Count distinct payloads

The source on `main` supports `--unique` with text, JSON, or count output.
It preserves the first detection of each payload. The single-code check
still applies to the number of codes in the image.

```sh
samery-qr --count --unique label-sheet.png
samery-qr --json --unique label-sheet.png
```

In JSON output, a reader configured for ASCII can still recover Unicode
payloads by decoding the JSON escape sequences.

### Verify a label against its intended destination

The source on `main` supports `--expect-text`. It succeeds when a decoded
payload exactly matches the supplied value, including letter case, spaces
and control characters. Validation uses decoded characters, so a control
character cannot match its printable marker (such as `<NUL>`). With an
expected text value, text and JSON output also use these decoded characters.
Combine it with `--require-single` when the label should contain one code.

```sh
samery-qr --require-single --expect-text "https://example.com/qr" label.png
```

A missing match exits with code 1. If your terminal cannot encode a decoded
payload, use `--json` to read it as escaped Unicode.

### Read the expected payload from a file

Use `--expect-file expected.txt` on `main` to validate long or multiline payloads.
The file must be UTF-8. Its contents are compared exactly, including any
trailing newline. This keeps the expected value out of the command arguments.

## Python API

```python
from scan_qr import decode_qr

for text in decode_qr("photo.png"):
    print(text)
```

`decode_qr` also accepts an open binary stream. It returns an empty list when
a valid image contains no readable QR code and raises an image loading error
when the input cannot be opened. The caller retains ownership of a binary
stream, so close it in the usual way:

```python
with open("photo.png", "rb") as source:
    payloads = decode_qr(source)
```

### Diagnose a failed scan

| Result | What to check |
| --- | --- |
| Exit 1, no readable QR | Try an uncropped image with the contrast and white border intact. |
| Exit 1, expected one code | Use `--count` to see how many codes the image contains. |
| Exit 2, image could not be read | Check file permissions, image integrity, and whether a pipe delivered image bytes. |

### Pass a binary image stream from Python

Open the image in binary mode and keep it open for the duration of decoding.

```python
from scan_qr import decode_qr

with open("label.png", "rb") as image:
    values = decode_qr(image)
```

## Development checks

```sh
python -m unittest discover -s tests -v
```

## Practical workflows

- [Remove repeated detections from an animation](docs/animation.md)
- [Export the first binary payload](docs/binary-export.md)
- [Check a label with an exact text file](docs/text-label.md)
- [Handle images with no QR code](docs/blank-images.md)
- [Inspect a particular image frame](docs/selected-frame.md)

Check the running CLI version with `samery-qr --version` on current source.

### Validate a raw payload by digest

`samery-qr --quiet --require-single --expect-sha256 "$DIGEST" label.png`
compares the SHA-256 of the original QR bytes against a known 64-character
hexadecimal digest. It does not print the decoded payload. A matching
digest checks content integrity; it does not establish a label's authenticity.

For text requiring the original decoded control characters, use
`samery-qr --json --plain-text label.png`. JSON escapes control
characters so the output remains safe to parse as JSON. For exact
binary bytes, continue to use `--base64-json`.

Use `samery-qr --count --unique-bytes sheet.png` to count distinct
original byte strings even when two different payloads have identical
display text. Physical count requirements still apply before deduplication.

### Check a label against a saved binary digest

When the expected payload is stored as a binary file, calculate its
digest locally and check the label without printing its payload:

```sh
digest=$(python -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' expected.bin)
samery-qr --quiet --require-single --expect-sha256 "$digest" label.png
```

This is suitable for a label that should contain one exact byte sequence.
