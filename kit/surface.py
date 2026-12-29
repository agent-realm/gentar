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

sys.dont_write_bytecode = True     # the starter refetches a gentar that a file was added to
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
    return set(re.findall(r"[\w-]*[^\W_][\w-]*", re.sub(r"^(?:[^\W\d_]| )+: ", "", item)))


def strings(value):
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return [s for v in value for s in strings(v)]
    return [value] if isinstance(value, str) else []


def mentioned(doc):
    """The words in what a suite does and asserts; not in its name or comments."""
    text = "\n".join(strings({k: v for k, v in doc.items() if k != "scenario"}))
    return set(re.findall(r"[\w-]+", text))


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


def before_or_none(read, what):
    """A file as it was before this branch, or None when it cannot be read
    there. The branch may be the one that repairs it: said, and gone on."""
    try:
        return read()
    except Refuse as exc:
        print(f"surface: before this branch, {exc}: so {what}")
        return None


def suites_at(rev):
    names = _git(REPO, "ls-tree", "-z", "--name-only", rev, "gentar/scenarios/").split("\0")
    docs = {n.rsplit("/", 1)[-1][:-5]: before_or_none(lambda n=n: parsed(_git(REPO, "show", f"{rev}:{n}"), n),
                                                      "its assertions are not compared")
            for n in names if n.endswith(".toml")}
    return {n: doc for n, doc in docs.items() if doc is not None}


def reasons(old, names):
    """{suite or item: its Gentar-Reason line on this branch, without the label}.
    An item can start with a suite's name ("notes: count" and "notes"): a line
    is about the longest name it starts with, and about no other."""
    body = _git(REPO, "log", "--format=%B", f"{old}..HEAD")
    out = {}
    for line in re.findall(rf"(?m)^{REASON}:[ \t]*(\S.*)$", body):
        name = max((n for n in names if line.startswith(f"{n}:")), key=len, default=None)
        if name and line[len(name) + 1:].strip():
            out.setdefault(name, line)
    return out


def assertions(doc):
    """Each assertion of a suite, as something two suites can be compared by."""
    verify = doc.get("verify")
    out = []
    for kind, v in (verify.items() if isinstance(verify, dict) else ()):
        out += [(kind, json.dumps(x, sort_keys=True, default=repr)) for x in (v if isinstance(v, list) else [v])]
    return out


def here(doc):
    """Whether a dry-run checks the assertions of a suite: not one that needs a
    bench, a credential or a judge, or a turn only the real driver can take."""
    scenario, driver = doc.get("scenario") or {}, doc.get("driver") or {}
    return not (scenario.get("bench_only") or scenario.get("credentials") or driver.get("goal")
                or any("judge" in t or t.get("type") in ("pick", "key", "abort") for t in driver.get("turns", [])))


def bench_bound(old_suites, new_suites):
    """How many assertions a dry-run could check before, that now only the arena
    can. Still there, so no failure; said, because the check stops proving them."""
    def count(suites, here_only):
        return Counter(a for doc in suites.values() for a in assertions(doc)
                       if not here_only or here(doc))
    return ((count(old_suites, True) - count(new_suites, True)) & count(new_suites, False)).total()


def gone(old_suites, new_suites, why):
    """Assertions of the old suites that no suite holds any more. One that moved
    to another suite is still there."""
    was = {n: Counter(assertions(doc)) for n, doc in old_suites.items()}
    now = {n: Counter(assertions(doc)) for n, doc in new_suites.items()}
    # What a suite still holds is its own; only what a suite gained can have come from another.
    left = Counter()
    for name, held in now.items():
        left += held - was.get(name, Counter())
    out = []
    for name in sorted(was):
        missing = was[name] - now.get(name, Counter())
        moved = missing & left
        left -= moved
        lost = (missing - moved).total()
        if lost and name in why:
            print(f"surface: {lost} assertion(s) changed or removed, with the reason  {why[name]}")
        elif lost:
            out.append(f"{name}: {lost} assertion(s) changed or removed without a reason. If the behaviour "
                       f"was meant to change, say so in a commit message:  {REASON}: {name}: <why>")
    return out


def failed(doc, said):
    """The words of each part of a suite that failed in a dry run, read from
    the lines under its verdict."""
    driver, verify = doc.get("driver", {}), doc.get("verify", {})
    turns = driver.get("turns", [])
    out = []
    # A turn that only the arena can take has another line ("turn 0: ..."): nothing failed there.
    for kind, n in re.findall(r"(?m)^  (step|verify|file|turn) (\d+) ", said):
        n = int(n)
        parts = {"step": doc.get("oracle", {}).get("steps", []), "verify": verify.get("commands", []),
                 "file": verify.get("files", []), "turn": turns}[kind]
        part = parts[n:n + 1]
        if kind == "turn":                # it waits for what the program does with the input before it
            part = [driver.get("command", ""), *(t.get("send", "") for t in turns[max(n - 1, 0):n]), *part]
        out.append(mentioned({"part": part}))
    return out


def on_old_code(old, command, names):
    """What today's command lists on the code before this branch, {suite: (its
    dry-run verdict there, the lines under it)}, and {suite: why its dry-run
    stopped before a verdict}. Today's gentar/ directory, everything else as it
    was."""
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
        verdicts, stopped = {}, {}
        for n in names:                   # each alone: one that stops takes no other with it
            r = subprocess.run([sys.executable, str(Path(__file__).with_name("dryrun.py")),
                                f"gentar/scenarios/{n}.toml"],
                               cwd=tree, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
            cut = re.split(rf"(?m)^{re.escape(n)}\.toml: (.*)$", r.stdout, maxsplit=1)
            if len(cut) == 3:
                verdicts[n] = cut[1], cut[2]
            else:
                stopped[n] = (r.stderr.strip() or "it said nothing").splitlines()[-1].strip()[:200]
        return there, verdicts, stopped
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
            elif not words(i):
                problems.append(f"{i!r} has no letter or digit, so no suite can be seen to mention it: "
                                "print it with a name")
            elif lost := sorted(words(i) - mentioned(docs[n])):
                problems.append(f"{i!r} names the suite {n!r}, which never mentions {', '.join(lost)}")

    old = base()
    if old:
        before = at(old, "surface.toml")
        now_pin = parsed((HERE / "engine.toml").read_text() if (HERE / "engine.toml").exists() else "", "engine.toml")
        was_pin = before_or_none(lambda: parsed(at(old, "engine.toml") or "", "engine.toml"),
                                 "the scenario format is taken as unchanged")
        now_format = now_pin.get("format", 1)
        was_format = now_format if was_pin is None else was_pin.get("format", 1)
        were = suites_at(old)
        why = reasons(old, {*docs, *were, *items})
        if now_format <= was_format:          # taking the line out is not a migration
            problems += gone(were, docs, why)
            if n := bench_bound(were, docs):
                print(f"surface: {n} assertion(s) that were checked here now need a bench or a credential")
        else:
            print("surface: the scenario format changed on this branch, so its assertions are not compared")
        # An item in no list before is new code. Without a list before, nobody knows.
        known = before_or_none(lambda: load(before), "which items are new is not known, and none is tried on "
                               "the old code") if before is not None else None
        new = {i: n for i, n in cfg["suites"].items() if known and i in items
               and i not in known["suites"] and i not in known["no_suite"]}
        there, verdicts, stopped = (on_old_code(old, cfg["command"], sorted({n for v in new.values() for n in v if n in docs}))
                                    if new else (set(), {}, {}))
        for i in sorted(known["suites"] if known else ()):
            if i not in cfg["suites"]:
                print(f"surface: {i!r} had a suite and now has none: "
                      + (f"reason {cfg['no_suite'][i]!r}" if i in cfg["no_suite"] else "no longer listed"))
        for i, names in sorted(new.items()):
            said = {n: verdicts.get(n, ("no verdict", ""))[0] for n in names if n in docs}
            proven = any(words(i) <= part for n in said if n in verdicts for part in failed(docs[n], verdicts[n][1]))
            if i in there:
                # A list that got finer, or one that does not come from the code (kept by hand in
                # gentar/, or asked of an installed copy). From here they look the same.
                print(f"surface: {i!r} is not in the list before this branch, and the command prints it on that "
                      "code too: taken for an old item, so its suite was not tried there")
                continue
            if proven or not said:
                continue
            if i in why:
                print(f"surface: {i!r} is new and not shown to be proven, with the reason  {why[i]}")
                continue
            if silent := [n for n in said if n not in verdicts]:
                problems.append(f"{i!r} is new, and the dry-run of {', '.join(silent)} stopped on the code from "
                                f"before it without a verdict ({stopped[silent[0]]}), so nothing shows that the suite can "
                                "fail. gentar/hooks.py of this branch runs there: let it do without what is new; "
                                f"or say why in a commit message:  {REASON}: {i}: <why>")
                continue
            other = [n for n, v in said.items() if v.endswith(" FAILURES") or v.startswith("FAILURE ")]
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
        print(f"surface: problem: {p}", file=sys.stderr)      # the update compares these lines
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
        print(f"surface: refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
