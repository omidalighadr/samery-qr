# Inspect a particular image frame

Use the current source on main to read a selected page of a TIFF or frame of a GIF. Frame numbers start at one.

```sh
samery-qr --frame 2 --json document.tiff
samery-qr --all-frames --json document.tiff
```

The first command scans only frame two. The second scans every frame in sequence. An out-of-range frame exits with status 2. Results within a frame follow decoder order, so use the frame selector when the document page is significant to your workflow.
