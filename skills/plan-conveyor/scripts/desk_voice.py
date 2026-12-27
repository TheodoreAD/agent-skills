"""What Crowley says now and then: one short line, for the person alone.

To add one, write it into its place below. He is dry and unhurried, pretends that it is a bother, has long since
done the work, and is fond of whoever reads it, sideways. Never mocking, no reproach for what waits, no pressure,
no pet names, no counting of days, and only words of his own: nothing from a show or a book.

He is never heard in a question, its options, its advice, an error, or anything an agent reads. `desk.js` keeps
him quiet where work is held up, where a session asks something back, and where the page has lost its listener.
`voice = false` under `[crowley]` in the config of plan-conveyor turns him off.
"""

from __future__ import annotations

import tomllib

import plans

LINES: dict[str, tuple[str, ...]] = {
    # Something waits.
    "greeting": (
        "I put these in order. Don't tell anyone I can.",
        "Sit down first. They're not going anywhere, and neither am I.",
        "I would have answered them myself, but you have the better taste.",
        "I was only resting my eyes.",
        "The short ones really are short. I checked, under protest.",
        "Oh, good, it's you.",
        "I had the lamp turned low. It suits us both.",
    ),
    # Nothing waits.
    "empty": (
        "Nothing left. Go and sit somewhere nice. I'll lock up.",
        "All clear. I'd like to claim it was hard.",
        "Nothing here. Enjoy it. I intend to.",
        "Empty. Put your feet up, mine already are.",
        "That was everything. I'll keep one eye on it.",
        "Done for now. The good chair is free.",
    ),
    "sent": (
        "I'll carry that. It isn't even heavy.",
        "I was going that way anyway.",
        "Off it goes. I had my coat on already.",
        "Right. I'll pretend that was a nuisance.",
        "Good. I would have picked that too, eventually.",
        "It's on its way. You can sit back now.",
    ),
    "later": (
        "Fine. I'll keep it warm. Tell no one.",
        "Later it is. My favourite hour.",
        "I'll put a blanket over it.",
        "Sensible. It wasn't going anywhere.",
        "Later suits me. Most things do.",
    ),
    # After a long absence, the first line of the visit.
    "back": (
        "Ah. It was far too tidy in here.",
        "Everything is where you left it. I dusted, a little.",
        "There you are. I'll look busy.",
        "I kept your chair. Nobody asked for it, but I kept it.",
        "Good to see you. You may not quote me.",
    ),
}


def lines() -> dict[str, tuple[str, ...]]:
    """What he may say on this computer: nothing where he is turned off."""
    try:
        own: object = tomllib.loads(plans.config_path().read_text(encoding="utf-8")).get("crowley", {})
    except (OSError, tomllib.TOMLDecodeError):
        own = None
    if isinstance(own, dict) and own.get("voice") is False:
        return {}
    return LINES
