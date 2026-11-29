"""Build a disposable plan-conveyor machine under ~/e2e (WSL native fs) and print each step.

Run inside WSL: python3 ~/e2e_setup.py. Removes and recreates ~/e2e every run.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
E = HOME / "e2e"
PROJECTS = E / "projects"
PERSONAL = PROJECTS / "github.com-personal"
CONFIG = E / "config.toml"
PLANS = HOME / "projects" / "agent-skills" / "skills" / "plan-conveyor" / "scripts" / "plans.py"

ENV = {k: v for k, v in os.environ.items() if not k.startswith(("PLANS_", "PLAN_CONVEYOR", "CLAUDE_CODE"))}
ENV.update(
    PLAN_CONVEYOR_CONFIG=str(CONFIG),
    PLANS_HOME=str(E / "plans"),
    GIT_AUTHOR_NAME="E2E",
    GIT_AUTHOR_EMAIL="e2e@example.invalid",
    GIT_COMMITTER_NAME="E2E",
    GIT_COMMITTER_EMAIL="e2e@example.invalid",
)


def sh(args: list[str], cwd: Path | None = None, show: bool = False) -> subprocess.CompletedProcess[str]:
    r = subprocess.run(args, cwd=cwd, env=ENV, capture_output=True, text=True, check=False)
    if show or r.returncode:
        print(f"$ {' '.join(args)}  (cwd {cwd}) -> {r.returncode}")
        print(r.stdout.rstrip())
        if r.stderr.strip():
            print("stderr:", r.stderr.rstrip())
    return r


def repo(path: Path, origin: str) -> None:
    path.mkdir(parents=True)
    sh(["git", "init", "-q", "-b", "main"], path)
    (path / "README.md").write_text("x\n")
    sh(["git", "add", "README.md"], path)
    sh(["git", "commit", "-q", "-m", "init"], path)
    sh(["git", "remote", "add", "origin", origin], path)


def main() -> None:
    if E.exists():
        shutil.rmtree(E)
    PERSONAL.mkdir(parents=True)
    for name in ("agent-skills", "repo-tasks"):
        sh(["git", "clone", "-q", str(HOME / "projects" / name), str(PERSONAL / name)])
        sh(["git", "remote", "set-url", "origin", f"https://github.com/TheodoreAD/{name}.git"], PERSONAL / name)
    repo(PROJECTS / "client-a-bitbucket" / "team" / "api", "https://bitbucket.client-a.example/team/api.git")
    repo(PROJECTS / "client-b-gitlab" / "grp" / "svc", "https://gitlab.client-b.example/grp/svc.git")
    CONFIG.write_text(
        f'projects_root = "{PROJECTS}"\n'
        f'store = "{E / "plans"}"\n'
        'default = "store"\n'
        'activities = ["public", "contractor"]\n'
        'onboarded = "2026-11-29"\n'
        'own_accounts = ["TheodoreAD"]\n'
        "[ownership]\n"
        '"github.com-personal" = "own"\n"client-a-bitbucket" = "shared"\n"client-b-gitlab" = "shared"\n'
        "[activity]\n"
        '"client-a-bitbucket" = "contractor"\n"client-b-gitlab" = "contractor"\n'
        "[roots]\n"
        '"github.com-personal" = "repo"\n'
        "[repos]\n"
        '"github.com-personal/repo-tasks" = "store"\n'
    )
    skills, tasks = PERSONAL / "agent-skills", PERSONAL / "repo-tasks"
    sh([sys.executable, str(PLANS), "install", "--quiet"], skills)
    for store in (E / "plans", E / "plans-sensitive"):
        sh(["git", "config", "user.name", "E2E"], store)
        sh(["git", "config", "user.email", "e2e@example.invalid"], store)

    def plans(*args: str, cwd: Path = skills, show: bool = True) -> subprocess.CompletedProcess[str]:
        return sh([sys.executable, str(PLANS), *args], cwd, show=show)

    print("\n===== A. scan a file outside every repo")
    scratch = E / "scratch"
    scratch.mkdir()
    (scratch / "dirty.txt").write_text("a line naming client-a-bitbucket in a transcript\n")
    (scratch / "clean.txt").write_text("nothing private here\n")
    plans("scan", "--path", str(scratch / "dirty.txt"))
    plans("scan", "--path", str(scratch / "clean.txt"))

    print("\n===== B. a committed filing for a store-routed repo is announced there")
    plans("where", cwd=tasks)
    r = plans("new", "e2e-committed-filing", "--for", "github.com-personal/repo-tasks")
    filed = next((line.split(None, 1)[1] for line in r.stdout.splitlines() if line.startswith("created:")), None)
    print("filed path:", filed)
    if filed:
        plans("commit", filed, "-m", "repo-tasks: e2e committed filing")
    plans("absorb", cwd=tasks)

    print("\n===== C. an uncommitted filing is held back")
    plans("new", "e2e-uncommitted-filing", "--for", "github.com-personal/repo-tasks")
    plans("absorb", cwd=tasks)
    sh(["git", "status", "--short"], E / "plans", show=True)

    print("\n===== D. archive_stores")
    r = plans("doctor", show=False)
    print("\n".join(line for line in r.stdout.splitlines() if "plans-clients" in line or "archived" in line))
    plans("config", "set", "archive_stores", '["client-a-bitbucket", "client-b-gitlab"]')
    r = plans("doctor", show=False)
    out = r.stdout.splitlines()
    start = next((i for i, line in enumerate(out) if line.startswith("problems")), len(out))
    print("\n".join(out[start:]))
    print("\n".join(line for line in out if "archived" in line or "plans-clients" in line))

    print("\n===== E. an uncommitted filing for a repo-routed repo is held by absorb --apply")
    r = plans("new", "e2e-held-filing", "--for", "github.com-personal/agent-skills", cwd=tasks)
    held = Path(next(line.split(None, 1)[1] for line in r.stdout.splitlines() if line.startswith("created:")))
    plans("absorb", "--apply")
    print("still in store:", held.exists(), "| in repo:", (skills / "plans" / held.name).exists())
    plans("commit", str(held), "-m", "agent-skills: e2e held filing", cwd=tasks)
    plans("absorb", "--apply")
    print("still in store:", held.exists(), "| in repo:", (skills / "plans" / held.name).exists())


if __name__ == "__main__":
    main()
