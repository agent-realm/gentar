# Guide: Move from scenario format 1 to 2

**You want:** a repository that holds copies of gentar's programs (gentar
0.12.1 or older) on the short starter (0.13.0 or newer).

**You need not.** The copies in your repository run the gentar release they
name, and a new release does not change that. Move when you want what the new
release has. From then on an update changes one file.

## What moves

| | Format 1 | Format 2 |
|---|---|---|
| gentar's programs | about 3,000 lines copied into `gentar/` | not in your repository: fetched once into `gentar/.engine/`, which git ignores |
| which gentar | `GENTAR_REF` in `gentar/run.sh` | `gentar/engine.toml`: release tag, its commit, format |
| dry-run, plan | `gentar/dryrun.py`, `gentar/plan.py` | `gentar/run.sh --dryrun`, `gentar/run.sh --plan` |
| `release-gate.sh`, `mirror.sh` | the program | a short file with the same name and arguments |
| `scenarios/`, `policy.toml`, `hooks.py` | yours | yours, unchanged |

## 1. Look

```bash
git clone https://github.com/agent-realm/gentar /tmp/gentar
/tmp/gentar/bin/update-subject --repo .
```

Nothing is written. It checks your repository as it is and as it would be,
and prints for each suite its assertion count and dry-run verdict before and
after. Every suite is dry-run twice, so a repository with many slow suites
needs minutes.

## 2. Make the branch

```bash
/tmp/gentar/bin/update-subject --repo . --write
```

One commit on `gentar/update-<release>`. Your checked-out files stay as they
are. It needs git's `user.name` and `user.email` to be set.

## 3. What is left for you, on that branch

- **Lines that name `gentar/dryrun.py` or `gentar/plan.py`.** The update
  lists each one and edits none.
- **A suite that asserts one of those files exists.** It fails after the move,
  and the update stops and names it. `--write --no-check` gives you the branch
  to decide on what it should assert now.
- **An edited workflow.** It stays yours: change its
  `python3 gentar/plan.py plan` step to `gentar/run.sh --plan`, or the plan
  job fails.
- **An edited `run.sh` listed in `[check] allow_drift`** is refused, because
  it has to become the starter. An edited `dryrun.py` or `plan.py` stays, and
  is said to be unused.
- **Network.** Every job that calls `gentar/run.sh` or
  `gentar/release-gate.sh` now has to reach gentar's repository, the plan and
  release jobs included.

Then `gentar/run.sh --check`, push the branch, run your suites on the bench,
and merge it as a pull request of its own.

## What the starter runs

- **Exactly the commit in `engine.toml`.** If the release tag names another
  commit, the fetch is refused (exit 2) and says both. An adoption without a
  `commit` line fails `--check`, which prints the line to add.
- **As it was fetched.** Before each use the copy is compared with its commit.
  A file changed or added there makes the starter say so and fetch it again.
- **Without network:** `--dryrun` and `--plan` work once gentar has been
  fetched. The first fetch, `--check` and `--update` need the network and stop
  with exit 2 without it. `--check` needed it in format 1 too.

## Going back

Revert the commit that made the move. `--update` cannot go back past it.
