# gentar — the entry for agents

Three jobs start here:

- **Adapting gentar into a repo** (installing it): the procedure below,
  from [*gentar is not installed*](#gentar-is-not-installed-it-is-adapted)
  onwards.
- **Deploying an arena** (a bench host, a runner, telemetry, a judge): see
  [*Deploying an arena*](#deploying-an-arena).
- **Releasing gentar itself:** see [*Before any release*](#before-any-release).

## Adapting gentar into a repo

You are reading this because someone told you to adapt, adopt or install
gentar into a repository. This file is the procedure. The human-facing
walkthrough is [`subject-template/README.md`](subject-template/README.md);
the contract is [`docs/subject-integration.md`](docs/subject-integration.md).
Read this first, because the most important fact is the one easiest to get
wrong.

## gentar is not installed. It is adapted.

**It does not get vendored into the target repo.** No copy of this engine,
no submodule, no `pip install`. The target repo becomes a **subject**: it
grows a `gentar/` directory holding *its own* test scenarios, and the engine
stays external, cloned at run time and pinned to a release tag.

If you find yourself copying `coordinator/`, `docker-compose.yml` or
`bin/arena` into the target, stop — that is the retired per-repo-sandbox
pattern, and it is wrong here.

What you copy is a starter, one directory of it: `subject-template/gentar/` (plus
optionally `subject-template/.github/workflows/gentar-arena.yml`, or for a
PUBLIC repo its variant in `subject-template/mirror/public/`, with
`subject-template/mirror/arena/` going into the private mirror).

```
target-repo/
  gentar/
    scenarios/*.toml   ← the repo's own suites; you write these
    engine.toml        ← which gentar: release tag, commit, scenario format
    run.sh             ← the starter: fetches that gentar and runs it
    policy.toml, hooks.py   ← which suites run when; local dry-run hooks
    README.md
  .github/workflows/gentar-arena.yml   ← optional, own-arena mode
```

## What a subject is for

A scenario states **install decisions and reality assertions**, never
scripts. The arena mints a disposable machine, does what the scenario says,
then asks the machine what is true — files, exit codes, processes, SQL rows,
spans. Never what the software or an agent *claims*.

The exit code is the verdict: `0` pass, `1` fail, `2` usage/config refusal,
and a refusal always happens before a bench is created. `3` is an arena
fault: the arena broke three times and the subject was not judged. Never
repair the subject for a `3`; run it again.

## The seven decisions

Adaptation is decisions, not a copy. Ask the pilot about anything you cannot
determine by reading the repo; do not guess and do not silently default.

| # | Decision | How to answer it |
|---|---|---|
| 1 | **Subject name** | The repo's name — **not** necessarily its directory: in a git worktree the directory is named after the branch. Write it as `subject = "…"` in every scenario; `run.sh` reads it from there and refuses `REPLACE-ME`, a bad name, or scenarios that disagree. Safe to infer; state what you chose. |
| 2 | **Trigger mode** | **Own arena**: the repo runs the stack itself, and needs a self-hosted runner with Docker and reach to a bench-host. The former **central dispatch** to `agent-realm/gentar` is retired (2026-10-12): gentar's public workflow has no bench job any more, so own arena is the only mode. **If own arena and the repo is PUBLIC, say this before copying the workflow:** its runner is self-hosted and persistent, and a pull request runs the PR's code on it. The kit's workflow runs only same-repository PRs, but a fork can add its own workflow aimed at that runner — so a public repo needs "Require approval for all external contributors" set, or no PR trigger at all. Let the pilot choose; do not recommend the trigger without the risk. **The kit's answer for a public repo is the arena mirror** ([`subject-template/mirror/`](subject-template/mirror/README.md)): no self-hosted runner on the public repo at all, phase 2 in a private mirror that pulls it, `arena/phase2` commit status back. |
| 3 | **Bench tier** | `sbx` microVM is the default and the only tier supported for 1.0. `tart` (macOS), `osb` and `daytona` are experimental, each with a known defect ([`docs/guides/bench-tiers.md`](docs/guides/bench-tiers.md)). Choose one only if the pilot asks for it after hearing that defect. |
| 4 | **What the first suite asserts** | **This is the work.** Read the repo: its README's install instructions, its entry points, what it puts on disk. Propose concrete assertions — a binary that answers `--version`, a config file that appears, a service that responds — and confirm them with the pilot before writing. |
| 5 | **Run policy** | Which suites run when, written once to `gentar/policy.toml` and then automated. The kit's shape: **phase 1** on every PR and default-branch push (bench-free checks on a GitHub-hosted runner, plus a floor of cheap suites on the bench for pushes), **phase 2** — the full regression — only on dispatch, the `arena` tag or a `v*-rc*` tag, and a release gated on a green phase 2 of its commit (`gentar/release-gate.sh` as the first job of the release workflow). Ask two things: **which suites form the floor**, and **whether a PR may run suites on the bench** (`[phase1] bench = "declared"`). The second puts PR code on the self-hosted runner — on a PUBLIC repo that is the pilot's security call; the kit's default is `"off"`. If the dry-run's `prepare()` needs a toolchain, declare it (`[phase1] setup = { go = "1.21" }`); to also run the checks on macOS userland, `[phase1] os = ["ubuntu-latest", "macos-latest"]`. A suite whose bench template supplies a tool the host lacks goes in `hooks.py`'s `TEMPLATES` — never stub the tool to make a dry-run pass. Show the pilot `gentar/run.sh --plan` for a PR, a main push and a release tag before committing. |
| 6 | **Telemetry destination** | Where the arena sends every run's spans, besides its own ClickHouse (which dies with the stack): an OTLP/HTTP collector such as the organisation's ClickStack. Two settings, both or neither — `GENTAR_OTLP_EXPORT` (the collector's base URL, e.g. `http://collector.example.internal:4318`) and `GENTAR_OTLP_KEY` (its ingestion key, sent as the `authorization` header). Ask the pilot for the destination and for the key's **reference**; never ask for, paste or write the key itself. In CI both are repository **secrets**, set by whoever operates the collector; locally, lend the key per run (`with-secret GENTAR_OTLP_KEY=<ref> -- gentar/run.sh …`). Unset is a valid answer: nothing leaves the arena. One set without the other is refused (exit 2). What leaves is scrubbed exactly as the reports are — bench-host settings and declared credentials in every encoding, transcripts only by length, the agent as numbers — and a failed export never changes a verdict. |
| 7 | **Semantic suites** | Optional, and only when a regex would be brittle, e.g. a confirmation the subject rewords between releases. A judged `expect` or a goal pilot (README, *Semantic turns*, *Goal pilots*) sends the current screen, scrubbed, to TypeSafe. That is allowed **only** for a scenario declared `data = "synthetic"`: invented projects, fake accounts, no real credentials or personal data on screen. Ask the pilot before declaring it; a scenario that touches real accounts cannot have judged turns. Each judged turn needs 3+ yes and 3+ no fixture screens under `gentar/judge-fixtures/<scenario>/<turn>/`, and a goal pilot 3+ screens under `.../goal/<expected action>/` covering 2+ actions including `done`, measured with the engine's `bin/judge-eval`. Judged suites run in phase 2 only. The key (`TYPESAFE_API_KEY`) is a repository **secret** and a `with-secret` reference locally, never forwarded to a bench. Unset is a valid answer: judged suites are then skipped by name. |

**If a suite needs credentials, get the grouping right** — it is the
mistake the first real adopter's agent made while following this file.
`credentials` lists **alternatives**; a provider that is a *pair* is a nested
list:

```toml
credentials = ["ANTHROPIC_API_KEY",                            # this alone, OR
               ["ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"]] # both of these
```

`["ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"]` flat parses fine and reads
like a pair, but means *either one*: the token wins alone, the base URL is
dropped, and the agent in the bench reports "Invalid API key". The engine now
prints a warning naming a declared credential that was set and not forwarded
— if you see one, fix the grouping; do not work around it. Validating that a
scenario *parses* is not validating that it means what you intended.

Decision 4 is where you earn your keep. The template suite asserts a
throwaway `probe.txt` so it runs green on day one; leaving it that way ships
a subject that tests nothing. A suite that asserts what the repo actually
does on a fresh machine is the entire point.

## Procedure

1. **Check the prerequisites.** Docker on the machine that will run the
   arena, and a bench-host: any Linux box with `sbx` installed and logged in
   once. No bench-host means no runs — say so rather than writing files that
   cannot work.
2. **Copy the starter.** `subject-template/gentar/` → `<target>/gentar/`, and
   the workflow (for a PUBLIC repo with the arena mirror, its public
   variant). The scripts must stay executable (mode 755).
3. **Name the subject** (decision 1) in `gentar/scenarios/*.toml`.
4. **Stage the engine**: `gentar/run.sh --stage-engine`. Git only, no Docker.
   It clones this repo to `gentar/.arena` at the pinned tag and seeds
   `gentar/.arena/.env` from `.env.example`. Then fill in the pin's commit:
   `gentar/run.sh --check` prints the line for `gentar/engine.toml`.
5. **Point `.env` at a real bench-host.** The seeded values are
   placeholders (`bench.example.internal`). Two failure modes worth knowing
   apart: *unset* is refused with exit 2 before any bench exists; the
   *placeholder* is a non-empty value, so nothing refuses it and the run
   fails at ssh instead.
6. **Write the real suite** (decision 4), replacing `[oracle].steps` and the
   `[[verify.*]]` assertions.
7. **Dry-run**: `gentar/run.sh --dryrun` — replays steps and assertions locally in
   about a second, no bench. Expect `ALL PASS`, except for a suite with a
   `pick`, `key` or `abort` turn, a judged turn or a goal pilot: that one is
   `UNVERIFIED` (a nonzero exit, which `--check` accepts), because only the
   arena can drive it. Each suite gets its own fresh
   scratch home, and `prepare()` runs per suite — only for the suites with a
   step it stands in for (a `SKIP_STEP_SUBSTR` match; every suite when none
   is declared): put the subject's
   binaries in that home's `~/.local/bin`, and dryrun hides those names on
   the real `PATH` so a suite can never fall through to the pilot's own
   installed copy. Names a suite creates itself go in `HIDE_FROM_PATH`. Both
   hooks live in `gentar/hooks.py`, the subject's own file. It needs python 3.11+, or
   3.9/3.10 with `tomli`; if it says so, that is a missing parser on the
   host and not a problem with the suite — the arena runs 3.12 in a
   container regardless.
8. **Run for real**: `gentar/run.sh <suite>`. Exit code is the verdict; a
   report lands in `gentar/reports/`.
9. **Wire CI** (decision 2) and commit. Own arena needs three repo secrets:
   `BENCH_SSH_KEY`, `GENTAR_BENCH_HOST`, `GENTAR_BENCH_USER` (secrets, not
   variables: a public repo's logs are public). The engine ships no
   bench-host, so without them every suite fails; the workflow refuses up
   front instead. The exception is local bench mode, a runner on the bench
   host itself: `GENTAR_BENCH_HOST=local` as a repository variable, and none
   of the three. CI's own sweep is `gentar/run.sh --sweep` — every suite
   whose credentials are present, the rest skipped by name — and it tears
   down with `gentar/run.sh --down`. Write `gentar/policy.toml` (decision 5)
   and run `gentar/run.sh --check`: it is what every PR will run (including
   the docs check the template turns on, `[check] docs = true` — ask the
   pilot whether this repo follows the docs standard; if not, set it false
   and say so, never silently), and it
   fails on a kit file that differs from the pinned engine's copy — adapt
   through `hooks.py`, `policy.toml` and repository variables, never by
   editing kit files. **A local pass is not a CI pass**: the
   first push is the first time CI's environment has run it. Report CI's
   result, not your laptop's.

## Stop and ask, do not improvise

- No Docker, or no bench-host → stop. The adaptation cannot be finished.
- The engine repo is unreachable (it is private; a deploy key may be needed)
  → stop and ask how to authenticate. If a local checkout of the engine is
  already on the machine, `GENTAR_REPO_URL` can point at it — say that you
  did so, because a local path pins to whatever that checkout happens to be
  rather than to a release tag.
- You cannot tell what the repo installs or how → ask, rather than writing a
  suite that asserts nothing real.
- The pilot has not chosen where phase 2 runs → ask: this repo's own
  `arena` runner, or for a PUBLIC repo the arena mirror. They need
  different runners and different secrets.

## Never

- **Never vendor the engine** into the target repo.
- **Never write a credential value** into a scenario, a `.env` that gets
  committed, or a report. Scenarios declare credential *names*; the values
  live in the environment and reach only the bench.
- **Never claim a suite passed without running it.** The engine exists
  because self-reported success is not evidence — do not reintroduce that at
  the adoption layer.
- **Never report the adaptation as "done" without a green run you saw.**
  Write real assertions and the scaffold is *written*, not *working*: an
  assertion nobody executed is a guess with better formatting. Until a run
  has exited 0, say **scaffolded** and name what is left — a bench-host, the
  pilot's confirmation, a first run. If the suite still asserts the
  template's `probe.txt`, say that too: it tests nothing while looking
  green.

## When the repo's code changes

Adoption is a process, not a one-time copy. A change to what the repo *does*
means its scenarios change in the same PR, because a scenario asserts
reality and stale reality fails honestly. A change to the *engine* is a
deliberate bump: `gentar/run.sh --update` shows it, `--update --write` puts
it in one commit on a new branch, and a changed scenario format is migrated
([guide](docs/guides/update-an-adoption.md); from 0.12.1 or older also
[format 1 to 2](docs/guides/format-1-to-2.md)). Run the suites, and merge the
bump on its own. Never copy kit files by hand, and never edit one.

## Running only what a change needs

You do **not** re-adapt to test a feature or a bugfix. Adaptation happens
once; which suites run is a per-run decision, and there are four ways to make
it — none of them touching `gentar/`:

| Want | Do |
|---|---|
| one suite, locally | `gentar/run.sh auth-flow` |
| several | `gentar/run.sh auth-flow config-migration` |
| one suite in CI, on any commit | push a tag `arena-auth-flow` |
| narrow a pull request | a `gentar: auth-flow` line in the PR body |

The last one works when the run policy lets a PR use the bench
(`[phase1] bench = "declared"`); it also runs the policy's floor, so a narrow
pick cannot cost the cheap guard rails. The full regression is phase 2:
dispatch, the `arena` tag or a release candidate — and a release is gated
on it. `gentar/run.sh --plan` answers "what would this event run?" without
running anything.

When a pilot asks to "run the arena for just this PR", that is the answer —
not a re-adaptation, and not a change to the arena, which is rebuilt from
scratch every run either way. If the change adds behaviour no suite asserts,
the honest move is to say so and propose a suite, not to narrow around it.

## Reviewing an adaptation

If the repo is already a subject and you are asked to check, refresh or
re-adapt it, that is this — not a re-copy of the kit, and not anything to do
with the arena. **The arena cannot go stale**: it is rebuilt from scratch on
every run, every container is `--rm`, and benches are disposable. What goes
stale is the *adaptation* — the suites versus what the repo now does.

A repo with `gentar/surface.toml` has the drift gate on
([guide](docs/guides/drift-gate.md)): `--check` fails on a new item with no
suite. Write the suite, or put a true reason in the file. Never write a reason
to get past it.

Start with `gentar/run.sh --review` (`--since <ref>` to diff from a release
or from the last time you reviewed). It needs no engine, no Docker and no
bench. It prints what the repo ships that no suite mentions, then a
deterministic diff since the ref: changed paths, executables added, removed
or changed, which suites mention a changed path, and which changed paths no
suite mentions. See
[`docs/guides/review-an-adaptation.md`](docs/guides/review-an-adaptation.md).

Then do the part it deliberately does not:

1. **Read** the repo's README and docs for what changed, the diff it names,
   and each changed executable's `--help` (its own `--help` is not diffed:
   that means running the binaries, which belongs on a bench).
2. **Decide per gap.** A gap is a question, not a defect: a new internal
   helper may deserve nothing, while a new install step or user-facing
   command probably deserves a suite. Each suite that mentions a changed
   path needs re-reading, because its assertions may now be too weak.
3. **Propose** specific assertions, in the shape of decision 4, and a
   semantic suite (decision 7) only where a regex would be brittle.
   Confirm them with the pilot before writing.

Two honesty rules carry over. The review reads committed history, not the
working tree, and it does not run anything: say so rather than implying it
was exhaustive. And adding a suite is not the same as running one: until it
has exited 0, report it as written, not working.

## Deploying an arena

An arena needs somewhere to run benches, something to run it, and
optionally somewhere to send telemetry and a judge. The full how-to is
[`docs/guides/deploy-an-arena.md`](docs/guides/deploy-an-arena.md). As an
agent:

1. **Bench host:** any Linux box with `sbx` installed and logged in once.
   On Ubuntu 24.04, `bin/bench-host-provision` builds one with an isolated
   bench account and rootless Docker (the guide, section 1). Running it on
   a machine is a stop-and-ask, like registering a runner.
   Check its sandbox network policy and its stored secrets before the first
   run: the engine refuses an sbx host with stored secrets (exit 2). When the
   runner runs ON the bench host, prefer local bench mode
   (`GENTAR_BENCH_HOST=local`, a repository variable): no SSH account, no
   bench key and no bench secrets to create, so nothing to ask the pilot to
   grant beyond the runner itself.
2. **Runner (own-arena CI):** a self-hosted runner labelled `arena` on a
   host with Docker and reach to the bench host. If the organisation has no
   GitHub-hosted minutes or keeps CI in-house, ask which runner the
   bench-free jobs should use and set `GENTAR_CI_RUNNER` (a JSON runs-on
   value, never the `arena` label). On GitHub Free, an organisation
   variable reaches public repositories only: set it on each private
   repository, and confirm it took by the plan output's `runner=` line.
   Setting a variable on someone else's repository or organisation is a
   stop-and-ask. Give each subject its own compose ports
   (`GENTAR_CLICKHOUSE_HOST_PORT` / `GENTAR_OTLP_HOST_PORT` repo variables)
   when several share a host.
3. **Secrets, by reference only.** Pipe them: never print a value, never
   ask the pilot to paste one.
   - `BENCH_SSH_KEY`, `GENTAR_BENCH_HOST`, `GENTAR_BENCH_USER`, except in
     local bench mode, which needs none of them;
   - `GENTAR_CLONE_KEY` (a read-only deploy key) when the engine repo is
     private;
   - `GENTAR_OTLP_EXPORT` + `GENTAR_OTLP_KEY` for a telemetry destination;
   - `TYPESAFE_API_KEY` for judged suites.
4. **Stop and ask before** registering a runner on a repo you don't own,
   adding a deploy key, setting a secret on someone else's repo, or
   building a bench template on a shared host. A template save blocks
   every sandbox on that host, so a template build needs an announced
   window.

## Before any release

The docs standard (2026-09-26): **no release without it.** Before
asking for a tag, check all four, and fix what is missing first:

1. **A good README:** short and precise, saying **what** gentar is, **why**
   it exists and **how** it is used. The manual lives in
   [`docs/reference/`](docs/reference/), not the README.
2. **Docs with full tutorials** ([`docs/tutorials/`](docs/tutorials/)) and
   **guides for common operations** ([`docs/guides/`](docs/guides/)),
   current with this release's features.
3. **Examples from the smallest to the full-blown**
   ([`examples/`](examples/)), each with its own `README.md`. A new
   feature gets an example.
4. **An agent entry for installation and deployment:** this file.

The mechanical half is automated. `coordinator/tests/test_docs_standard.py`
fails when anything is missing or a relative link is broken, and adopters
get the same check from `plan.py lint` through `[check] docs = true` in
their `policy.toml`. Whether the content is *good* is for review, not the
lint.
