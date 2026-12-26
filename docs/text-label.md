# Check a label with an exact text file

Use the current source on main. Create the expected text file with its intended line endings. This example creates a value with no trailing newline.

```sh
printf '%s' 'https://example.com/qr' > expected.txt
samery-qr --quiet --require-single --expect-file expected.txt label.png
```

Exit 0 confirms one detected QR code with the exact text. Exit 1 means a detection or matching requirement failed. Exit 2 means an input or command problem. Spaces, letter case and a trailing newline affect the match.
