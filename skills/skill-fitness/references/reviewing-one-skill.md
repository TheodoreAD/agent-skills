# Reviewing one skill as a whole

For a skill that has been used for months and has grown: what is it worth, and what can go. The
analyzer says whether a skill fires and what it costs to list. This says what its runs were good
for. Written from one review, of `session-harvest` in December 2026, whose numbers are the examples.
There is no script for it: write one after the second review, when it is known what repeats.

## The order

1. **Count every run.** Boil the transcripts down once to calls, texts, times and token counts, then
   find each stretch in which the skill or its scripts ran. Set apart the runs that were tests of
   the skill itself (53 of 342). For each run: tokens, minutes, files written, and which references
   were opened.
2. **Follow what it wrote.** Was the file opened again by a later session at its work, and is that
   more often than for files made without the skill? One rate alone says nothing: 69% sounded good
   until the other was 73%.
3. **Read a sample whole**, about 50 runs, spread over time and machines. Cheap agents can read,
   with the same few questions each: what was captured that was in no file before, what was missed,
   which output of a script was real, which was false or somebody else's, which led to nothing.
   Check two of their answers yourself.
4. **Give every part a verdict with its number**: each step, each reference, each script's command
   and each row it prints. Keep, automate, move to the skill that owns the question, or cut. Stop
   there and show it to whoever decides, before anything is cut.
5. **Search for callers** of each command that goes: other skills, task files, CI, docs in other
   repos.
6. **Cut in small commits**, each with the number that decided it.
7. **Compare three ways on the same task**: without the skill, with the old one, with the cut one.
   Build the task from what real runs missed, grade it from files where that is possible, and read
   the answers too. The cut version goes out only if it catches at least what the old one did.

## What decides

- **A reference nobody opened is cut**, or its few needed lines move into SKILL.md. Five of eight
  had never been opened in 61 runs, 65 KB of them, and nothing had got worse for it.
- **A row that is mostly false is worse than none**: the reader learns to skip the section.
  Processes, sockets and Docker were real 5 times in 48 runs and false 18 times.
- **A check that never found anything** goes, unless what it guards against cannot be undone.
- **A list is measured by what was corrected because of it.** Where somebody has corrected a whole
  set by hand, that is an answer key: score every rule on it, and leave out the rules that add
  length and few hits.
- **Text about improving the skill** belongs in an occasional review like this one. Inside each run
  it had made the skill grow to 183 KB, and over a third of the plans it caused were about itself.

## Traps

- **History cannot show that a skill helps.** Sessions with and without it differ in more than that.
  Only step 7 can.
- **A task that all versions pass, or all fail, says nothing.** Three runs of each version show a
  large difference and hide a small one: say so beside the result.
- **What an agent corrected is not what was wrong.** "5 of 136 corrected" measures the reader as
  much as the list.
- **A probe of the test itself**: runs must not share a temp folder (one deleted what the next had
  to look at), and a run without an answer from the model has to fail, not be graded.
- **Never give a test a copy of, or a link to, a sign-in.** The program renews it in the copy, and
  the machine is signed out when the copy goes.
- **Transcripts are private.** Counts and structure go into the write-up. Quotes and names do not,
  and a scan for names does not see a quote.
