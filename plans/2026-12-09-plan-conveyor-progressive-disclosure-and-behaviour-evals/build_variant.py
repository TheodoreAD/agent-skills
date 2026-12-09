"""Build the slim plan-conveyor variant: a hand-written core SKILL.md, and every section of the real
SKILL.md moved verbatim into one reference file per moment. Nothing is reworded or dropped.

python build_variant.py <real skill dir> <core.md> <out dir>
"""

import re
import shutil
import sys
from pathlib import Path

skill, core, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
text = (skill / "SKILL.md").read_text(encoding="utf-8")
lines = text.splitlines()
front_end = next(i for i, line in enumerate(lines[1:], start=1) if line.strip() == "---")
frontmatter = "\n".join(lines[: front_end + 1])

# Each `##` section (with its `###` children) goes to one file, by its heading.
MOMENTS = {
    "What this skill reads, runs and writes": "setup-and-machine",
    "Run the script, don't re-derive it": "working-with-plans",
    "Where a plan file goes": "setup-and-machine",
    "Never let a client's identity reach a repo you publish": "confidentiality-and-stores",
    "Something that belongs to a repo you are not in": "cross-repo-and-absorb",
    "Plans that belong to no repo yet": "working-with-plans",
    "Asking what is open": "working-with-plans",
    "Which repo does a plan belong to?": "working-with-plans",
    "Creating a plan": "working-with-plans",
    "Committing a plan file": "committing",
    "Renaming a plan": "committing",
    "Attaching evidence to a plan": "working-with-plans",
    "Tags": "tags-and-status",
    "Promoting a plan": "tags-and-status",
    "Plans that arrive from another repo": "cross-repo-and-absorb",
    "Where retired content goes": "retiring",
    "Retiring a plan": "retiring",
    "Getting a retired plan back": "retiring",
    "Consolidating a session's plans and loose documents into one": "consolidating",
    "Migrating a legacy single plan file": "consolidating",
    "Don't stash future work in prose docs": "working-with-plans",
}
TITLES = {
    "setup-and-machine": "Setting a machine up, routing, doctor and upgrades",
    "confidentiality-and-stores": "Confidentiality, pushing and syncing stores",
    "cross-repo-and-absorb": "Work for another repo, and absorbing what was filed here",
    "working-with-plans": "Listing, creating and attaching",
    "committing": "Committing and renaming plans",
    "tags-and-status": "Tags and promotion",
    "retiring": "Retiring a plan, and getting one back",
    "consolidating": "Consolidating a session, and migrating legacy documents",
}

sections: list[tuple[str, list[str]]] = []
fence = False
for line in lines[front_end + 1 :]:
    if line.lstrip().startswith(("```", "~~~")):
        fence = not fence
    if not fence and line.startswith("## "):
        sections.append((line[3:].strip(), [line]))
    elif sections:
        sections[-1][1].append(line)

if out.exists():
    shutil.rmtree(out)
shutil.copytree(skill, out, ignore=shutil.ignore_patterns("__pycache__"))
moved: dict[str, list[str]] = {}
for heading, body in sections:
    target = MOMENTS.get(heading)
    if target is None:
        sys.exit(f"unmapped section: {heading!r}")
    # One level down, so the file's own title is the only `#`.
    moved.setdefault(target, []).append(
        "\n".join(re.sub(r"^(#+) ", r"#\1 ", text) if text.startswith("#") else text for text in body)
    )
for target, bodies in moved.items():
    page = f"# {TITLES[target]}\n\nMoved verbatim from SKILL.md, which keeps only the rules for every turn.\n\n"
    page += "\n\n".join(b.strip("\n") for b in bodies) + "\n"
    page = page.replace("](references/", "](")
    (out / "references" / f"{target}.md").write_text(page, encoding="utf-8")

(out / "SKILL.md").write_text(frontmatter + "\n\n" + core.read_text(encoding="utf-8"), encoding="utf-8")
total = sum(len(p.read_text(encoding="utf-8")) for p in (out / "references").glob("*.md"))
print(f"core SKILL.md: {len((out / 'SKILL.md').read_text(encoding='utf-8'))} chars (was {len(text)})")
print(f"references: {total} chars across {len(list((out / 'references').glob('*.md')))} files")
print(f"moved {len(sections)} sections; original chars in sections: {sum(len(chr(10).join(b)) for _, b in sections)}")
