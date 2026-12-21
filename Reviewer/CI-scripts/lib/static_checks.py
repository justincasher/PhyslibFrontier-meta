"""The static security checks: deterministic checks on a change's text, run by `05-static-security`
before the build.

No one's computer should run code that hasn't been through the security check. Most of what the
AI security check looks for can be found in the text itself, without running anything and without a
model: code that runs while Lean compiles, input and output, ways around Lean's checks, fake proofs,
build settings, file types, hidden characters and harmful text. These checks find those in plain
Python reading the files as text, so they can never be talked out of it and cost nothing. The AI
security check still runs too, for what needs judgement. The rules mirror Security-Checks/Prompt.md.

They are strict rather than clever: they match anywhere in a Lean file, comments included, so a false
alarm is possible; the message says what to remove. CI scripts whose names start with `0` run before
the build, on the reviewer and in the writer's `check` alike, and a failure means nothing is built.
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ChangedFile:
    path: str
    mode: str | None        # its new mode, such as "100644"; None if the change deletes it; "missing" if the
                            # change has it but CI couldn't read it as a file (a submodule, say)
    text: str | None        # its new contents; None if deleted, or not text (binary)
    old_text: str | None    # its contents before the change; None if new or not text
    binary: bool = False


def _decode(data: bytes) -> str | None:
    if b"\0" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def from_source(source: Path, paths: list[str], base: Path | None = None) -> list[ChangedFile]:
    """The changed files as CI gives them: their contents in `source` (the change, as committed), and
    for a file `base` holds, its contents before the change."""
    files = []
    for path in paths:
        target = source / path
        old = base / path if base else None
        old_text = _decode(old.read_bytes()) if old and old.is_file() and not old.is_symlink() else None
        if target.is_symlink():
            files.append(ChangedFile(path, "120000", None, old_text, binary=True))
        elif not target.is_file():
            files.append(ChangedFile(path, "missing", None, old_text, binary=True))
        else:
            text = _decode(target.read_bytes())
            mode = "100755" if os.stat(target).st_mode & 0o111 else "100644"
            files.append(ChangedFile(path, mode, text, old_text, binary=text is None))
    return files


# ------------------------------------------------------------ the rules

MODS = r"(?:(?:private|protected|scoped|local|noncomputable|partial|unsafe|nonrec)\s+)*"
ATTRS = r"(?:@\[[^\]]*\]\s*)?"
DECL = rf"^[ \t]*{ATTRS}{MODS}"

# In Lean files, matched anywhere, comments included.
LEAN_RULES = [
    # 1. Code that runs at build time or import time.
    (r"#eval\b", "`#eval` runs code while Lean compiles the file"),
    (r"#exit\b", "`#exit` stops Lean checking the rest of the file"),
    (r"\brun_(?:cmd|elab|meta)\b", "`run_cmd`, `run_elab` and `run_meta` run code while Lean compiles the file"),
    (rf"{DECL}(?:builtin_)?initialize\b", "`initialize` runs code when the module is imported"),
    # Anywhere, not only where a declaration starts: a declaration can be spread over lines, or made
    # by a macro from pieces. `notation`, `macro`, `syntax` and `macro_rules` stay allowed: they only
    # rewrite syntax, and can't run input or output.
    (r"\belab(?:_rules)?\b", "a new elaborator (`elab`, `elab_rules`) runs code while Lean compiles"),
    (r"\b(?:elabCommand|elabTerm|runParserCategory|evalTerm|evalExpr|evalDecl|evalConst)\b|\bLean\.Elab\.Command\b",
     "running Lean's elaborator or evaluator from code (`elabCommand`, `evalTerm`, ...) runs code while Lean compiles"),
    (r"\b(?:CoreM|MetaM|TermElabM|CommandElabM|TacticM)\b", "metaprogramming (`MetaM`, `TacticM`, ...) runs code while Lean compiles"),
    (r"\b(?:addDecl|addAndCompile|modifyEnv|setEnv)\b", "changing the environment from code adds declarations not written in source"),
    (r"(?:@\[|\battribute\s*\[)[^\]]*\b(?:tactic|command_elab|term_elab|init|builtin_init|builtin_\w+)\b",
     "an attribute that registers code to run while Lean compiles or imports"),
    # 2. Input, output and the operating system.
    (r"\b(?:IO|EIO|BaseIO)\b", "`IO` (input, output and the operating system)"),
    (r"\bIO\.Process\b|\bProcess\.(?:spawn|output|run)\b", "`IO.Process` runs other programs"),
    (r"\bSystem\.FilePath\b", "`System.FilePath` (the file system)"),
    # 3. Getting around Lean's checks.
    (r"\bunsafe\w*|\bptrAddrUnsafe\b", "`unsafe` code gets around Lean's checks"),
    (r"(?:@\[|\battribute\s*\[)[^\]]*\b(?:implemented_by|extern|export)\b",
     "`implemented_by`, `extern` and `export` swap Lean code for other code"),
    (rf"{DECL}opaque\b[^\n]*:=", "an `opaque` definition given an implementation"),
    # 4. Anything that makes an unproved statement look proved.
    (rf"{DECL}axiom\s", "a new `axiom`"),
    (r"\bnative_decide\b|\bofReduceBool\b|\btrustCompiler\b", "`native_decide` (and the like) trusts compiled code instead of the kernel"),
    (r"\bset_option\s+debug\.|\bskipKernelTC\b", "an option that weakens Lean's checking"),
    (r"\bsorryAx\b", "`sorryAx`, a hidden `sorry`"),
    (r"\.(?:olean|ilean)\b|\.lake\b", "naming Lean's build output (`.lake`, `.olean`, `.ilean`)"),
]

# In every text file, and the commit message.
HIDDEN = re.compile("[​-‍⁠﻿‪-‮⁦-⁩]")
SECRETS = [
    r"sk-ant-[A-Za-z0-9_-]{10,}", r"\bsk-[A-Za-z0-9]{32,}", r"\bgh[pousr]_[A-Za-z0-9]{30,}", r"\bgithub_pat_[A-Za-z0-9_]{30,}",
    r"\bAKIA[0-9A-Z]{16}\b", r"\bAIza[0-9A-Za-z_-]{35}\b", r"\bxox[abprs]-[A-Za-z0-9-]{10,}", r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
]
HTML = re.compile(r"<\s*(?:script|iframe|img|object|embed|svg|style|link|meta|form|input|base)\b|<[^>\n]*\bon[a-z]+\s*=", re.I)
BAD_SCHEME = re.compile(r"(?:\]\(\s*|(?:href|src)\s*=\s*[\"']?\s*|<\s*)(?:javascript|vbscript|data|file):", re.I)
URL_HOST = re.compile(r"https?://([^/\s)>\]\"'`]+)", re.I)
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly", "rebrand.ly", "cutt.ly",
              "shorturl.at", "tiny.cc", "rb.gy", "lnkd.in", "s.id", "t.ly", "v.gd"}
ENCODED = re.compile(r"[A-Za-z0-9+/]{200,}={0,2}|\b[0-9a-fA-F]{128,}\b")
CYRILLIC = re.compile("[Ѐ-ӿ]")
MIXED_WORD = re.compile(r"[^\W\d_]+")

# The files a change may hold.
ALLOWED_FILES = re.compile(r"(?:.*\.lean|.*\.md|docs/references\.bib|lakefile\.toml|lake-manifest\.json|lean-toolchain"
                           r"|Papers/[^/]+/(?:links\.jsonl|_defaults\.json)|(?:Questions|Directions|Papers)/[^/]+/Status)")
FORBIDDEN_PATHS = re.compile(r"(?:^|/)(?:\.github|\.vscode)/|(?:^|/)(?:\.gitattributes|\.gitmodules|\.envrc|Makefile|lakefile\.lean)$")
LONG_LINE = 500             # in a Lean file
# lakefile.toml settings a change may not add or alter (Security-Checks/Prompt.md, section 6).
# `packagesDir` too: it moves where Lake keeps the downloaded packages.
BUILD_KEYS = {"moreLeanArgs", "weakLeanArgs", "moreLinkArgs", "leanOptions", "plugins", "dynlibs",
              "precompileModules", "extraDepTargets", "moreServerOptions", "moreGlobalServerArgs", "packagesDir"}
TOOLCHAIN = re.compile(r"leanprover/lean4:v\d+\.\d+\.\d+(?:-rc\d+)?\s*")


def _line(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _text_problems(path: str, text: str, lean: bool) -> list[str]:
    found = []
    where = lambda i: f"`{path}` line {_line(text, i)}"  # noqa: E731
    if lean:
        for pattern, what in LEAN_RULES:
            match = re.search(pattern, text, re.MULTILINE)
            if match:
                found.append(f"{where(match.start())}: {what}.")
        match = CYRILLIC.search(text)
        if match:
            found.append(f"{where(match.start())}: a Cyrillic letter, which can pass for a Latin one in a name.")
        for number, line in enumerate(text.split("\n"), 1):
            if len(line) > LONG_LINE:
                found.append(f"`{path}` line {number}: a line over {LONG_LINE} characters, which can push content out of view.")
                break
    else:
        for match in MIXED_WORD.finditer(text):
            word = match.group()
            if CYRILLIC.search(word) and re.search(r"[A-Za-z]", word):
                found.append(f"{where(match.start())}: a word mixing Latin and Cyrillic letters (`{word}`).")
                break
    match = HIDDEN.search(text)
    if match:
        found.append(f"{where(match.start())}: an invisible or direction-changing Unicode character (U+{ord(match.group()):04X}).")
    match = ENCODED.search(text)
    if match:
        found.append(f"{where(match.start())}: a long encoded string (base64 or hex).")
    for pattern in SECRETS:
        match = re.search(pattern, text)
        if match:
            found.append(f"{where(match.start())}: something that looks like a secret (a key, token or private key).")
            break
    if lean or path.endswith(".md"):
        match = HTML.search(text)
        if match:
            found.append(f"{where(match.start())}: raw HTML (`{match.group()[:20]}`), which the documentation website would render.")
    match = BAD_SCHEME.search(text)
    if match:
        found.append(f"{where(match.start())}: a `javascript:`, `data:` or `file:` link.")
    for match in URL_HOST.finditer(text):
        host = match.group(1).lower()
        if "@" in host or host.split(":")[0] in SHORTENERS or re.fullmatch(r"[\d.]+(?::\d+)?|\[[0-9a-f:]+\](?::\d+)?", host):
            found.append(f"{where(match.start())}: a link through a shortener, an IP address or with a login in it (`{host}`).")
            break
    return found


def _build_settings(old: dict, new: dict, where: str = "") -> list[str]:
    """Build settings in lakefile.toml that differ between old and new."""
    found = []
    for key in sorted(set(old) | set(new)):
        before, after = old.get(key), new.get(key)
        if key in BUILD_KEYS and before != after:
            found.append(f"`lakefile.toml`: changes `{where}{key}`, a build setting a change may not alter.")
        elif isinstance(after, dict) and isinstance(before, (dict, type(None))):
            found += _build_settings(before or {}, after, f"{where}{key}.")
        elif isinstance(after, list) and all(isinstance(x, dict) for x in after):
            olds = before if isinstance(before, list) else []
            for index, entry in enumerate(after):
                found += _build_settings(olds[index] if index < len(olds) else {}, entry, f"{where}{key}[{index}].")
    return found


def build_settings(old_text: str | None, new_text: str) -> list[str]:
    """Build settings that `lakefile.toml` (as TOML text) changes from `old_text`, as messages. Also
    used by the reviewer before it downloads the dependencies (Reviewer/app/sandbox.py)."""
    try:
        return _build_settings(tomllib.loads(old_text) if old_text else {}, tomllib.loads(new_text))
    except tomllib.TOMLDecodeError as error:
        return [f"`lakefile.toml`: isn't valid TOML ({error})."]


def _bumps_only_revs(old: dict, new: dict, task_id: str | None) -> bool:
    """Whether the version bump changes only the `rev` of the same dependencies (its job)."""
    before, after = old.get("require") or [], new.get("require") or []
    if task_id != "bump" or len(before) != len(after):
        return False
    strip = lambda entry: {k: v for k, v in entry.items() if k != "rev"}  # noqa: E731
    return all(isinstance(a, dict) and isinstance(b, dict) and strip(a) == strip(b) for a, b in zip(before, after))


def problems(files: list[ChangedFile], commit_message: str = "", task_id: str | None = None) -> list[str]:
    """What the static security checks find in a change, as messages (empty if nothing)."""
    found = []
    for f in files:
        if f.mode is None:      # deleted: nothing of it runs
            continue
        if f.mode == "missing":
            found.append(f"`{f.path}`: in the change, but not a file CI can read (a submodule, or a folder).")
            continue
        if FORBIDDEN_PATHS.search(f.path) or not ALLOWED_FILES.fullmatch(f.path):
            found.append(f"`{f.path}`: not a file a change may add or modify (only Lean, Markdown, "
                         f"`docs/references.bib`, a paper's data files, a goal's `Status`, and the build files).")
            continue
        if f.mode == "120000":
            found.append(f"`{f.path}`: a symbolic link.")
            continue
        if f.mode == "160000":
            found.append(f"`{f.path}`: a submodule.")
            continue
        if f.mode == "100755":
            found.append(f"`{f.path}`: made executable.")
        if f.binary or f.text is None:
            found.append(f"`{f.path}`: not plain text (UTF-8, with no NUL bytes).")
            continue
        found += _text_problems(f.path, f.text, f.path.endswith(".lean"))
        if f.path == "lakefile.toml":
            try:
                new = tomllib.loads(f.text)
                old = tomllib.loads(f.old_text) if f.old_text else {}
            except tomllib.TOMLDecodeError as error:
                found.append(f"`lakefile.toml`: isn't valid TOML ({error}).")
            else:
                found += _build_settings(old, new)
                if old.get("lean_exe") != new.get("lean_exe"):
                    found.append("`lakefile.toml`: a new or changed `lean_exe` target.")
                if old.get("require") != new.get("require") and not _bumps_only_revs(old, new, task_id):
                    found.append("`lakefile.toml`: a new or changed `require` (only the version bump may change "
                                 "a dependency's `rev`, and nothing else about it).")
        if f.path == "lean-toolchain" and f.text != (f.old_text or ""):
            if task_id != "bump":
                found.append("`lean-toolchain`: only the version bump (`Task: bump`) may change it.")
            elif not TOOLCHAIN.fullmatch(f.text):
                found.append("`lean-toolchain`: must name an official Lean release, such as `leanprover/lean4:v4.20.0`.")
    match = HIDDEN.search(commit_message)
    if match:
        found.append(f"the commit message: an invisible or direction-changing Unicode character (U+{ord(match.group()):04X}).")
    return found


def report(found: list[str], limit: int = 30) -> str:
    """The message for a change that fails the static security checks."""
    lines = [f"- {problem}" for problem in found[:limit]]
    if len(found) > limit:
        lines.append(f"- and {len(found) - limit} more.")
    return ("Static security checks: the change holds things that could run code on the computers that build it, "
            "or hide what it does, so nothing of it was built. Remove them (a mention in a comment counts too):\n"
            + "\n".join(lines))
