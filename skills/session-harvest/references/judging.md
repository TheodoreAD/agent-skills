# What a finding means

Read a row here when you are not sure of it. Each line stands for something that went wrong once.

## Keeping and routing

- **A rule seen once is a guess.** "Always do X", drawn from what this session or two sibling repos
  happened to do, is checked against the tool's own documentation before it is written down. A wrong
  rule in a shared file costs every later reader, and nobody re-derives it there.
- **A variant of a rule that exists extends its section**, without a heading of its own. Read the
  source of a generated file first: the deployed copy in your context can have older headings.
- **A file that an open plan is reshaping** gets no additions: put the candidate into that plan.
- **A rule that was broken** is filed with which of three it was: followed and still wrong, argued
  around, or not followed. Each has another fix. Look for an existing plan first and add to it.
- **Evidence for a plan somebody filed for another repo** is a new filing that names that plan,
  never an edit: the other session may be taking it in at this moment.

## The sweep's rows

- **Unpushed, not of this session**: may be another session's unfinished work, and a push publishes
  it. Ask that session or the user. Yours is known by the time of the commit call, so a commit made
  by a program you started without the word "commit" in the call shows up here.
- **An unpushed commit that corrects something already pushed** is urgent: the remote says something
  you know to be false.
- **Fetch failed**: every count is against an old ref, however right it looks. A resumed session
  often still points at an ssh agent that is gone; set the variable for the one call.
- **CI, no runs**: right for a branch without a workflow. For work that went in by pull request,
  look at the pull request's own run.
- **Plans store, uncommitted**: other sessions wait while it is. Yours: commit it now. Not yours:
  somebody is writing. Unpushed costs only the backup, since every session reads the local folder.
- **The name scan finds hits in pushed commits**: report them and let the user decide about the
  history. Editing the file changes nothing about what is public.
- **A clean name scan** says that no known name is in the commits. It cannot see a quote, a number
  or a story that gives a private project away: read what you quoted yourself.
- **A skill whose installed copy is another version**: other sessions run the old one until it is
  pushed and installed. Say whose move that is; a close-out installs nothing.

## Processes and leftovers

- **A listening server**: what it serves and to whom is the finding, not that it runs. A development
  server usually binds every interface. One over a repo's root hands out `.env` and `.git`, and on
  loopback still to everything running as this user.
- **A process that comes back after it was stopped** is started by something. Name that, and don't
  stop it in a loop.
- **A file edited outside every repo** has no history: say what would bring it back, or that nothing
  would.

## Work with others

- **Work handed to another session** is named in the report with what it blocks here. Don't check on
  it yourself.
- **A finding in another repo or in old history** is probably known: look at that repo's recent
  commits and open plans before you report it as new.
- **A push that other repos feel at once** (a module they install unpinned): say which, in the
  report. Changing them is not this session's job.
