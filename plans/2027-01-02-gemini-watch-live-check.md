---
status: idea
updated: 2027-01-02
---

# Gemini `watch`: delivered; nine short videos and the limit errors are what is left

Where a fresh session goes on: the command and its note are pushed and installed. Left are the
`[DEFERRED]` lines under "Done", and reading the real error of a used-up quota the first time one
comes. Anything else here is history.

## Context

`library.py watch <video> "<question>"` is built and tested against a fake API
(`skills/research-library/scripts/gemini_video.py`, `references/gemini-video.md`,
`tests/unit/test_library_watch.py`). No real call was made: no key was created, asked for or looked
for. The user, 2027-01-02: "yes, that sounds good, we should try to take advantage of that, but does
it mean we risk paying if we go over?" The answer in the setup note: not while the key's project has
no billing account.

[DECISION: default `--model gemini-3.5-flash-lite` (the cheapest free one) and `--resolution high`
until the live check has compared them on pixel art.] [DECISION: only frames are sent
(`content_layers: ["frames"]`), so the route cannot stand in for transcripts.] [DECISION: the day's
8 hours are counted over any 24 hours, since the docs do not say when the video day resets.]

## Recommended direction

Once the user has stored a key (`keyring set gemini-api api-key`, from a project with no billing
account), on one public pixel-art devlog, a short clip:

1. Run `watch` with the defaults. [UNVERIFIED: the request is accepted: Interactions endpoint,
   `Api-Revision` header, `content_layers`, `resolution` on a video part, model
   `gemini-3.5-flash-lite` taking a YouTube address.]
2. Ask the same about a detail of a few pixels at `--resolution low` and at `high`, and check both
   against `frames --at`. [UNVERIFIED: which resolution reads pixel art well; lower the default only
   if `low` does.]
3. Read the kept reading: `status`, `usage.input_tokens_by_modality` (no audio), `service_tier`.
   [UNVERIFIED: what a free answer carries in `service_tier`.]
4. Record the results in `references/gemini-video.md`, then retire this plan.

[UNVERIFIED: the error codes of a used-up quota and of a billed project, taken from the docs and
never seen.]

## Added by the user, 2027-01-02, through the driving session

- "i set it, try it out": the key is stored. Live check on
  `https://www.youtube.com/watch?v=NP2rICXE_gQ` (Idle Fisher shadows), a clip of about 2 minutes
  first; stop at any limit, payment or key error and report it word for word.
- "we should use this go get all we need from short videos on our game dev topics, probably the
  small ones are exhausting the rate limits faster. if not, do it as you like, but balance the ways
  we have to get data." So: find which limit short videos hit first (docs and what the API returns,
  no probing to refusal); write the routing (what must be seen goes to `watch`, what is said to
  transcripts and comments) into the skill; go through the short game-dev videos we have or were
  given (the game repo's research and inspiration docs, read only, and the library's stored videos);
  lessons with video and time into the dev vault, marked which ones the game should try.
- Then search for more short ones on the same topics through the queue, and keep a glossary note in
  the vault: term, one line, video and time, a search phrase; seeded with terms from own knowledge,
  marked as such.

## Done, 2027-01-02

The live check ran on `NP2rICXE_gQ` 12:00-14:00: the request is accepted, video only (31,680 tokens
at `high`, 7,920 at `low`), `service_tier` is `standard`, no rate-limit header comes back. `high`
stays the default. Results and the routing rule are in `references/gemini-video.md`. Steps 1-4 above
are done; the error codes of a used-up quota or a billed project are still unseen.

[DEFERRED: one request can carry up to 10 videos (docs), which would save requests on shorts;
`watch` sends one.]

The short videos were watched and their lessons and the glossary written in the dev vault
(`30-resources/pixel-art/lessons-from-short-videos.md`, `game-art-glossary.md`). A search through
the queue (six queries) found more; three of them were watched before Gemini answered
`HTTP 503 service_unavailable: gemini-3.5-flash-lite is currently experiencing high demand, spikes
in demand are usually temporary. Please try again later.`,
which ended the run, per the user's "stop at the first limit or error".

[DEFERRED: nine found short videos are not watched: `_0PpBepvjFk`, `VEP4INri_1U`, `ony4o3E0J20`,
`7nrOzgK6gxE`, `20DXERpj4rg`, `BhtNgHg8gqk`, `BOp3XTlDo3Y`, `SaHduP0mRWk`, `SrhbYNlXbZk`.]
