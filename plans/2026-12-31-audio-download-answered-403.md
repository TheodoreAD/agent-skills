---
status: in-progress
---

# A sound download was answered with 403

2026-12-31 01:31, the first real use: `library.py audio NaW0d7Tghw0` got HTTP 403 from yt-dlp, exit
1, nothing saved. Facts, captions and comments of the same video had worked an hour before, and a 19
s video's sound at 00:38.

## Findings

- yt-dlp 2026.12.12 is the newest release; nothing to update.
- It ran without `yt-dlp-ejs` and without a JavaScript runtime, both of which its wiki (EJS) says
  YouTube downloads need. Without a runtime it asks as its `visionos` client alone.
- `yt-dlp[default,deno]` (yt-dlp's own extras) gives ejs 0.9.0 and deno 2.9.10, checked offline.
- **The cause is not proven**: the run's full output was not kept. It is now, in
  `last-download-error.txt` beside the queue's record.

## Steps

- [x] 403 is a refusal; downloads run with the extras; pushed (`6c51ff8`), CI green, installed
- [ ] one live download of a short video, not before 2027-01-01 01:36: at 01:36 on 12-31 a caption
      download got a 429, the second refusal in a day, so the queue is closed until then. A second
      403 ends it: report `audio` as not available, and no other client, cookie, token or proxy is
      tried. If it works, retire this plan; `frames` uses the same download

The 429 came five minutes after the 403, so the address being refused at that hour is as likely a
cause as the missing runtime.
