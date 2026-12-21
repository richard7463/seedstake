# Demo video

1. Run the demo chain (README) plus a relayer, and point the demo config at the Nym stand-in (`web/tests/mock-mixfetch.js`).
2. `node capture_video.mjs` captures the app states into `/tmp/vid/shots`.
3. Copy `stage.html`, `render.mjs` and `web/fonts/archivo-wdth.woff2` to `/tmp/vid`, then `node render.mjs preview <scene> <t>` for stills and `node render.mjs scenes` for one mp4 per scene; join them with the ffmpeg concat demuxer.

The Nym scenes are recorded with the stand-in and say so on screen.
