# <REPO> × gentar (own arena)

This repo carries its own [gentar](https://github.com/agent-realm/gentar)
arena: scenarios live here, run here, and every run writes a report you
can hand to an agent to fix what failed.

## What this directory declares

| Declaration | Where | This repo's value |
|---|---|---|
| subject name | `subject = "…"` in every scenario TOML — `run.sh` reads it from there and refuses scenarios that disagree | `<REPO>` |
| suites | `scenarios/*.toml` — decisions + reality assertions | see below |
| credentials | `credentials = [names]` per suite — entries are ALTERNATIVES, a list entry is an all-of group (`["KEY", ["TOKEN","BASE_URL"]]` = the key alone, or the token and its endpoint together). None present refuses (exit 2) before a bench exists | per suite |
| trigger | `.github/workflows/gentar-arena.yml` (the central arena's dispatch job is retired, 2026-10-12) | the kit's, unedited |
| run policy | `policy.toml` — which suites run when (see "Run policy") | see file |
| dry-run hooks | `hooks.py` — `prepare()`, `HIDE_FROM_PATH`, `SKIP_STEP_SUBSTR` | see file |
| engine pin | `engine.toml` — a release tag and its commit; moved by `gentar/run.sh --update` | see file |

## Quickstart (local)

Prereqs: Docker, and network reach to a **bench-host** you provide: any
Linux machine with [`sbx`](https://docs.docker.com/ai/sandboxes/)
installed and logged in once, reachable over SSH. Or this machine itself,
in local bench mode: `GENTAR_BENCH_HOST=local`, no user and no key.

```bash
gentar/run.sh --stage-engine   # clone the pinned engine; no Docker, no bench
gentar/run.sh --dryrun               # replay every suite locally (~1s)
gentar/run.sh first-suite      # the real thing
ls gentar/reports/             # report-<run_id>.md per run
```

`--stage-engine` also seeds `gentar/.arena/.env` from the engine's
`.env.example`, whose values are **placeholders**. Set
`GENTAR_BENCH_HOST` and `GENTAR_BENCH_USER` there to your own machine,
and `GENTAR_BENCH_KEY_FILE` (there or in the shell) to the key that
reaches it. gentar ships no bench-host: left unset the coordinator
refuses with exit 2 before any bench exists, and left as the shipped
placeholder the run fails at ssh with `Could not resolve hostname
bench.example.internal`.

Exit code is the verdict: `0` pass · `1` fail · `2` usage/config
refusal · `3` arena fault, which says nothing about this repo: run it again.

Two arenas on one Docker host collide on the published ClickHouse and
OTLP ports. Move yours without editing anything — the engine's compose
file reads both as env knobs:

```bash
GENTAR_CLICKHOUSE_HOST_PORT=8124 GENTAR_OTLP_HOST_PORT=14320 \
  gentar/run.sh first-suite
```

A run leaves no containers or volumes behind, guaranteed twice over.
(Plain `docker compose run --rm` would not: `--rm` removes only the
coordinator, while `clickhouse` and `otelcol` come up via `depends_on` as
ordinary `up` containers and `clickhouse` owns a named volume.)

- **Every container is `--rm`.** The compose spec has no per-service
  auto-remove key and `compose up` has no `--rm`, so the runner starts
  each arena service as a one-off `compose run -d --rm` — the only way to
  get daemon-level `AutoRemove`. A stopped container is then removed by
  the Docker daemon itself, whatever stopped it: ctrl-c, `SIGKILL`, OOM,
  or the runner dying before its trap can fire.
- **A trap tears the project down anyway** — pass, fail, refusal and
  ctrl-c alike — covering the network and anything else left over.

Check residue by this project's own label, never global counts (another
arena may share the host):

```bash
docker ps -a --filter label=com.docker.compose.project=arena-<REPO>
```

To keep a stack up and inspect ClickHouse, set `GENTAR_KEEP_ARENA=1`; you
then own the teardown: `gentar/run.sh --down`. (Not a bare `docker compose
down`, which refuses the network with "Resource is still in use", because
it does not stop one-off containers.)

### Watching a run

**Every run leaves a dashboard.** Before the arena is torn down, `run.sh`
renders `gentar/reports/dashboard.html` from that run's own ClickHouse: a
verdict per suite, and every step with its duration, status and output. It
is one self-contained file — download the `arena-reports` artifact from the
Actions run and open it, no server. A render that fails is said and
skipped; it never changes the verdict or the reports.

It is built to be safe as a PUBLIC repository's artifact (anyone logged in
to GitHub can download those, and GitHub masks secrets in logs, not in
artifacts): the values of the bench-host settings and of every credential
your suites declare are replaced by `«redacted:NAME»` in the dashboard and
the reports, and an agent's screen transcript appears on the dashboard only
as its length (it stays in the run report, for the fix loop). A dashboard
that cannot be redacted is not published.

**Sending telemetry to a collector.** To have every run land in your
organisation's ClickStack (or any OTLP/HTTP collector), set two repository
**secrets** — whoever operates the collector gives you both:
`GENTAR_OTLP_EXPORT` (its base URL, e.g. `http://collector.example.internal:4318`) and
`GENTAR_OTLP_KEY` (its ingestion key). Each run is then one trace, rooted at
the scenario, with every step and the agent's session → turns → tool calls
as child spans, and the run's CI identity on the resource. It is scrubbed
exactly as the dashboard is — nothing a report would hide leaves — and a
collector that is down never changes a verdict. Locally, lend the key for
one run instead of writing it anywhere:

```bash
GENTAR_OTLP_EXPORT=http://collector.example.internal:4318 \
  with-secret GENTAR_OTLP_KEY=<key-reference> -- gentar/run.sh first-suite
```

Both or neither: one without the other is refused (exit 2) before any
bench exists.

To watch a run live instead, keep the stack up with `GENTAR_KEEP_ARENA=1` and,
from a second shell (use your own port if you moved it):

```bash
GENTAR_CLICKHOUSE_HOST_PORT=8123 python3 gentar/.arena/dashboard/generate.py \
  --watch --out gentar/reports/dashboard.html          # regenerates every 5s
```

Until the first suite creates its tables it says it is waiting — not an
error. The ClickHouse goes with the arena, so after `--down` only the
rendered file is left.

## Semantic suites (optional)

A judged `expect` asks TypeSafe a yes/no question about the screen instead
of matching a regex. See the engine README, *Semantic turns*. Three rules
the kit enforces:

- the scenario declares `[scenario] data = "synthetic"`, and the engine
  refuses the run otherwise;
- each judged turn has 3+ yes and 3+ no screens under
  `gentar/judge-fixtures/<scenario>/<turn>/{yes,no}/`.
  `with-secret TYPESAFE_API_KEY=<ref> -- python3 gentar/.arena/bin/judge-eval gentar/scenarios gentar/judge-fixtures`
  measures them (python 3.11+);
- judged suites run in phase 2 only, and `plan.py` drops them from any
  phase-1 pick.

The key is the repository secret `TYPESAFE_API_KEY`. Without it, `--sweep`
skips judged suites by name.

## The docs standard (`[check] docs`)

The template's `policy.toml` turns on a docs check that `run.sh --check`
(so every PR's phase 1) enforces. It checks the **mechanical** half of a
simple standard for this repo, not its quality:

1. `README.md`, short (at most 150 lines): what it is, why it exists, how
   it is used;
2. `docs/tutorials/` and `docs/guides/`, not empty;
3. `examples/`, each subdirectory with its own `README.md`;
4. `AGENTS.md`, the entry for agents installing or deploying it;

and every relative link in those files resolving. Whether the content is
good is for review. If this repo doesn't follow the standard, set
`docs = false` under `[check]`, and say so in the adoption.

## When this repo's code changes

The suites here assert what is true of this repo, so the two move
together.

- **Code changed, behaviour did not** — nothing to do. Phase 1 checks
  the PR before it lands (the run policy below); the pass is the
  evidence.
- **Behaviour changed** — the scenarios change in the **same pull
  request**. A scenario asserts reality; stale reality fails honestly,
  and that failure is the suite working. New behaviour is usually a new
  suite: dry-run it, run it once for real, ship it with the feature.
  Splitting the code change and the scenario change across two PRs
  leaves main red in between, and a red main teaches people to ignore
  the arena.
- **The engine changed** — nothing happens until someone bumps the pin:
  `gentar/run.sh --update` shows what a newer engine changes, and
  `--update --write` puts it in one commit on a new branch (the pin is
  `engine.toml`). `--check` says when a newer release is out. That is a deliberate
  change: update, run every suite, merge it on its own.
- **The repo grew behaviour nothing asserts** — the case with no
  failure. Existing suites still pass, the board stays green, and
  coverage decays quietly. Nothing catches this by running; someone has
  to look.

```bash
gentar/run.sh --review                  # no engine, no Docker, no bench
gentar/run.sh --review --since v1.4.0   # diff from a ref of your choosing
gentar/run.sh --surface                 # items with no suite, once surface.toml lists them
```

It lists what the repo ships that no suite mentions, then a
deterministic diff since the scenarios last changed (or since the ref):
changed paths, executables added, removed or changed, the suites that
mention a changed path, and the changed paths no suite mentions. It
**reports and stops** — never fails, never writes. A gap is a question,
not a defect: some of those should have a suite and some never will, and
deciding which needs someone who has read the repo. Worth running when a
feature lands, or periodically.

What it does not see, stated so you do not trust it too far: uncommitted
work (it reads git objects at the ref and HEAD), and `--help` output
(that needs the binaries run, which belongs on a bench). A shallow CI
checkout has no history to diff: use `fetch-depth: 0`.

## Run policy — which suites run when

Decided once, in `gentar/policy.toml`, and carried out by the workflow
without further thought. gentar's `plan.py` is its only reader; the
workflow's first job asks it what this event should run.

| Event | Runs |
|---|---|
| pull request | **phase 1**: bench-free checks on GitHub-hosted runners — `ubuntu-latest`, plus `macos-latest` if `[phase1] os` lists it — or on the self-hosted runner `GENTAR_CI_RUNNER` names (below; with it set, **only same-repository PRs** get checks, and a fork's PR gets none: an all-skipped run is not a passed phase 1) (`gentar/run.sh --check`: dry-run of every suite, adaptation lint, kit drift). With `[phase1] bench = "declared"`, a same-repo PR also runs the floor plus the suites its body names, on the bench |
| push to the default branch | **phase 1**: the checks, plus `[phase1] floor` on the bench |
| dispatch (no suites; on any ref, a release tag included: a drift run), the `arena` tag, a `v*-rc*` tag | **phase 2**: the full regression — every suite this environment can run — as the job `arena / phase2` (each trigger opts in via `[phase2] on`) |
| `arena-<suite>` tag, or a dispatch naming suites | exactly those suites (`arena / targeted`; never counts as phase 2) |
| `v*` tag pushed | nothing — a release is **gated** on a green phase 2 of its commit (below), not tested after it |

A fork's pull request never reaches the self-hosted runner, whatever the
policy says: the bench job checks that from GitHub's own context. With
`GENTAR_CI_RUNNER` set, a fork's PR skips even `plan` and the checks, so
its run shows every job skipped: that is "not checked", never "passed". Try any
event locally:

```bash
GITHUB_EVENT_NAME=push GITHUB_REF=refs/tags/v1.2.0-rc1 gentar/run.sh --plan
```

**Narrowing a PR** (`bench = "declared"` only): one line in the PR body,

```
gentar: auth-flow config-migration
```

Those suites run, plus the floor. Declared, not inferred — a rule that
reads the diff fails by silently *excluding* the suite that mattered. A
suite name is letters, digits, dot, dash, underscore; anything else is
refused with exit 2 before a bench is spent, since a PR body is text a
stranger can write. A suite *is* its file name: `scenarios/auth-flow.toml`
is `auth-flow`, and a `[scenario] name` that says otherwise is refused
(exit 2), because the kit selects, sweeps and guards suites by file name.
Set the **floor** to the cheap deterministic suites:
they run whatever a PR declares, so a narrow pick never costs the guard
rails.

**Suites that need their bench template's tools.** A dry-run runs on the
host, so a suite whose `template` bakes in a tool the host lacks (a CLI from
a private repo, say) cannot pass it. Declare the template in `hooks.py`'s
`TEMPLATES` with a stager that installs the REAL tool when it can: staged,
the suite runs; not staged, it reports `UNVERIFIED (template …)` — named,
never green by stub, never red by harness; a stager that raises is a
failure. Undeclared templates run as before.

**Suites only a bench can prove.** A suite that deploys a service through
the bench's Docker (a database, say) cannot be dry-run on the host. Say so in
the suite, with the reason: `bench_only = "<why>"` in `[scenario]`. The
dry-run then reports `UNVERIFIED (bench only: <why>)` and does not run or
prepare it; phase 1 (`--check`) accepts that, a plain dry-run does not, and
the arena runs it like any other suite. `GENTAR_DRYRUN_BENCH_ONLY=run` runs it
anyway on a host that has what the reason names. The reason is required:
an unexplained skip is how checks rot.

**Gating a release.** Make the first job of your release workflow

```yaml
  arena-gate:
    # the same runner as the arena's plan/checks (GENTAR_CI_RUNNER, if set)
    runs-on: ${{ vars.GENTAR_CI_RUNNER && fromJSON(vars.GENTAR_CI_RUNNER) || 'ubuntu-latest' }}
    permissions: { actions: read, contents: read }
    steps:
      - uses: actions/checkout@v4
      - run: gentar/release-gate.sh "$GITHUB_SHA"
        env: { GH_TOKEN: "${{ github.token }}" }
```

and every publishing job `needs: arena-gate`. It passes only if that exact
commit has a green `arena / phase2`, however it was triggered — so run
phase 2 first (push `arena`, or a `v*-rc*` tag, at the commit), then tag
the release. A refusal names what it found instead: a failed phase 2, a
cancelled one, or a run GitHub cancelled before it started.
`[phase2] max_age_days` also refuses a pass older than that.

**One arena at a time per host.** Runs of this repo on one Docker host
share a compose project and ports, so `run.sh` takes a host lock and a
later run **waits**, printing who holds it. It waits before it stages
anything: the engine checkout and `subjects/<name>` a running arena reads
stay as that run staged them, so one invocation tests one snapshot.
`--stage-engine` and `--check` wait for a running arena too, and `--check`
holds the lock until its lint and dry-run are done. (A
GitHub concurrency group cannot do this: it cancels a pending run when a
newer one queues.)

## The fix loop

Every terminal outcome writes `gentar/reports/report-<run_id>.md`
stating what ran (every step, with output), what was asserted and what
it actually saw, and a reproduce command (`gentar/run.sh <suite>` — the
runner rewrites the engine's bare compose command on copy). On a
failure, that file is a work order:

```
Read gentar/reports/report-<id>.md, fix the repo, rerun
`gentar/run.sh <suite>`, iterate until it passes.
```

The subject is the **working tree** (uncommitted changes included) — fix
and rerun, no commit needed to test. It is staged as the files git would
ship: tracked, plus untracked files git does not ignore. A gitignored
`.env`, `.npmrc` or build output never reaches the bench; a checkout with
no `.git` of its own is copied whole.

Exit `1` is a verdict: an assertion saw something other than the claim.
Exit `2` is a refusal before any bench existed — a missing credential,
an unknown scenario name, a budget cap below the suite's declared spend.
A refusal is a usage error in the invocation, never a red test.

The engine is pinned by `engine.toml`, re-fetched and re-checked-out on
every run, **and the coordinator image is rebuilt from it**. That last
part is not optional: the compose service is `build: ./coordinator`, so
without a build step `docker compose run` reuses a cached image, and on a
long-lived runner that image drifts months behind the source while
the pin looks perfectly honoured. A fresh checkout is not a fresh
engine.

## Suites

| Suite | Proves |
|---|---|
| `first-suite` | the template suite — arena plumbing only; replace with your first real suite |

## Before you push a suite

```bash
gentar/run.sh --dryrun                                   # every suite
gentar/run.sh --dryrun gentar/scenarios/first-suite.toml
```

Needs **python 3.11+, or 3.9/3.10 with `tomli`** (`pip install tomli`) —
it parses TOML on your machine, and `tomllib` only became stdlib in 3.11
while stock macOS still ships 3.9. It re-execs under a newer interpreter
if one is on PATH, so on most machines this is invisible. The arena is
unaffected: the coordinator runs python 3.12 in a container.

Runs a suite's steps, driver turns and assertions in a scratch home in about
a second — no bench, no sandbox, no network. A scenario is shell inside TOML,
three levels of quoting deep, and the arena was the only thing that ever ran
it: one missing quote cost a bench VM and several minutes to find. This finds
it before the push.

It reads a suite with the scenario parser of the gentar that
`gentar/engine.toml` pins, the one `run.sh` fetched, so a suite is validated
by the same engine version that will run it. It needs no `--stage-engine`
first. `GENTAR_ENGINE=/path/to/gentar/coordinator` points it at another
checkout instead.

The layout mirrors a bench: your checkout is staged into `WORKSPACE_DIR`,
which sits *under* `HOME` rather than being it, and steps run with the
workspace as cwd. So a `~/…` assertion asks about the pilot's home, never
about a file that shipped in your repo.

It is not a substitute for the arena. There is no sandbox, no template and no
network policy, so it proves the shell and the assertions while the arena
proves the isolation. Two kinds of suite it will not claim to have checked:
those declaring `credentials` are skipped (they need a real agent and a real
key), and those whose `[driver]` uses `pick`, `key` or `abort` turns, a judged
`expect`, or a `goal` come back `UNVERIFIED` with a nonzero exit — those need
the real driver (or the judge), and a picker that never matched must not read
as a pass. The turns before the first `pick`, `key` or `abort` are replayed;
the drive stops there, and neither the later turns nor the suite's assertions
run, since they describe a drive that did not finish. A goal pilot's or a
judged suite's driver is not even started, and its assertions are not run. A
failing step, or a failing turn before the stop, is still a FAILURE.
`run.sh --check` accepts UNVERIFIED (it is not a defect the dry run can see);
the arena is where these suites are proven.

Add a suite = add a TOML here. The schema is the engine's
`coordinator/gentar/toml_scenario.py` — read the pinned copy under
`gentar/.arena/` after staging, since that is the parser your suite will
face. Decisions and reality assertions, never scripts.

## CI (`.github/workflows/`)

The arena workflow is the kit's, byte for byte — `--check` compares it —
and does what the run policy says (above). Its `plan` and `checks` jobs
run on GitHub-hosted runners; only the `bench` job needs a self-hosted
runner labeled `arena` with Docker + reach to the bench-host. A bench
runner that carries another label (`my-bench`, say) sets the
repository variable `GENTAR_BENCH_LABEL` to it: the bench job runs there,
and the runner guard below refuses that label too.

**No GitHub-hosted minutes, or CI kept in-house?** Set the repository or
organisation variable `GENTAR_CI_RUNNER` to a JSON runs-on value, e.g.
`["self-hosted", "linux-ci"]`, and `plan` and `checks` run there instead
(the plan output's `runner=` line says where). It needs `git`, `python3`
and `bash`, plus `gh` for the release gate below. **On GitHub Free, an
organisation variable reaches public repositories only:** a private
repository needs it set as a repository variable, or the workflow never
sees it: `plan` falls back to `ubuntu-latest`, and `checks` to the OSes in
`[phase1] os` (macOS too, when listed) (found by an adopter, 2026-09-30).
Check the plan output's `runner=` line after setting it. Three things
change with it set:

- a **fork's** pull request runs nothing at all, not even the checks: its
  code never reaches a self-hosted runner;
- `[phase1] os` may only list `ubuntu-latest` (macOS checks need a hosted
  runner; `plan.py` refuses rather than quietly running Linux);
- the value may not mention `arena` or `GENTAR_BENCH_LABEL`'s label in any
  case, not even inside a longer label: the checks run pull request code
  and the bench runner must never get it. The workflow fails such a run
  before scheduling anything (`ci-runner-refused`), because runner labels
  match regardless of case. A backslash is refused too: `runs-on` decodes
  JSON escapes, so `"\u0061rena"` would name the bench runner past a check
  of the raw text, and no label needs one;
- the value must name a label only your CI runner carries. A job lands on
  any runner that has **all** its labels, and every self-hosted runner has
  the default ones (`self-hosted`, `linux`, `x64`, ...), the bench runner
  included: `["self-hosted", "linux"]` could start the checks on the bench
  runner. `plan.py` refuses a value made only of default labels. It runs
  once `plan` is scheduled, since the workflow cannot inspect a list
  before then, so it stops the checks and fails the run, but `plan` itself
  may already have started there. That refusal guards against a
  misconfiguration, not against a same-repository pull request, whose own
  `plan.py` is what runs: keep the bench runner's labels to the defaults
  plus its bench label, and give the CI runner one of its own.
  `GENTAR_BENCH_LABEL` itself may not be a default label.

The `bench` job is unaffected: it always runs on `arena`, or on
`GENTAR_BENCH_LABEL`.
GitHub-hosted runners cannot reach an internal bench-host. One-time
setup, ~5 min on any always-on machine with Docker:

GitHub → this repo → Settings → Actions → Runners → New self-hosted
runner → follow the commands → when configuring, labels: `arena` (or the
label you set in `GENTAR_BENCH_LABEL`).

Secrets/vars the workflow reads:

- `secrets.BENCH_SSH_KEY` — key the coordinator uses to reach the bench-host
  (not read in local bench mode)
- `secrets.GENTAR_BENCH_HOST`, `secrets.GENTAR_BENCH_USER` — the bench-host itself; the
  engine ships none, so without these no suite can run (secrets, because a public
  repo's logs are public). `vars.GENTAR_BENCH_HOST` is read when the secret is
  unset: `local` (local bench mode, the runner is the bench host) is a mode word,
  not a host to hide, and then neither the user nor the key is needed
- `secrets.GENTAR_CLONE_KEY` — read-only deploy key, only if the ENGINE repo is private
- `vars.GENTAR_REPO_URL` — only to clone the engine from a fork or mirror
- `vars.GENTAR_REF` — only to run an engine ref other than `engine.toml`'s pin (a branch or release candidate being proven); delete it afterwards
- `secrets.ANTHROPIC_API_KEY` or `secrets.ANTHROPIC_AUTH_TOKEN` + `vars.ANTHROPIC_BASE_URL` — agent suites
- `vars.ANTHROPIC_DEFAULT_{SONNET,OPUS,HAIKU,FABLE}_MODEL` — all four, for a routed endpoint
- `vars.GENTAR_BUDGET_CAP` — ceiling the budget guard enforces (default 50000)
- `vars.GENTAR_PARALLEL` — how many suites run side by side (default 1); what the
  bench host can carry
- `vars.GENTAR_CLICKHOUSE_HOST_PORT`, `vars.GENTAR_OTLP_HOST_PORT` — move the
  arena's host ports when another arena shares the runner's Docker host
- `secrets.GENTAR_OTLP_EXPORT`, `secrets.GENTAR_OTLP_KEY` — a telemetry
  destination, both or neither (above)
- `secrets.TYPESAFE_API_KEY` — the judge, for judged suites (semantic turns,
  goal pilots, soft checks). **Unset, phase 2's `--sweep` skips every judged
  suite by name** and can come out green without having run them: read the
  run's `skipping … TYPESAFE_API_KEY is not set` lines before trusting it
- `vars.GENTAR_CI_RUNNER` — run `plan` and `checks` on a self-hosted runner
  (above); a repository variable on GitHub Free
- `vars.GENTAR_BENCH_LABEL` — the bench runner's label when it is not
  `arena` (above): the bench job runs there, and `GENTAR_CI_RUNNER` may not
  name it
- `vars.GENTAR_FLOOR` — the floor suites, read only when there is no
  `gentar/policy.toml` (the 0.3.x behaviour)
- `secrets.<NAME>` for each name in `[secrets] route` — your subject's own
  secrets (below)

The three bench values are required, except in local bench mode, which needs
only `GENTAR_BENCH_HOST=local`; the workflow refuses with a named error before
staging anything if one is missing or still the placeholder. Everything
else is optional. Phase 2 is `gentar/run.sh --sweep`: suites whose credentials
are absent are skipped and named, not run into a red refusal, and listed in
`gentar/reports/sweep-skipped.txt` (empty when none was skipped; an arena
mirror refuses to call such a sweep green). It tears down
with `gentar/run.sh --down`, which also removes the bench sandboxes a cancelled
job left behind — and never touches an arena another live run holds.

**A PUBLIC repository.** Register no self-hosted runner on it: a fork can
bring its own workflow to any runner there. Use the arena mirror instead
(`[arena] bench = "mirror"`): the public repository runs the kit's public
variant workflow (GitHub-hosted plan and checks only), and a private mirror
pulls it, verifies the commit, and runs phase 2 on its own runner. The
result comes back as the commit status `arena/phase2`, which the release
gate reads with `[phase2] evidence = "status"`. Run it with
`gentar/mirror.sh dispatch <sha>`. Setup: `subject-template/mirror/README.md`.

**Your own secrets.** A suite that needs a secret the kit does not wire
(a read key for your own service, say) declares it as usual, in
`credentials` or `pass_env`, and `gentar/policy.toml` routes it by name:

```toml
[secrets]
route = ["SUBJECT_READ_KEY"]   # up to 8 repository secrets
```

The workflow stays byte-identical. Its bench job has eight fixed slots,
each looking up ONE declared name (`secrets[<name>]`), so it receives those
secrets and no others. `run.sh` takes them out of the slots before it does
anything else, and passes a name only to the coordinator of a suite that
declares it, taking it back when that suite ends; a routed name you set by
hand, with no slot, goes the same one way. That is the arena. What needs no
bench (`--check`, `--surface`, the dry-run, `--update`'s comparison) runs your suites'
shell lines on this machine as you, with your shell's environment: a name
you exported by hand is visible to every suite there. A slot never is.
Values are scrubbed from the
reports and spans like any credential, in `pass_env` too, and are never
printed: `gentar/run.sh --route` shows the names, whether each arrived, and
which suites ask for it. Names the kit wires itself (`BENCH_SSH_KEY`,
`ANTHROPIC_*`, `TYPESAFE_API_KEY`, `GENTAR_*`), GitHub's and the runner's,
bash's read-only variables, and names that steer a shell, the loader or
libc, the locale, git, ssh, docker, python, node, perl, ruby or java are
refused. So is a routed name no suite declares, at `--check`.

**License.** The kit's files are Apache-2.0, as gentar is; each one says so
in a two-line header (`SPDX-License-Identifier: Apache-2.0`, copyright).
They are copied byte for byte, so the header travels with them: keep it.

**Git history in the bench.** The subject is staged without `.git`: on
CI it holds the job's auth header. A suite that needs history (one that
clones an older release tag to test an update) sets `[stage] git = true`
in `gentar/policy.toml`. The kit then gives the staged copy a fresh `.git`
from a local clone: every commit and tag, a new config, no remote. The
engine refuses a subject whose git config still holds a credential. The
checkout must be full (the kit workflow's bench job uses `fetch-depth: 0`);
a shallow one is refused.

**Credential grouping.** `credentials` lists *alternatives*. A provider that is
a pair must be a nested list — `[["ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"]]`.
Written flat, the two are either-or: the token wins alone and the URL is
dropped. The engine warns when a declared credential is set but not forwarded,
in the log and in the report.

**Benches carry placeholder keys.** An sbx sandbox holds `proxy-managed` in
`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `GOOGLE_API_KEY`
and a few more, and a token-shaped fake `GH_TOKEN` — its credential proxy's
stand-ins, whatever your suite declared. So a suite must pick a credential by
the variables of the group it declared, never by presence: `[ -n
"$ANTHROPIC_API_KEY" ]` is true on every bench and sends the placeholder to
the real API, which answers 401 (claude-playbooks). The engine refuses an sbx
bench-host that has stored secrets (`sbx secret ls`), since the proxy would
then resolve those placeholders to a real key for every suite; set
`GENTAR_SBX_SECRETS=allow` only if an arena uses sbx secrets on purpose.

The workflow stages the checkout exactly like `run.sh` does, so local
and CI run the same way.

## Layout

```
gentar/
  scenarios/*.toml   # suites (this repo's own)
  policy.toml        # run policy — which suites run when (this repo's own)
  surface.toml       # optional: what users can touch, and the suite for each (this repo's own)
  hooks.py           # dry-run hooks: prepare(), HIDE_FROM_PATH (this repo's own)
  engine.toml        # which gentar this repo runs; moved by run.sh --update
  run.sh             # kit — the starter: --check, --dryrun, --plan, --route, --down, --update
  mirror.sh          # kit — phase 2 in the arena mirror (public repos)
  release-gate.sh    # kit — may this commit be released?
  reports/           # run reports land here (gitignored)
  .arena/            # gentar checkout the arena runs from (gitignored, auto-cloned)
  .engine/           # gentar's programs, one directory per commit (keeps itself out of git)
```
