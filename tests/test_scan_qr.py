import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch

import zxingcpp
from PIL import Image

from scan_qr import decode_qr, decode_qr_bytes, main

SCRIPT = Path(__file__).resolve().parents[1] / "scan_qr.py"
PAYLOAD = "سلام سامری | https://example.com/qr"


class ScanQRTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        image = self.qr_image(PAYLOAD)
        self.png = self.directory / "QR code.png"
        self.jpeg = self.directory / "rotated.jpg"
        self.blank = self.directory / "blank.png"
        image.save(self.png)
        image.rotate(90, expand=True).save(self.jpeg, quality=95)
        Image.new("L", (300, 300), 255).save(self.blank)

    @staticmethod
    def qr_image(payload):
        return ScanQRTests.barcode_image(payload, zxingcpp.BarcodeFormat.QRCode)

    @staticmethod
    def barcode_image(payload, barcode_format):
        barcode = zxingcpp.create_barcode(payload, barcode_format)
        pixels = memoryview(zxingcpp.write_barcode_to_image(barcode, scale=8))
        height, width = pixels.shape
        return Image.frombytes("L", (width, height), pixels.tobytes())

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), *map(str, args)],
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )

    def test_decode_qr_supports_paths_and_caller_owned_streams(self):
        self.assertEqual(decode_qr(self.png), [PAYLOAD])
        with BytesIO(self.png.read_bytes()) as source:
            self.assertEqual(decode_qr(source), [PAYLOAD])
            self.assertFalse(source.closed)
        self.assertEqual(decode_qr(self.blank), [])

    def test_png_text_output(self):
        result = self.run_cli(self.png)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, PAYLOAD + "\n")

    def test_reads_qr_with_a_transparent_background(self):
        mask = self.qr_image(PAYLOAD).point(lambda value: 255 - value)
        image = Image.new("RGBA", mask.size, "black")
        image.putalpha(mask)
        path = self.directory / "transparent-qr.png"
        image.save(path)
        self.assertEqual(decode_qr(path), [PAYLOAD])

    def test_transparent_sheet_scans_both_backgrounds_without_counting_a_label_twice(self):
        mask = self.qr_image("same").point(lambda value: 255 - value)
        opaque = self.qr_image("opaque")
        width, height = mask.size
        sheet = Image.new("RGBA", (2 * width + opaque.width, max(height, opaque.height)))
        for index, color in enumerate(("black", "white")):
            label = Image.new("RGBA", mask.size, color)
            label.putalpha(mask)
            sheet.paste(label, (index * width, 0))
        sheet.paste(opaque.convert("RGBA"), (2 * width, 0))
        path = self.directory / "mixed-transparent-sheet.png"
        sheet.save(path)

        self.assertCountEqual(decode_qr(path), ["same", "same", "opaque"])
        result = self.run_cli("--count", "--expect-count", 3, path)
        self.assertEqual((result.returncode, result.stdout), (0, "3\n"), result.stderr)
        result = self.run_cli("--count", "--unique", path)
        self.assertEqual((result.returncode, result.stdout), (0, "2\n"), result.stderr)

    def test_rotated_jpeg_json_output(self):
        result = self.run_cli("--json", self.jpeg)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [PAYLOAD])

    def test_null_output_preserves_embedded_line_breaks(self):
        payload = "first line\nدوم"
        path = self.directory / "multiline.png"
        self.qr_image(payload).save(path)
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--null", str(path)],
            capture_output=True,
            timeout=15,
            env={**os.environ, "PYTHONIOENCODING": "ascii"},
        )
        self.assertEqual(
            (result.returncode, result.stdout, result.stderr), (0, payload.encode() + b"\0", b"")
        )

    def test_json_preserves_unicode_in_an_ascii_pipeline(self):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--json", str(self.png)],
            capture_output=True,
            encoding="ascii",
            timeout=15,
            env={**os.environ, "PYTHONIOENCODING": "ascii"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [PAYLOAD])

    def test_text_output_reports_unrepresentable_unicode(self):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), str(self.png)],
            capture_output=True,
            encoding="ascii",
            timeout=15,
            env={**os.environ, "PYTHONIOENCODING": "ascii"},
        )
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn("Use --json", result.stderr)

    def test_expect_text_requires_an_exact_match_without_echoing_mismatches(self):
        matched = self.run_cli("--json", "--expect-text", PAYLOAD, self.png)
        self.assertEqual(matched.returncode, 0)
        self.assertEqual(json.loads(matched.stdout), [PAYLOAD])
        mismatched = self.run_cli("--count", "--expect-text", PAYLOAD + " ", self.png)
        self.assertEqual((mismatched.returncode, mismatched.stdout), (1, ""))
        self.assertNotIn(PAYLOAD, mismatched.stderr)

    def test_expected_payload_file_preserves_whitespace(self):
        expected = self.directory / "expected.txt"
        expected.write_bytes(PAYLOAD.encode("utf-8"))
        matched = self.run_cli("--count", "--expect-file", expected, self.png)
        self.assertEqual((matched.returncode, matched.stdout), (0, "1\n"))
        expected.write_bytes((PAYLOAD + "\n").encode("utf-8"))
        mismatched = self.run_cli("--count", "--expect-file", expected, self.png)
        self.assertEqual((mismatched.returncode, mismatched.stdout), (1, ""))
        self.assertNotIn(PAYLOAD, mismatched.stderr)

    def test_exact_text_validation_distinguishes_control_characters_from_markers(self):
        image = self.directory / "control-label.png"
        self.qr_image(b"before\0after").save(image)
        false_match = self.run_cli("--quiet", "--expect-text", "before<NUL>after", image)
        self.assertEqual((false_match.returncode, false_match.stdout), (1, ""))
        self.assertIn("expected QR payload was not found", false_match.stderr)

        expected = self.directory / "expected.txt"
        expected.write_bytes(b"before\0after")
        match = self.run_cli("--json", "--expect-file", expected, image)
        self.assertEqual(match.returncode, 0, match.stderr)
        self.assertEqual(json.loads(match.stdout), ["before\0after"])

    def test_missing_expected_file_reports_a_file_access_error(self):
        result = self.run_cli("--json", "--expect-file", self.directory / "missing.txt", self.png)
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn("Could not open the expected payload file", result.stderr)

    def test_invalid_expected_file_keeps_json_output_empty(self):
        expected = self.directory / "expected.txt"
        expected.write_bytes(b"\xff")
        result = self.run_cli("--json", "--expect-file", expected, self.png)
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn("UTF-8", result.stderr)

    def test_utf8_json_round_trips_control_characters_in_a_payload(self):
        payload = 'line 1\nline 2\tquoted: "yes"'
        image = self.directory / "control-text.png"
        self.qr_image(payload).save(image)
        result = self.run_cli("--json", image)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [payload])

    def test_stdin_requires_a_pipe_or_redirection_in_a_terminal(self):
        with (
            patch("scan_qr.sys.stdin.isatty", return_value=True),
            redirect_stderr(StringIO()) as error,
        ):
            with self.assertRaises(SystemExit) as result:
                main(["--json", "-"])
        self.assertEqual(result.exception.code, 2)
        self.assertIn("Pipe or redirect an image", error.getvalue())

    def test_image_from_pipe(self):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--json", "-"],
            input=self.png.read_bytes(),
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8"))
        self.assertEqual(json.loads(result.stdout), [PAYLOAD])

    def test_json_preserves_multiple_codes_and_embedded_line_breaks(self):
        payloads = ("first line\nsecond line", PAYLOAD)
        left, right = (self.qr_image(payload) for payload in payloads)
        gap = 64
        image = Image.new(
            "L", (left.width + gap + right.width, max(left.height, right.height)), 255
        )
        image.paste(left, (0, 0))
        image.paste(right, (left.width + gap, 0))
        path = self.directory / "multiple codes.png"
        image.save(path)

        result = self.run_cli("--json", path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertCountEqual(json.loads(result.stdout), payloads)

        strict = self.run_cli("--json", "--require-single", path)
        self.assertEqual((strict.returncode, strict.stdout), (1, ""))
        self.assertIn("Found 2.", strict.stderr)

    def test_invalid_image_from_pipe_uses_stderr(self):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--json", "-"],
            input=b"not an image",
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"Could not read the image", result.stderr)

    def test_unique_combines_repeated_payloads_after_checking_the_detection_count(self):
        code = self.qr_image(PAYLOAD)
        canvas = Image.new("L", (code.width * 2 + 64, code.height), 255)
        canvas.paste(code, (0, 0))
        canvas.paste(code, (code.width + 64, 0))
        path = self.directory / "repeated.png"
        canvas.save(path)
        self.assertEqual(self.run_cli("--count", path).stdout, "2\n")
        self.assertEqual(self.run_cli("--count", "--unique", path).stdout, "1\n")
        strict = self.run_cli("--require-single", "--unique", path)
        self.assertEqual(strict.returncode, 1)

    def test_count_is_successful_for_a_readable_image_with_or_without_a_code(self):
        for image, expected in ((self.png, "1\n"), (self.blank, "0\n")):
            with self.subTest(image=image.name):
                result = self.run_cli("--count", image)
                self.assertEqual(
                    (result.returncode, result.stdout, result.stderr), (0, expected, "")
                )

    def test_expect_count_handles_empty_and_nonempty_images(self):
        blank = self.run_cli("--count", "--expect-count", "0", self.blank)
        self.assertEqual((blank.returncode, blank.stdout), (0, "0\n"))
        blank_json = self.run_cli("--json", "--expect-count", "0", self.blank)
        self.assertEqual((blank_json.returncode, blank_json.stdout), (0, "[]\n"))
        mismatch = self.run_cli("--json", "--expect-count", "2", self.png)
        self.assertEqual((mismatch.returncode, mismatch.stdout), (1, ""))
        self.assertIn("Found 1.", mismatch.stderr)

    def test_count_and_json_are_mutually_exclusive(self):
        result = self.run_cli("--count", "--json", self.png)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")

    def test_require_single_allows_one_result_and_rejects_zero(self):
        one = self.run_cli("--require-single", "--json", self.png)
        self.assertEqual(one.returncode, 0)
        self.assertEqual(json.loads(one.stdout), [PAYLOAD])
        none = self.run_cli("--require-single", "--count", self.blank)
        self.assertEqual((none.returncode, none.stdout), (1, ""))
        self.assertIn("Found 0.", none.stderr)

    def test_allow_empty_emits_an_empty_json_array(self):
        result = self.run_cli("--json", "--allow-empty", self.blank)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "[]\n", ""))

    def test_allow_empty_requires_json_without_single_result_mode(self):
        for flags in (("--allow-empty",), ("--allow-empty", "--json", "--require-single")):
            with self.subTest(flags=flags):
                self.assertEqual(self.run_cli(*flags, self.blank).returncode, 2)

    def test_invalid_empty_mode_precedes_reading_expected_file(self):
        result = self.run_cli(
            "--allow-empty", "--expect-file", self.directory / "missing.txt", self.png
        )
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn("--allow-empty requires --json", result.stderr)

    def test_image_without_qr(self):
        result = self.run_cli("--json", self.blank)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("No readable QR code", result.stderr)

    def test_ignores_non_qr_barcode(self):
        path = self.directory / "code128.png"
        self.barcode_image("123456", zxingcpp.BarcodeFormat.Code128).save(path)

        result = self.run_cli("--json", path)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("No readable QR code", result.stderr)

    def test_selects_an_image_frame_without_exporting_it(self):
        code = self.qr_image(PAYLOAD)
        blank = Image.new("L", code.size, 255)
        path = self.directory / "frames.gif"
        blank.save(path, save_all=True, append_images=[code], duration=100, optimize=False)
        self.assertEqual(decode_qr(path), [])
        self.assertEqual(decode_qr(path, frame=2), [PAYLOAD])
        result = self.run_cli("--frame", "2", "--json", path)
        self.assertEqual((result.returncode, json.loads(result.stdout)), (0, [PAYLOAD]))
        invalid = self.run_cli("--frame", "3", path)
        self.assertEqual((invalid.returncode, invalid.stdout), (2, ""))
        self.assertIn("Frame 3", invalid.stderr)

    def test_all_frames_counts_detections_in_frame_order(self):
        first, second = self.qr_image("first"), self.qr_image("other")
        blank = Image.new("L", first.size, 255)
        path = self.directory / "all-frames.gif"
        first.save(
            path, save_all=True, append_images=[blank, second, first], duration=100, optimize=False
        )
        self.assertEqual(decode_qr(path, frame=None), ["first", "other", "first"])
        result = self.run_cli("--all-frames", "--json", "--unique", path)
        self.assertEqual((result.returncode, json.loads(result.stdout)), (0, ["first", "other"]))
        self.assertEqual(self.run_cli("--all-frames", "--count", path).stdout, "3\n")

    def test_reads_a_light_qr_code_on_a_transparent_background(self):
        mask = self.qr_image("inverted").point(lambda value: value)
        image = Image.new("RGBA", mask.size, "white")
        image.putalpha(mask)
        path = self.directory / "inverted-transparent.png"
        image.save(path)
        # The white background disappears when composited on white, so try black.
        self.assertEqual(decode_qr(path), ["inverted"])

    def test_binary_qr_payloads_round_trip_as_base64(self):
        payload = b"\x00\xff\x80hello"
        image = self.directory / "binary.png"
        self.qr_image(payload).save(image)
        self.assertEqual(decode_qr_bytes(image), [payload])
        result = self.run_cli("--base64-json", image)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            [base64.b64decode(value) for value in json.loads(result.stdout)], [payload]
        )
        empty = self.run_cli("--base64-json", "--allow-empty", self.blank)
        self.assertEqual((empty.returncode, empty.stdout), (0, "[]\n"))

    def test_can_validate_binary_payload_without_converting_to_text(self):
        payload = b"\xff\x00payload"
        image = self.directory / "binary-label.png"
        self.qr_image(payload).save(image)
        expected = self.directory / "expected.bin"
        expected.write_bytes(payload)
        match = self.run_cli("--count", "--expect-bytes-file", expected, image)
        self.assertEqual((match.returncode, match.stdout), (0, "1\n"))
        expected.write_bytes(payload + b"!")
        mismatch = self.run_cli("--base64-json", "--expect-bytes-file", expected, image)
        self.assertEqual((mismatch.returncode, mismatch.stdout), (1, ""))

    def test_quiet_validation_keeps_payloads_out_of_standard_output(self):
        valid = self.run_cli("--quiet", "--require-single", self.png)
        self.assertEqual((valid.returncode, valid.stdout, valid.stderr), (0, "", ""))
        missing = self.run_cli("--quiet", self.blank)
        self.assertEqual((missing.returncode, missing.stdout), (1, ""))
        self.assertIn("No readable QR code", missing.stderr)

    def test_null_output_rejects_an_embedded_zero_byte_even_if_text_is_escaped(self):
        image = self.directory / "nul.png"
        self.qr_image(b"before\0after").save(image)
        result = self.run_cli("--null", image)
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("--base64-json", result.stderr)

    def test_missing_file(self):
        result = self.run_cli(self.directory / "missing.png")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("Could not read the image", result.stderr)

    def test_version_does_not_require_an_image(self):
        result = self.run_cli("--version")
        self.assertEqual((result.returncode, result.stdout), (0, "samery-qr 0.2.0\n"))

    def test_payload_digest_can_validate_a_binary_label(self):
        import hashlib

        payload = b"\x00\xffhello"
        image = self.directory / "digest.png"
        self.qr_image(payload).save(image)
        digest = hashlib.sha256(payload).hexdigest()
        good = self.run_cli("--quiet", "--expect-sha256", digest.upper(), image)
        self.assertEqual((good.returncode, good.stdout, good.stderr), (0, "", ""))
        wrong = self.run_cli("--quiet", "--expect-sha256", "0" * 64, image)
        self.assertEqual((wrong.returncode, wrong.stdout), (1, ""))
        invalid = self.run_cli("--expect-sha256", "not-a-digest", image)
        self.assertEqual(invalid.returncode, 2)

    def test_plain_json_preserves_control_characters_without_validation(self):
        image = self.directory / "control.png"
        self.qr_image(b"before\0after").save(image)
        result = self.run_cli("--json", "--plain-text", image)
        self.assertEqual((result.returncode, json.loads(result.stdout)), (0, ["before\0after"]))
        self.assertEqual(self.run_cli("--plain-text", image).returncode, 2)

    def test_expected_payload_files_must_be_regular_files(self):
        fifo = self.directory / "input-fifo"
        if hasattr(os, "mkfifo"):
            os.mkfifo(fifo)
            for option in ("--expect-file", "--expect-bytes-file"):
                result = self.run_cli("--quiet", option, fifo, self.png)
                self.assertEqual((result.returncode, result.stdout), (2, ""))
        for option in ("--expect-file", "--expect-bytes-file"):
            result = self.run_cli("--quiet", option, self.directory, self.png)
            self.assertEqual((result.returncode, result.stdout), (2, ""))

    def test_unique_bytes_distinguishes_controls_from_literal_markers(self):
        codes = [self.qr_image(payload) for payload in (b"\0", b"<NUL>", b"\0")]
        width, height = codes[0].size
        canvas = Image.new("L", (3 * (width + 64), height), 255)
        for index, image in enumerate(codes):
            canvas.paste(image, (index * (width + 64), 0))
        path = self.directory / "raw-unique.png"
        canvas.save(path)
        result = self.run_cli("--count", "--unique-bytes", "--expect-count", 3, path)
        self.assertEqual((result.returncode, result.stdout), (0, "2\n"), result.stderr)
        self.assertEqual(self.run_cli("--count", "--unique", path).stdout, "1\n")

    def test_image_path_rejects_non_regular_files(self):
        with self.assertRaises(OSError):
            decode_qr(self.directory)
        if hasattr(os, "mkfifo"):
            path = self.directory / "image-fifo"
            os.mkfifo(path)
            result = self.run_cli(path)
            self.assertEqual((result.returncode, result.stdout), (2, ""))
            self.assertIn("regular image file", result.stderr)


if __name__ == "__main__":
    unittest.main()
