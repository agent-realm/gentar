# Guide: Move to a newer gentar

**You want:** the current gentar in a repository that already uses it, with
your scenarios left as they are.

You find out by running your checks: `gentar/run.sh --check` (every pull
request runs it) says "gentar v0.13.0 is out; this repository pins v0.12.1".
It is a notice and never fails anything.

## 1. See the change

```bash
gentar/run.sh --update             # to the newest release
gentar/run.sh --update v0.13.0     # or to a tag, branch or commit you name
```

Nothing is written. It prints the files that change, each suite's assertion
count and dry-run verdict before and after, the release notes to read, and
your own files that still name the old version. It dry-runs every suite
twice; `--no-check` skips that.

**Pinned to 0.12.1 or older?** Your `run.sh` has no `--update` yet. Run the
same program from a checkout of gentar:

```bash
bin/update-subject --repo ../my-repo
```

## 2. Put it on a branch

```bash
gentar/run.sh --update --write     # one commit on gentar/update-<ref>
```

Your checked-out files are not touched, and an update stopped halfway leaves
no branch. Push the branch, run your suites on the bench, and merge it as a
pull request of its own.

## What it changes

| Files | What happens |
|---|---|
| `engine.toml` | names the new release, its commit and the scenario format |
| the kit: `run.sh`, `release-gate.sh`, `mirror.sh`, the workflow | replaced with the new release's copies; an optional one you left out stays out |
| `scenarios/`, `policy.toml`, `hooks.py` | untouched, unless the scenario format changed |
| `gentar/README.md` and everything else | untouched |

**When the scenario format changed**, the update migrates your files. Comments
stay. A migration that changes what a file says, an assertion included, must
declare it, and the update prints every such change; an undeclared one is
refused. What it cannot decide is listed for you. The
number is `format` in `gentar/engine.toml`; a repository without that file is
at format 1. A run with a gentar that reads another format is refused, and says
which side is behind.

## Leaving the copied layout (format 1 to 2)

Up to 0.12.1 a repository held copies of gentar's programs. Since format 2 it
holds a short starter, and `gentar/engine.toml` says which gentar to fetch.
The first update past 0.12.1 makes the move:

- `gentar/dryrun.py` and `gentar/plan.py` are removed. Use
  `gentar/run.sh --dryrun` and `gentar/run.sh --plan`. The update lists every
  line in your repository that still names the old files; it does not edit them.
- `gentar/release-gate.sh` and `gentar/mirror.sh` keep their names and
  arguments.
- An edited `run.sh` listed in `[check] allow_drift` is refused, because it has
  to become the starter. An edited `dryrun.py` or `plan.py` stays, and is said
  to be unused.
- An edited workflow stays too. Change its `python3 gentar/plan.py plan` step to
  `gentar/run.sh --plan` yourself, or the plan job fails.
- Your scenarios are not changed. If one asserts that a removed file exists, it
  fails after the move and the update stops, naming the suite. Decide what it
  should assert now, on the branch `--write --no-check` gives you.

Every job that calls `gentar/run.sh` or `gentar/release-gate.sh` now needs to
reach gentar's repository, the plan and release jobs included.

## When it refuses

| It says | Do |
|---|---|
| a gentar file was changed in this repository | put the pinned copy back and move the change to `hooks.py` or `policy.toml`, or name the file in `[check] allow_drift` to keep yours |
| the updated tree does not pass its checks | read the suites it names. One that passed and is now `UNVERIFIED` counts: it no longer proves anything here. So does a red one with more failures than before; if your suites depend on timing, run it again first. `--write --no-check` gives you the branch to fix them on |
| gentar is older than the one this repository has | pass `--back` if you mean it |
| `<ref>` is now commit ..., and engine.toml pins ... | the release tag was moved. Find out why before you change the pin |
| `<ref>` is from before the update command | to go back that far, revert the commit that made the move |
| branch already exists | delete it, or pass `--branch <name>` |

Exit codes: `0` done or nothing to do, `1` the updated tree does not pass,
`2` refused.

## What it does not cover

- It proves the update with the dry-run. Suites that only a bench can run are
  proven by your next bench run.
- An arena mirror repository holds a few gentar files of its own. The update
  names the ones that changed; copy those there by hand.
- An update to a branch pins the commit it names today, not the branch.
