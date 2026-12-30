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

## Added the same day, from the user by way of the game's driver

- "it's useful to keep all the metadata about the videos to see what other videos also posted": keep
  everything that comes with each request (channel and id, title, day, length, description and its
  links, chapters, tags, playlist, counts with the day read), a channel's video list once, a new
  reading beside the old one and never over it, and a query by channel, word and day.
- Comments matter too: how players talk about AI in games.
- "also look for services online that get youtube transcripts and comments, or other tools": "if we
  don't adopt it, we might learn from it". Paid services and an API key are the user's decision.

## Progress

1. **Polite fetching: built** (`skills/research-library/scripts/polite_youtube.py`): one queue for
   the machine, 60 to 90 s apart, 150 in 24 h, a 429 stops every session (2 h, then 24 h),
   transcripts cached, one language, no cookies, a log, exit 5.
2. **Facts, comments, kept metadata, query, frames, counts: built** (`facts`, `comments`, `videos`,
   `frames`, `skills/research-library/scripts/youtube_store.py`, `guide youtube`). Proven live on
   one public video on 2026-12-30: a transcript, ten comments and two frames, four requests by the
   queue's count.
3. **itch.io and GOG screenshots: built** (`screenshots <game page>`), tested on the pages' markup
   as read that day; GOG's product API is closed to robots, so the store page is read. Press kits
   have no common shape and stay with `page` and `asset`.

Left out: the link between a video and its playlist is kept only where YouTube's answer carries it;
a channel's list has no publication days or likes (ask `facts` for the videos that matter).

Released 2026-12-30: main at `c58cac0`, CI green on Linux and Windows, installed with
`inv ai.update-skills`.

## Not done

- A gentle pace for `page` across sessions: on 2026-12-30 web.archive.org's listing and
  thegameswiki.com answered 429. `page` spaces requests to a host by 1 s within one run only, and
  holds nothing between runs. The queue in `polite_youtube.py` is the shape to reuse, one record per
  host, for a 429 first.

## Prior art, so far

- MCP servers read: `kevinwatt/yt-dlp-mcp` (MIT) paces nothing and offers cookie settings;
  `kirbah/mcp-youtube` (MIT) needs a Data API key, caches in MongoDB and takes captions through
  `youtube-transcript-plus` with no pace. Neither has a queue shared between sessions, so neither is
  adopted.
- Data API: 10,000 units a day free, a comment page or a video lookup costs 1; `captions.download`
  needs permission to edit the video, so it gives no words for other people's videos
  (<https://developers.google.com/youtube/v3/docs/captions/download>). Words stay on our own queue.
- Paid transcript services (Supadata, TranscriptAPI, ScrapeCreators, youtube-transcript.io, Apify)
  have small free tiers; only Apify actors were seen to sell comments. Search-summary depth.

## Open

- Whether to use a Data API key (kept with `keyring`) for facts and comments, or a paid service: the
  user's choice. Without it, `yt-dlp` through the queue.
- A WSL distro has its own queue although it shares the address.
