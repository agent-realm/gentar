#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ramazan Polat
"""The drift gate: has this repository outgrown its suites?

    gentar/run.sh --surface     # this alone; --check runs it too

On in a repository that has gentar/surface.toml, and only there. That file
holds a command that prints what a user can touch, one item a line (a
subcommand, a config key), and for each item the suites that prove it or the
reason none does. The list comes from the repository's own code: one kept by
hand would be forgotten the same way a suite is.

Always checked: every item has a suite or a reason, nothing listed is gone,
and a named suite mentions its item. On a branch, against the commit it left
the default branch at:

  - the suite for a new item must fail on the old code, where the item does not
    exist, and in a part that mentions it. Else it proves nothing about it;
  - an assertion that changed or went away needs a reason, in a commit message
    of the branch:   Gentar-Reason: <suite or item>: <why>

It sees names. New behaviour behind an old name is `run.sh --review`'s, which
reports and never fails.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

if sys.version_info < (3, 11):               # here too: plan.py would restart as itself
    for candidate in (f"python3.{n}" for n in range(19, 10, -1)):
        if shutil.which(candidate):
            os.execvp(candidate, [candidate, os.path.abspath(__file__), *sys.argv[1:]])

import plan  # noqa: E402  (beside this file)
from plan import HERE, SCENARIOS, Refuse, _git, tomllib  # noqa: E402

REPO = HERE.parent
SURFACE = HERE / "surface.toml"
REASON = "Gentar-Reason"
DEFAULTS = ("origin/HEAD", "origin/main", "origin/master", "main", "master")


def load(text, where="surface.toml"):
    """{command, suites: {item: [suite]}, no_suite: {item: reason}}"""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refuse(f"{where}: not valid TOML: {exc}")
    unknown = sorted(set(data) - {"command", "suites", "no_suite"})
    if unknown:
        raise Refuse(f"{where}: unknown key(s): {', '.join(unknown)} (known: command, suites, no_suite)")
    if not isinstance(data.get("command"), str) or not data["command"].strip():
        raise Refuse(f"{where}: command must be a shell command that prints one item a line")
    for table in ("suites", "no_suite"):
        if not isinstance(data.setdefault(table, {}), dict):
            raise Refuse(f"{where}: {table} must be a table")
    for item, names in data["suites"].items():
        names = [names] if isinstance(names, str) else names
        if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
            raise Refuse(f"{where}: [suites] {item!r} must name one suite or a list of them")
        data["suites"][item] = names
    for item, why in data["no_suite"].items():
        if not isinstance(why, str) or not why.strip():
            raise Refuse(f"{where}: [no_suite] {item!r} needs its reason")
        if item in data["suites"]:
            raise Refuse(f"{where}: {item!r} is in both [suites] and [no_suite]")
    return data


def listed(command):
    """What the repository's own code says a user can touch."""
    try:
        r = subprocess.run(["bash", "-c", command], cwd=REPO, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=600)
    except subprocess.TimeoutExpired:
        raise Refuse("surface.toml: the command did not finish in 10 minutes")
    if r.returncode != 0:
        said = (r.stderr.strip() or r.stdout.strip() or "it said nothing").splitlines()[-1]
        raise Refuse(f"surface.toml: the command failed ({r.returncode}): {said[:200]}")
    items = sorted({line.strip() for line in r.stdout.splitlines()} - {""})
    if not items:
        raise Refuse("surface.toml: the command printed nothing, so it would let everything pass")
    return items


def words(item):
    """What a suite must mention: every word of the item. A kind in front
    ("key: account.headers") is for the reader."""
    return set(re.findall(r"[A-Za-z0-9_-]*[A-Za-z0-9][A-Za-z0-9_-]*", re.sub(r"^[A-Za-z ]+: ", "", item)))


def strings(value):
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return [s for v in value for s in strings(v)]
    return [value] if isinstance(value, str) else []


def mentioned(doc):
    """The words in what a suite does and asserts; not in its name or comments."""
    text = "\n".join(strings({k: v for k, v in doc.items() if k != "scenario"}))
    return set(re.findall(r"[A-Za-z0-9_-]+", text))


def parsed(text, name):
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refuse(f"{name}: not valid TOML: {exc}")


def default_branch():
    """The ref a branch is compared with, or None: the pull request's base in
    CI, else the first of DEFAULTS this repository has. Only a clone has
    origin/HEAD; one made with `git init` and `git push` has origin/main."""
    target = os.environ.get("GITHUB_BASE_REF", "")
    for name in ((f"origin/{target}",) if target else DEFAULTS):
        try:
            _git(REPO, "rev-parse", "-q", "--verify", f"{name}^{{commit}}")
            return name
        except Refuse:
            pass
    return None


def base():
    """The commit this branch left the default branch at; None when there is
    none to compare with (nothing here is newer, or default_branch() is None)."""
    target = os.environ.get("GITHUB_BASE_REF", "")
    if target and _git(REPO, "rev-parse", "--is-shallow-repository").strip() == "true":
        # CI checks out one commit; the branch's own commits hold the reasons.
        _git(REPO, "fetch", "-q", "--unshallow", "origin",
             f"+refs/heads/{target}:refs/remotes/origin/{target}")
    try:
        old = _git(REPO, "merge-base", "HEAD", default_branch() or "").strip()
    except Refuse:
        if target:
            raise Refuse(f"cannot find where this pull request left {target}: fetch it first")
        return None
    return None if old == _git(REPO, "rev-parse", "HEAD").strip() else old


def at(rev, path):
    """A file's text at a commit, or None."""
    try:
        return _git(REPO, "show", f"{rev}:gentar/{path}")
    except Refuse:
        return None


def suites_at(rev):
    names = _git(REPO, "ls-tree", "-z", "--name-only", rev, "gentar/scenarios/").split("\0")
    return {n.rsplit("/", 1)[-1][:-5]: parsed(_git(REPO, "show", f"{rev}:{n}"), n)
            for n in names if n.endswith(".toml")}


def reasons(old):
    """The branch's Gentar-Reason lines, without the label."""
    body = _git(REPO, "log", "--format=%B", f"{old}..HEAD")
    return re.findall(rf"(?m)^{REASON}:[ \t]*(\S.*)$", body)


def given(why, name):
    return any(w.startswith(f"{name}:") and w[len(name) + 1:].strip() for w in why)


def assertions(doc):
    """Each assertion of a suite, as something two suites can be compared by."""
    verify = doc.get("verify")
    out = []
    for kind, v in (verify.items() if isinstance(verify, dict) else ()):
        out += [(kind, json.dumps(x, sort_keys=True, default=repr)) for x in (v if isinstance(v, list) else [v])]
    return out


def bench_bound(old_suites, new_suites):
    """How many assertions a dry-run could check before, that now only a bench
    (or a credential) can. Still there, so no failure; said, because the check
    stops proving them."""
    def count(suites, here_only):
        return Counter(a for doc in suites.values() for a in assertions(doc) if not here_only
                       or not any((doc.get("scenario") or {}).get(k) for k in ("bench_only", "credentials")))
    return ((count(old_suites, True) - count(new_suites, True)) & count(new_suites, False)).total()


def gone(old_suites, new_suites, why):
    """Assertions of the old suites that no suite holds any more. One that moved
    to another suite is still there."""
    left = Counter(a for doc in new_suites.values() for a in assertions(doc))
    out = []
    for name, doc in sorted(old_suites.items()):
        lost = 0
        for a in assertions(doc):
            if left[a]:
                left[a] -= 1
            else:
                lost += 1
        if lost and given(why, name):
            said = next(w for w in why if w.startswith(f"{name}:"))
            print(f"surface: {lost} assertion(s) changed or removed, with the reason  {said}")
        elif lost:
            out.append(f"{name}: {lost} assertion(s) changed or removed without a reason. If the behaviour "
                       f"was meant to change, say so in a commit message:  {REASON}: {name}: <why>")
    return out


def failed(doc, said):
    """The words of each part of a suite that failed in a dry run, read from
    the lines under its verdict."""
    steps = doc.get("oracle", {}).get("steps", [])
    commands = doc.get("verify", {}).get("commands", [])
    out = []
    for kind, n, rest in re.findall(r"(?m)^  (step|verify|turn|file) (\d*)(.*)$", said):
        if "NOT verified here" in rest:
            continue                      # a turn only the arena can take: nothing failed
        if kind in ("step", "verify"):
            parts = steps if kind == "step" else commands
            part = parts[int(n)] if n and int(n) < len(parts) else ""
        else:
            part = doc.get("driver", {}) if kind == "turn" else rest
        out.append(mentioned({"part": part}))
    return out


def on_old_code(old, command, names):
    """What today's command lists on the code before this branch, and {suite:
    (its dry-run verdict there, the lines under it)}. Today's gentar/
    directory, everything else as it was."""
    tmp = Path(tempfile.mkdtemp(prefix="gd-"))
    try:
        tree, homes = tmp / "old", tmp / "t"
        homes.mkdir()
        _git(tmp, "clone", "-q", "--shared", "--no-checkout", str(REPO), str(tree))
        _git(tree, "checkout", "-q", "--detach", old)
        shutil.rmtree(tree / "gentar", ignore_errors=True)
        for rel in plan.shipped_files(str(REPO)) or []:
            if rel.startswith("gentar/") and not rel.endswith("/"):
                (tree / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(REPO / rel, tree / rel, follow_symlinks=False)
        # A list that got finer names things that were there all along.
        try:
            had = subprocess.run(["bash", "-c", command], cwd=tree, capture_output=True, text=True,
                                 stdin=subprocess.DEVNULL, timeout=600)
            there = {line.strip() for line in had.stdout.splitlines()} if had.returncode == 0 else set()
        except subprocess.TimeoutExpired:
            there = set()
        env = {**os.environ, "GENTAR_ADOPTION": str(tree / "gentar"), "TMPDIR": str(homes)}
        env.pop("GENTAR_DRYRUN_UNVERIFIED", None)
        r = subprocess.run([sys.executable, str(Path(__file__).with_name("dryrun.py")),
                            *(f"gentar/scenarios/{n}.toml" for n in names)],
                           cwd=tree, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        # name, verdict, everything up to the next verdict: what a command
        # printed runs over several lines, and not all are indented
        cut = re.split(r"(?m)^(\S+)\.toml: (.*)$", r.stdout)
        return there, {n: (v, said) for n, v, said in zip(cut[1::3], cut[2::3], cut[3::3])}
    finally:
        subprocess.run(["chmod", "-R", "u+w", str(tmp)], capture_output=True)   # Go's module cache
        shutil.rmtree(tmp, ignore_errors=True)


def check():
    cfg = load(SURFACE.read_text())
    items = listed(cfg["command"])
    docs = {p.stem: parsed(p.read_text(), p.name) for p in sorted(SCENARIOS.glob("*.toml"))}
    problems = []
    missing = [i for i in items if i not in cfg["suites"] and i not in cfg["no_suite"]]
    for i in missing:
        problems.append(f"{i!r} has no suite and no reason. In gentar/surface.toml, name the suite that "
                        f"proves it under [suites], or say under [no_suite] why none does")
    for i in sorted((set(cfg["suites"]) | set(cfg["no_suite"])) - set(items)):
        problems.append(f"{i!r} is in gentar/surface.toml, and the command no longer prints it: remove the line")
    for i, names in sorted(cfg["suites"].items()):
        for n in names:
            if n not in docs:
                problems.append(f"{i!r} names the suite {n!r}, which is not in gentar/scenarios/")
            elif lost := sorted(words(i) - mentioned(docs[n])):
                problems.append(f"{i!r} names the suite {n!r}, which never mentions {', '.join(lost)}")

    old = base()
    if old:
        why = reasons(old)
        before = at(old, "surface.toml")
        was_format, now_format = (parsed(t or "", "engine.toml").get("format", 1) for t in (
            at(old, "engine.toml"), (HERE / "engine.toml").read_text() if (HERE / "engine.toml").exists() else ""))
        if now_format <= was_format:          # taking the line out is not a migration
            were = suites_at(old)
            problems += gone(were, docs, why)
            if n := bench_bound(were, docs):
                print(f"surface: {n} assertion(s) that were checked here now need a bench or a credential")
        else:
            print("surface: the scenario format changed on this branch, so its assertions are not compared")
        # An item in no list before is new code. Without a list before, nobody knows.
        known = load(before, "surface.toml before this branch") if before is not None else None
        new = {i: n for i, n in cfg["suites"].items() if known and i in items
               and i not in known["suites"] and i not in known["no_suite"]}
        there, verdicts = (on_old_code(old, cfg["command"], sorted({n for v in new.values() for n in v if n in docs}))
                           if new else (set(), {}))
        for i in sorted(known["suites"] if known else ()):
            if i not in cfg["suites"]:
                print(f"surface: {i!r} had a suite and now has none: "
                      + (f"reason {cfg['no_suite'][i]!r}" if i in cfg["no_suite"] else "no longer listed"))
        for i, names in sorted(new.items()):
            said = {n: verdicts.get(n, ("no verdict", ""))[0] for n in names if n in docs}
            proven = any(words(i) <= part for n in said if n in verdicts for part in failed(docs[n], verdicts[n][1]))
            if i in there or proven or given(why, i) or not said:
                continue
            other = [n for n, v in said.items() if "FAIL" in v]
            if other:
                problems.append(f"{i!r} is new, and {', '.join(other)} fails on the code from before it, but no "
                                f"part that fails there mentions it. Put {i!r} in the assertion or step that "
                                f"needs the new code; or say why in a commit message:  {REASON}: {i}: <why>")
                continue
            passed = [n for n, v in said.items() if v == "ALL PASS"]
            if passed:
                problems.append(f"{i!r} is new, and {', '.join(passed)} passes on the code from before it: "
                                f"it does not prove {i!r}. Assert what only the new code does; or, if the item "
                                f"is not new, say so in a commit message:  {REASON}: {i}: <why>")
            else:
                print(f"surface: {i!r} is new, and whether its suite can fail is not known here: "
                      + "; ".join(f"{n}: {v}" for n, v in said.items()))
    elif default_branch():
        print(f"surface: no earlier commit to compare with (nothing here is newer than {default_branch()}), "
              "so only the list is checked")
    else:
        # Said where a failure is said: a check that compares nothing looks like one that passed.
        print(f"surface: NOT compared with the code from before this branch: this repository has none of "
              f"{', '.join(DEFAULTS)}. New items and changed assertions are not checked. Where a remote has "
              "the default branch:  git remote set-head origin -a", file=sys.stderr)
    for p in problems:
        print(f"surface: {p}", file=sys.stderr)
    print(f"surface: {len(items)} item(s), {len(cfg['suites'])} with a suite, {len(cfg['no_suite'])} with a "
          f"reason: " + (f"{len(problems)} problem(s)" if problems else "clean"))
    return 1 if problems else 0


def main(argv):
    try:
        if argv[1:] == ["base"]:                 # run.sh --review's default
            print(base() or "")
            return 0
        if not SURFACE.exists():
            raise Refuse("gentar/surface.toml is missing: the drift gate is off here (docs/guides/drift-gate.md)")
        return check()
    except Refuse as exc:
        print(f"surface: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
