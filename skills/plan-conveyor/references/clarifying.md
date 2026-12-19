# Clarifying a plan's open questions

Read when the user asks to be asked a plan's open questions ("grill me on it", "interview me",
"clarify this plan"), or to start a plan that still carries `[NEEDS CLARIFICATION:]`. SKILL.md keeps
the rules for every turn.

## The interview

**The goal is a plan with no open question left, each answer in the user's words and written down
the moment it was given.**

1. **List the questions, then read the plan around them.**
   `python3 <path> tags --file <file> --tag "NEEDS CLARIFICATION"` prints them without opening the
   file. Read the plan's Context before asking: a question put without it makes the user work out
   what you could have told them.
2. **Settle what is a lookup before asking anything.** A question whose answer is in the code, a
   document, a log or one command's output is not the user's to answer. Find it, say in one line
   what you found and where, and `resolve` it with that evidence. If the finding contradicts
   something the user already decided, it is a question again.
3. **Ask the rest one at a time, in dependency order**: a question whose answer settles another goes
   first. Use `AskUserQuestion`, or the harness's equivalent, and plain numbered text where there is
   none. Give 2-4 concrete options, the one you recommend first and marked as such, each saying what
   it changes. The question carries enough of the plan to be answered without opening it. A question
   whose answer is a name or a number is asked in prose. Do not hand over the list as a
   questionnaire: one answer often reshapes the next question.
4. **Record each answer before asking the next:**
   `python3 <path> resolve <file> '<words of the question>' --answer '<the decision, as the user gave it>'`.
   A session can end at any moment, and an answer that lives only in the conversation goes with it.
5. **An answer that raises a new question** adds a `[NEEDS CLARIFICATION:]` to the plan, asked next
   if it blocks the one after, left for later if not.
6. **"Not now" is an answer.** Rewrite the marker by hand as a `[DEFERRED:]` that keeps the question
   and gives the reason the user gave. It stops blocking `planned` and does not disappear.
7. **Commit when the interview ends or is paused** (`guide commit`). Resolved answers left
   uncommitted at the end of a turn are the thing a later session cannot find.

## Afterwards

When `tags --file <file> --tag "NEEDS CLARIFICATION"` prints nothing, put the next step to the user
as a choice: `set-status <file> planned` now that the gate has nothing left to refuse, or
`set-status <file> in-progress` to start building. `in-progress` is ungated, so a plan can be
started with questions open; say which are, instead of leaving them out of sight. Never `--force` a
status past the gate to save a question.

A plan with no open question to begin with: say so, and offer those same two.

## Why it is a procedure of its own

`resolve` and the gate already existed (`guide tags`). What was missing was the order of work: an
agent asked to "go through the open questions" tended to put them all at once, ask the user about
things it could have looked up, or keep the answers until the end. Added 2026-12-19, at the user's
request, so that one line can point an agent at the whole procedure. Not yet exercised end to end by
a behaviour run.
