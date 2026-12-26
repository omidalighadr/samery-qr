# Remove repeated detections from an animation

Install the current source on main. Scan every frame to collect QR codes that appear at different points in an animation.

```sh
samery-qr --all-frames --count animation.gif
samery-qr --all-frames --json --unique animation.gif
```

The first command counts all detections across frames. The second keeps the first occurrence of each decoded text. Count requirements apply before unique filtering, so require-single still fails if the same code is detected in several frames.
