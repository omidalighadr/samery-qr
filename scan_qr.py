"""Read QR text locally without following any embedded links."""

import argparse
import base64
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import BinaryIO

import zxingcpp
from PIL import Image, ImageOps, UnidentifiedImageError


def _bounds(position):
    corners = (position.top_left, position.top_right, position.bottom_left, position.bottom_right)
    return (
        min(point.x for point in corners),
        min(point.y for point in corners),
        max(point.x for point in corners),
        max(point.y for point in corners),
    )


def _same_detection(first, second):
    if first.bytes != second.bytes:
        return False
    ax, ay, bx, by = _bounds(first.position)
    cx, cy, dx, dy = _bounds(second.position)
    overlap = max(0, min(bx, dx) - max(ax, cx)) * max(0, min(by, dy) - max(ay, cy))
    smaller_area = min((bx - ax) * (by - ay), (dx - cx) * (dy - cy))
    return smaller_area > 0 and overlap * 2 >= smaller_area


def _decode_frame(image: Image.Image, text_mode: zxingcpp.TextMode):
    with ImageOps.exif_transpose(image) as oriented, oriented.convert("RGB") as pixels:
        if not oriented.has_transparency_data:
            return zxingcpp.read_barcodes(
                pixels,
                formats=zxingcpp.BarcodeFormat.QRCode,
                text_mode=text_mode,
            )
        with oriented.convert("RGBA") as foreground, foreground.getchannel("A") as alpha:
            if alpha.getextrema() == (255, 255):
                return zxingcpp.read_barcodes(
                    pixels,
                    formats=zxingcpp.BarcodeFormat.QRCode,
                    text_mode=text_mode,
                )
            detections = []
            for background in ("white", "black"):
                pixels.paste(background, (0, 0, *pixels.size))
                pixels.paste(foreground, mask=alpha)
                codes = zxingcpp.read_barcodes(
                    pixels,
                    formats=zxingcpp.BarcodeFormat.QRCode,
                    text_mode=text_mode,
                )
                # Each background can reveal different labels. Count a physical code only once.
                for code in codes:
                    if not any(_same_detection(code, previous) for previous in detections):
                        detections.append(code)
        return detections


def _decode_codes(
    source: str | Path | BinaryIO,
    frame: int | None = 1,
    *,
    text_mode: zxingcpp.TextMode = zxingcpp.TextMode.HRI,
):
    if frame is not None and frame < 1:
        raise ValueError("Frame numbers start at 1.")
    # Pipes remain supported through a caller-owned binary stream or the CLI's
    # stdin. A path must be a regular file so a named pipe cannot block a scan.
    if isinstance(source, (str, Path)) and not Path(source).is_file():
        raise OSError("Expected a regular image file.")
    with Image.open(source) as image:
        if frame is None:
            codes = []
            for index in range(getattr(image, "n_frames", 1)):
                image.seek(index)
                codes.extend(_decode_frame(image, text_mode))
            return codes
        try:
            image.seek(frame - 1)
        except EOFError:
            raise ValueError(f"Frame {frame} is outside this image.") from None
        return _decode_frame(image, text_mode)


def decode_qr(source: str | Path | BinaryIO, *, frame: int | None = 1) -> list[str]:
    """Decode a one-based image frame, or every frame with frame=None."""
    return [code.text for code in _decode_codes(source, frame)]


def decode_qr_bytes(source: str | Path | BinaryIO, *, frame: int | None = 1) -> list[bytes]:
    """Decode the original QR payload bytes without text conversion."""
    return [bytes(code.bytes) for code in _decode_codes(source, frame)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Exit codes are 0 for success, 1 for an unmet QR requirement, and 2 for input or usage errors.",
    )
    parser.add_argument("--version", action="version", version="samery-qr 0.2.0")
    parser.add_argument("image", help="image path, or - to read image bytes from standard input")
    frames = parser.add_mutually_exclusive_group()
    frames.add_argument(
        "--frame", type=int, default=1, help="one-based image frame to scan (default: 1)"
    )
    frames.add_argument("--all-frames", action="store_true", help="scan every frame in order")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="print a JSON array of decoded strings")
    output.add_argument(
        "--base64-json",
        action="store_true",
        help="print a JSON array of original payload bytes in Base64",
    )
    output.add_argument("--count", action="store_true", help="print the number of decoded QR codes")
    output.add_argument(
        "--null", action="store_true", help="write UTF-8 payloads separated by NUL bytes"
    )
    output.add_argument(
        "--quiet",
        action="store_true",
        help="validate results using the exit code without printing payloads",
    )
    required_count = parser.add_mutually_exclusive_group()
    required_count.add_argument(
        "--require-single", action="store_true", help="require exactly one readable code"
    )
    required_count.add_argument(
        "--expect-count", type=int, metavar="N", help="require exactly N readable codes"
    )
    parser.add_argument(
        "--allow-empty", action="store_true", help="return an empty array in JSON mode"
    )
    parser.add_argument(
        "--plain-text", action="store_true", help="Preserve decoded control characters in JSON"
    )
    unique = parser.add_mutually_exclusive_group()
    unique.add_argument(
        "--unique", action="store_true", help="keep the first result for each distinct payload"
    )
    unique.add_argument(
        "--unique-bytes",
        action="store_true",
        help="keep the first detection of each distinct original byte string",
    )
    expected = parser.add_mutually_exclusive_group()
    expected.add_argument(
        "--expect-text", metavar="TEXT", help="require an exact payload among the results"
    )
    expected.add_argument(
        "--expect-file",
        type=Path,
        metavar="PATH",
        help="read the exact expected payload from a UTF-8 file",
    )
    expected.add_argument(
        "--expect-bytes-file",
        type=Path,
        metavar="PATH",
        help="require an exact binary QR payload from a file",
    )
    expected.add_argument(
        "--expect-sha256", metavar="HEX", help="Require a SHA-256 digest of one original payload"
    )
    args = parser.parse_args(argv)
    if args.expect_sha256 is not None and not re.fullmatch(r"[a-fA-F0-9]{64}", args.expect_sha256):
        parser.error("--expect-sha256 requires 64 hexadecimal characters")
    if args.plain_text and not args.json:
        parser.error("--plain-text requires --json")
    if args.frame < 1:
        parser.error("--frame must be positive")
    if args.expect_count is not None and args.expect_count < 0:
        parser.error("--expect-count must be zero or greater")
    if args.allow_empty and (not (args.json or args.base64_json) or args.require_single):
        parser.error("--allow-empty requires --json or --base64-json without --require-single")
    if args.image == "-" and sys.stdin.isatty():
        parser.error("Pipe or redirect an image into standard input when using -")
    expected_text = args.expect_text
    if args.expect_file is not None:
        try:
            if not args.expect_file.is_file():
                raise OSError("Expected a regular file")
            expected_text = args.expect_file.read_bytes().decode("utf-8")
        except OSError:
            print(
                "Could not open the expected payload file. Check its path and permissions.",
                file=sys.stderr,
            )
            return 2
        except UnicodeError:
            print("Could not read the expected payload as UTF-8.", file=sys.stderr)
            return 2
    expected_bytes = None
    if args.expect_bytes_file is not None:
        try:
            if not args.expect_bytes_file.is_file():
                raise OSError("Expected a regular file")
            expected_bytes = args.expect_bytes_file.read_bytes()
        except OSError:
            print("Could not open the expected binary payload file.", file=sys.stderr)
            return 2
    try:
        image_input = sys.stdin.buffer if args.image == "-" else args.image
        # HRI renders control characters as readable markers such as <NUL>.
        # An exact text check must compare the decoded characters themselves.
        text_mode = (
            zxingcpp.TextMode.Plain
            if expected_text is not None or args.plain_text
            else zxingcpp.TextMode.HRI
        )
        codes = _decode_codes(
            image_input,
            None if args.all_frames else args.frame,
            text_mode=text_mode,
        )
        payloads = [code.text for code in codes]
        raw_payloads = [bytes(code.bytes) for code in codes]
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError) as error:
        print(f"Could not read the image: {error}", file=sys.stderr)
        return 2
    if args.require_single and len(payloads) != 1:
        print(f"Expected one readable QR code. Found {len(payloads)}.", file=sys.stderr)
        return 1
    if args.expect_count is not None and len(payloads) != args.expect_count:
        print(
            f"Expected {args.expect_count} readable QR codes. Found {len(payloads)}.",
            file=sys.stderr,
        )
        return 1
    if expected_text is not None and expected_text not in payloads:
        print("The expected QR payload was not found.", file=sys.stderr)
        return 1
    if expected_bytes is not None and expected_bytes not in raw_payloads:
        print("The expected binary QR payload was not found.", file=sys.stderr)
        return 1
    if args.expect_sha256 is not None and not any(
        hashlib.sha256(payload).hexdigest() == args.expect_sha256.lower()
        for payload in raw_payloads
    ):
        print("The expected QR payload digest was not found.", file=sys.stderr)
        return 1
    if args.unique_bytes:
        positions = {}
        for index, value in enumerate(raw_payloads):
            positions.setdefault(value, index)
        payloads = [payloads[index] for index in positions.values()]
        raw_payloads = list(positions)
    if args.unique:
        payloads = list(dict.fromkeys(payloads))
        raw_payloads = list(dict.fromkeys(raw_payloads))
    if args.count:
        print(len(payloads))
        return 0
    if not payloads:
        if not args.allow_empty and args.expect_count != 0:
            print("No readable QR code found.", file=sys.stderr)
            return 1
        if args.json or args.base64_json:
            print("[]")
        return 0
    if args.quiet:
        return 0
    if args.null:
        if any(b"\0" in payload for payload in raw_payloads):
            print(
                "A QR payload contains NUL. Use --base64-json for the original bytes.",
                file=sys.stderr,
            )
            return 1
        sys.stdout.buffer.write("".join(payload + "\0" for payload in payloads).encode("utf-8"))
    elif args.base64_json:
        print(json.dumps([base64.b64encode(value).decode("ascii") for value in raw_payloads]))
    elif args.json:
        serialized = json.dumps(payloads, ensure_ascii=False)
        if sys.stdout.encoding:
            try:
                serialized.encode(sys.stdout.encoding)
            except UnicodeEncodeError:
                serialized = json.dumps(payloads)
        print(serialized)
    else:
        try:
            print("\n".join(payloads))
        except UnicodeEncodeError:
            print("This output encoding cannot represent the QR text. Use --json.", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
