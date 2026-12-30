# YouTube: facts, words, comments and frames

**Only through `library.py`.** Never `yt-dlp`, `youtube-transcript-api`, a transcript site, a
browser or your own HTTP client on YouTube: a request outside the queue is not counted, and two
uncounted sessions drew the refusal the queue exists to prevent.

```shell
S=~/.agents/skills/research-library/scripts/library.py
uv run $S facts https://www.youtube.com/watch?v=abc     # title, day, views, likes, comments, description
uv run $S facts https://www.youtube.com/@someone        # what a channel posted: videos and shorts
uv run $S facts --search "isometric devlog" --count 20  # a flat search
uv run $S videos --channel someone --grep isometric --since 2026-01-01   # from disk, no request
uv run $S transcript https://youtu.be/abc               # what it says
uv run $S comments https://youtu.be/abc --max 100       # its top comments
uv run $S frames https://youtu.be/abc --at 0:05,0:42    # pictures at those seconds, study only
uv run $S youtube                                       # today's count, and any stop
```

## What is kept, and asked once

Everything that came with a request is kept in `$RESEARCH_HOME/docs/youtube.com--videos/`:
`videos/<id>.json`, `channels/<handle or id>.json`, `searches/<words>.json`, `comments/<id>.json`
and `counts.tsv`. **A second call answers from disk.** `--refresh` asks again and adds a reading
beside the old one, so that `videos` can show what a video's views gained. `transcript` and `frames`
keep the video's facts too.

A channel's or a search's list is **flat**: id, title, views and length, no publication day and no
likes, one request for each page. `videos --since` leaves out a video whose day is not known, so ask
`facts` for the videos you need a day for.

Comments carry their authors' public names. They are research notes on this machine: quote what was
said, and leave the names out of anything you publish.

## The queue

One for the whole machine (`scripts/polite_youtube.py`), because a refusal is against the address:

- one request at a time across sessions, 60 to 90 seconds apart, at most 150 in any 24 hours; a
  search or a list costs one for each page, comments one for each 20;
- captions are refused sooner than the rest (a 429 at 54 requests in a day, after 48 transcripts),
  so `transcript` also stops at 30 caption downloads in a batch, until 2 hours have passed without
  one, and at 60 in any 24 hours. Facts, lists and searches go on, and captions already kept are
  answered;
- a 429 or a bot check stops every session for 2 hours, a second within a day for 24, and the
  command exits **5**;
- nothing is retried, no browser is opened on YouTube, no second route follows a refusal, and no
  config file, login or cookie of the user's is read.

So a call may wait minutes: run several in the background. **Exit 5 means stop**: tell the user, or
your driver, and go on with what does not need YouTube.

The limits have no flag or variable. They cover one operating system, so a WSL distro beside this
one has a queue of its own although it shares the address: fetch from one of the two.

The record is `state.json` and `log.jsonl` in `~/.local/state/research-library/youtube/`; captions
and downloaded videos are in `~/.cache/research-library/youtube/` (`$XDG_STATE_HOME`,
`$XDG_CACHE_HOME`). The cache may be deleted; the library entry may not.
