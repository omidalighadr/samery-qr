# Handle images with no QR code

Use the current source on main when a readable image without a code is a normal result.

```sh
samery-qr --json --allow-empty photo.png
samery-qr --count photo.png
```

For an image without a readable QR code, these print [] and 0 respectively and succeed. An unreadable file still exits with status 2. Use expect-count 0 when an automated check specifically requires zero detections.

```sh
samery-qr --count --expect-count 0 photo.png
```
