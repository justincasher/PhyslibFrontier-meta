"""The review handbooks: which pages a change is checked against.

The reviewer servers use this file, and the Writer imports it, so writers
work to exactly the pages they will be reviewed against.

The handbooks are listed in reviewer.toml, as [[code_review.handbook]]:

    name          shown in the review, such as "Code"
    folder        the handbook's pages: every .md file in it except README.md
    with_physlib  if true, Physlib's contribution handbook comes first, minus
                  the pages named in `physlib_exclude`; a page in `folder`
                  with the same file name as a Physlib page replaces it
    works_on      if set, the handbook is used only for changes whose task
                  has this `works_on` in Writer/tasks.toml ("question",
                  "direction" or "paper"); if not, for every change

Physlib's handbook is a shallow, sparse clone of `handbook_repo`, refreshed
every `handbook_refresh_hours`.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path


def refresh_physlib(cfg: dict, checkout: Path, log=print) -> None:
    """Bring the clone of Physlib's handbook up to date, if it is old. Keeps the old copy if that fails."""
    stamp = checkout.with_name(checkout.name + ".updated")
    if stamp.exists() and time.time() - stamp.stat().st_mtime < cfg["handbook_refresh_hours"] * 3600:
        return
    try:
        if not (checkout / ".git").exists():
            subprocess.run(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse",
                            cfg["handbook_repo"], str(checkout)], check=True, capture_output=True, text=True)
        else:
            # Fetch the latest commit and move to it. (A `git pull` fails here: in a one-commit-deep
            # copy, the old and new commits share no history, so git can't reconcile them.)
            subprocess.run(["git", "-C", str(checkout), "fetch", "-q", "--depth", "1", "origin", "HEAD"],
                           check=True, capture_output=True, text=True)
            subprocess.run(["git", "-C", str(checkout), "reset", "-q", "--hard", "FETCH_HEAD"],
                           check=True, capture_output=True, text=True)
        subprocess.run(["git", "-C", str(checkout), "sparse-checkout", "set", cfg["handbook_path"]],
                       check=True, capture_output=True, text=True)
        stamp.touch()
    except subprocess.CalledProcessError as error:
        log(f"Couldn't refresh Physlib's contribution handbook, keeping the copy from last time: "
            f"{(error.stderr or '').strip()}")


def physlib_pages(cfg: dict, checkout: Path, log=print) -> dict[str, str]:
    """Physlib's handbook pages, minus the excluded ones. Empty if there is no copy yet. A link, or a page
    that leads outside the copy, is left out: it could point at any file on this computer."""
    folder = checkout / cfg["handbook_path"]
    if not folder.is_dir():
        return {}
    pages = {p.name: p.read_text() for p in sorted(folder.glob("*.md")) if p.name != "README.md"
             and not p.is_symlink() and p.resolve().is_relative_to(checkout.resolve())}
    for name in cfg.get("physlib_exclude", []):
        if pages.pop(name, None) is None:
            log(f"Note: physlib_exclude names {name}, which isn't a page of Physlib's handbook.")
    return pages


def for_task(cfg: dict, config_dir: Path, physlib: dict[str, str], works_on: str | None) -> dict[str, dict[str, str]]:
    """The handbooks a change for a task with this `works_on` is reviewed against: {handbook: {page: text}}."""
    chosen: dict[str, dict[str, str]] = {}
    for handbook in cfg.get("handbook", []):
        if handbook.get("works_on") not in (None, works_on):
            continue
        pages = dict(physlib) if handbook.get("with_physlib") else {}
        folder = config_dir / handbook["folder"]
        for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
            if path.name != "README.md":
                pages[path.name] = path.read_text()
        chosen[handbook["name"]] = pages
    return chosen
