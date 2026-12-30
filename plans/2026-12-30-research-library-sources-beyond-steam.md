---
status: in-progress
updated: 2026-12-30
source_repo: ~/plans
source_session: 5f51a623-1d91-46b7-a6a5-44caa2621db9.jsonl
source_moment: 2026-12-30T13:27:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Research library sources beyond steam

## Context

The user, 2026-12-30, to the game's driver: "we need to be able to access other sources than steam
for research." It came up with a young game that exists only as six YouTube shorts.

Found by the game's driver: `library.py screenshots` knows Steam alone; `library.py transcript`
works for YouTube (5 of 6 saved, the sixth has no spoken words). By hand: `uvx yt-dlp` for a
channel's list, dates and counts, four clips downloaded, frames laid out with imageio-ffmpeg (no
ffmpeg on the PATH on that machine).

## Fetching politely, first

The user, 2026-12-30, to the game's driver: "make sure we get a polite youtube mcp/something, so we
don't get banned. we always want to be polite."

Why: transcripts fetched one after another, 8 s apart, drew a 429 after about 25; the driver then
went on at 75 s between videos, 20 minutes after a refusal, ending after three. Two sessions were
fetching from one address.

Needed, before the other items:

- one queue for the whole computer, shared by every session
- slow by default with some spread, a cap for the day, backing off on a 429 and stopping for the day
  when refused again
- a cache, so nothing is fetched twice
- only the language asked for (`en`, not `en.*`: each variant is a request of its own)
- no login, no cookies of the user's, no way round a refusal
- a log of what was asked

It covers facts of a video or channel, its words, and a few frames. Prior art first.

## Recommended direction

One command each, in research-library:

1. A channel's or video's facts with the date read: title, day, views, likes, comments.
2. Frames of a video at chosen seconds, saved with their source, for study.
3. Pictures from itch.io, GOG and press kits.
4. A small table that can be read again later, to see how counts grow.

A game research skill, made from the method of the game studies, is planned in the game's repo and
calls this one.
