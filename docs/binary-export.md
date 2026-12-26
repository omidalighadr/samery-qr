# Export the first binary payload

Use the current source on main and require one detection before exporting bytes. Run in a directory with unused output filenames.

```sh
samery-qr --base64-json --require-single label.png > payload.json &&
python -c 'import base64,json,pathlib; data=json.loads(pathlib.Path("payload.json").read_text()); pathlib.Path("payload.bin").write_bytes(base64.b64decode(data[0], validate=True))'
```

The second command runs only when scanning succeeds. payload.bin contains the original QR payload bytes. The JSON file is an intermediate representation and can be inspected with a JSON reader.
