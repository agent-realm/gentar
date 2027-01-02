# Changelog

All notable changes to gentar are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Versioning — what the number promises

Pre-1.0 semantic versioning. Within a minor version (`0.1.x`), two things
are stable and will not break:

- **the scenario TOML schema** — a suite written against `0.1.0` still
  loads and means the same thing on any `0.1.x`;
- **the exit-code contract** — `0` pass, `1` fail, `2` usage/config
  refusal, and a refusal always happens before a bench is created.
  Since 0.14.0 also `3`, an arena fault; before it those runs exited `1`.

Everything else is internal: engine module layout, span attributes,
report markdown, bench-tier implementations, the dashboard's HTML, and
every `GENTAR_*` default. A minor bump (`0.2.0`) may change the schema;
read this file before moving an adopter's `GENTAR_REF` across one.

Adopters pin a release tag, not a branch.

## Unreleased

### Added
- **Exit code `3`, an arena fault.** A bench that cannot be created, a name server that times
  out, a registry that answers 5xx or a sandbox that loses its command is no longer a failing
  suite. It is tried three times on fresh benches, and then ends as `3`: the subject was not
  judged. A failed step or assertion is still final at once.
- **`[build]` in `gentar/policy.toml`** builds the subject once per run, on a bench of its own,
  and hands the outputs to every suite. Without it nothing changes.
- **`GENTAR_PARALLEL`** runs that many suites side by side (default 1). Suites that spend a
  credential or ask a judge still take turns.
  All three: [guide](docs/guides/speed-up-an-arena.md).

### Changed
- **Each suite's report is written to `out/suite-<name>/`** in the arena's own directory.
  `gentar/reports/` is as before.
- **The README names the drift gate and `--update`.**
- **The docs and the two macOS suites say that they cannot run today.** The
  template VM they clone, `gentar-bench-macos-v1`, was deleted on 2027-01-01.
  The tart tier itself is unchanged and stays experimental; to use it, build a
  template first ([setup](docs/reference/bench-tiers.md)).
- **`docs/design.md` records the drillers as parked**: what the two draft pull requests
  established, and what they still need.

## 0.13.0 — 2026-12-29

Release notes: [docs/releases/v0.13.0.md](docs/releases/v0.13.0.md) (what changed and why, upgrade for adopters, known limits, verification).

### Added
- **`gentar/run.sh --update [<ref>] [--write]`** moves an adopter to another gentar ref: it
  replaces the kit's files, runs `--check` before and after, and shows the change. `--write`
  puts it in one commit on a new branch; the working files are never touched, and an
  interrupted update leaves nothing. An edited kit file is refused by name. Adopters on 0.12.1 or
  older run `bin/update-subject --repo <dir>` from a gentar checkout
  ([guide](docs/guides/update-an-adoption.md)).
- **The scenario format has a number.** `migrations/FORMAT` is the engine's, `format` in
  `gentar/engine.toml` the adopter's, and 1 without that file. A run whose two numbers differ is
  refused, naming the side that is behind. A release that raises it ships the migration
  `--update` runs, and frozen suites hold every release to the current number. A migration may
  not change what a file says unless it declares it, and every declared change is printed.
- **A drift gate, off until a repository adds `gentar/surface.toml`.** The file holds a command that
  prints what a user can touch (subcommands, configuration keys), and for each item the suites that
  prove it or the reason none does. `--check` then fails on an item with neither, on a new item
  whose suite does not need it to pass, and on an assertion changed or removed with no reason in a
  commit message. `gentar/run.sh --surface` runs it alone
  ([guide](docs/guides/drift-gate.md)).
- **`--check` says when a newer gentar release is out.** A notice; it never fails.

### Changed for adopters (scenario format 2)
- **gentar's code leaves the repositories that use it.** `gentar/run.sh` is now a short starter:
  it reads `gentar/engine.toml` (release tag, commit id, format), fetches that gentar once into
  `gentar/.engine/` and hands over to its `kit/`. About 3,000 copied lines go, and an ordinary
  update changes only the pin. A release tag that was moved is refused, and a fetched copy in
  which a file was changed or added is fetched again. `gentar/dryrun.py` and
  `gentar/plan.py` are gone: use `gentar/run.sh --dryrun` and `--plan`. Scenarios are not changed.
  `gentar/run.sh --update`, or `bin/update-subject` from 0.12.1 and older, makes the move
  ([guide](docs/guides/format-1-to-2.md)). A repository that does nothing keeps running the release it
  names.
- `gentar/run.sh --review` on a branch starts where the branch left the default one, not at the last
  commit that touched a scenario.
- The workflow's plan job fetches gentar too, so a private gentar's deploy key is used there as
  well, and removed at the end of the job.

### Fixed
- **The dry-run removes its scratch homes when they hold read-only directories.** Go's module
  cache is made of them, and each such home stayed in the temp directory without a word. One that
  still cannot be removed is named.
- **The dry-run indents every line it quotes.** The text of a failed step and what it printed were
  indented on their first line only, so a line a command printed could be read as another suite's
  verdict by what reads this output. Kit file: `gentar/dryrun.py`.
- **The kit's programs find a python newer than 3.14.** Where `python3` is older than 3.11 they
  restart under a newer one on PATH, and the names they tried ended at `python3.14`. They now try
  `python3.19` down to `python3.11`. Kit files: `gentar/plan.py`, `gentar/dryrun.py`, and
  `route.py` in an arena mirror.
- **A mistyped option no longer starts a run.** `gentar/run.sh --updat` was taken for a scenario's
  name: it staged the repository and began building the coordinator image before anything failed.
  An option the kit does not know is now refused (exit 2) with the usage, and `--help` prints it.

## 0.12.1 — 2026-12-28

Release notes: [docs/releases/v0.12.1.md](docs/releases/v0.12.1.md) (what changed and why, how to repair a repository the hook fault changed, upgrade for adopters, verification).

### Changed
- **`bin/bench-host-provision` claims the account's arena lock root.** On
  rootless Docker the kit keeps an account's locks in
  `/tmp/gentar-locks-<account>`, and refuses that account's runs if another
  account made the directory first. The script now writes
  `d /tmp/gentar-locks-<account> 0700 <account> <account> -` into the
  account's tmpfiles file, beside its workspace root rule, and proves the
  directory is the account's, 0700. One that already exists and is not the
  account's directory (a symlink, a file, or another account's) is refused
  before any change, never re-owned. Host tool, no kit file.

### Fixed
- **A git hook that runs gentar no longer changes the repository it runs
  in.** Inside a hook git names the repository being committed to, and in a
  linked worktree that name is absolute. `gentar/run.sh --check` and
  `--stage-engine` then ran their own git commands on that repository instead
  of on the engine checkout: `origin` was repointed at gentar, gentar's tags
  were fetched into it, and the branch being committed to was detached, so the
  commit failed. `run.sh` now drops those variables before its first git
  command (`GIT_CONFIG_*` stay: they are the caller's settings). Kit file:
  `gentar/run.sh`.

## 0.12.0 — 2026-11-10

Release notes: [docs/releases/v0.12.0.md](docs/releases/v0.12.0.md) (what changed and why, the breaking changes, upgrade for adopters, hosts with more than one account, known limits, verification).

Four entries below also shipped in 0.11.1, from its release branch: the pull request scan, `bin/sbx-file-login` on rootless Docker, the sbx secrets check's clean environment, and `verify-ref.sh`'s cleanup.

### Security
- **Every pull request is scanned for environment data and credentials.**
  gentar is public, and what a pull request adds is published with it. A new
  job in `gentar.yml`, `scan (added lines)`, runs `bin/pr-scan` over the lines
  a pull request adds and its commit messages. It refuses an RFC 1918
  address, a `/Users/<name>` or `/home/<name>` path other than a stand-in, a
  cloud or API credential shape, and the model ids, name or port of a private
  model route. Shapes only: the scan names nothing private, and a finding
  prints as `path:line: class`, never the matched text. A file git calls
  binary (a NUL byte, or a `binary` or `-diff` attribute) is diffed as text,
  so its lines are scanned too, and it must also be allowlisted by its blob
  id before it lands; commit messages are read from the commit objects, and
  a NUL byte in one is refused. Synthetic fixtures that keep a credential's
  shape are allowlisted in `.github/scan-allowlist.toml`, each entry
  matching the whole fixture line, so a value appended to one is still
  found, and each with its reason. The tree already on `main` is not this
  job's concern.
- **The bench runner's label is one variable** (ground-up review C4; found
  by an adopter). The kit's guard refused a `GENTAR_CI_RUNNER` naming
  `arena`, the default bench label, but a repository whose bench runner
  carries another label (`my-bench`) was not protected: its CI runner
  value could name the bench runner and run pull request code there. The
  new repository variable `GENTAR_BENCH_LABEL` (default `arena`) is the
  label the bench job runs on, and the guard refuses a `GENTAR_CI_RUNNER`
  containing it as well as `arena`, before scheduling anything; so does
  `plan.py`. A `GENTAR_CI_RUNNER` holding a backslash is refused the same
  way: `runs-on` decodes JSON escapes, so `"\u0061rena"` passed a check of
  the raw text and still named the bench runner (Codex). `GENTAR_BENCH_LABEL`
  is checked on every plan, hosted CI included: one runner label, no
  surrounding space, and never a default label, which would send the bench
  job and its secrets to any self-hosted runner (agy). Kit files changed: `.github/workflows/gentar-arena.yml`,
  `gentar/plan.py`.
- **`GENTAR_CI_RUNNER` must name a label of its own** (review SB03).
  `["self-hosted", "linux"]` passed the guard, and every self-hosted
  runner, the bench runner included, carries those labels. `plan.py` now
  refuses a value made only of default runner labels. It runs once `plan`
  is scheduled, so it stops the checks and fails the run loudly; the kit
  README says why the CI runner needs a label the bench runner lacks.
- Docs: pushing the `arena` tag on a pull request's commit runs that code
  with the bench secrets, so only on a commit whose diff was read, never a
  fork's (review GB4); runners registered as one account share its Docker
  daemon and files, one trust domain (review SB04).

### Fixed (gate and nightly suites that could not fail; ground-up review A8)
- **`otlp-selfreport` proves delivery, not a file** (SC05, S2-1). It checked
  only that the bench's OTLP drop file was non-empty: a collector that
  rejected the body, or a span ClickHouse never kept, still passed. Its span
  also carried `process.hrtime` as its timestamp, which ClickHouse read as
  1970, outside the table's TTL. New scenario key `[verify] self_report =
  true`: the coordinator relays the drop file before the verdict and fails
  the run unless the span joins the run's harness spans on `run_id` in
  ClickHouse within 30 s (assertion `otlp-join run_id`). The span now has
  an epoch timestamp. Other suites keep best-effort telemetry, and a run's
  file is never relayed twice. The kit's dry-run reports such a suite
  UNVERIFIED (kit file changed: `gentar/dryrun.py`).
- **`memhouse-house` and `memhouse-install` fail on errors** (SC03). The
  count checks accepted any HTTP error body holding a "3" (a version
  string); they now use `curl -f` and compare the count exactly. Steps and
  the `stats` check piped into `tail` and exited with its status; they now
  keep the producer's. A failing `memhouse install --print-sql` read as
  "no-use", a pass; it now fails.
- **`kommander-update` can detect data loss** (SC07). It seeded nothing and
  checked only that `data/tasks` and `data/todos` existed. It now seeds a
  task, a todo and a `settings.json` key carrying the run id before the
  update, and checks each afterwards, exactly.
- **The judged-policy test checks something** (SC08). It searched an `ALL=`
  line that gentar's workflow no longer has, so it searched an empty string.
  It now reads the gate tier's suites from `docs/reference/ci-and-releases.md`
  (failing when the row is missing), cross-checks the mirror's `GATE` list
  when a gentar-arena checkout is present (`GENTAR_MIRROR_CHECKOUT`, else a
  named skip), and checks goal-pilot fixtures, which nothing checked.
- **The release-gate tests no longer skip without `jq`** (GC-8): a missing
  `jq` now fails them, so a checkout run cannot pass with none of them run.

### Fixed
- **`bin/bench-host-provision` can build a second bench account on one host.**
  It wrote every account's workspace rule to one fixed tmpfiles file, so a
  second account's run replaced the first's, and the first's directory would
  not come back after `/tmp` was cleared. Each account now has its own file,
  and a re-run moves its rule out of the old one. When `useradd` allocates no
  subordinate ids, it wrote a fixed range, which a second account would share;
  it now takes the next free range, and refuses (exit 2, before any change)
  ranges that overlap another account's. Its next steps and the deploy guide
  now name `sbx policy init`, without which every bench fails with "global
  network policy has not been initialized".
- **`bin/sbx-file-login` works on rootless Docker.** It ran the login
  container as `--user $(id -u):$(id -g)`. Under rootless Docker that uid
  maps to a subordinate uid, so the login files were written as a stranger,
  the final `chmod` failed, and local-mode benches failed at PREPARE IMAGE.
  It now takes the daemon and the uid from `bin/docker-identity --local`,
  the same answer the local coordinator runs with: 0:0 on rootless Docker
  (there, the calling user), the user's own uid on rootful Docker. A daemon
  that script cannot identify is refused before anything is written, and so
  is running it as root on rootful Docker. It needs `bin/docker-identity`
  beside it, so run it from a gentar checkout.
- **A forwarded provider key no longer makes the bench-host check refuse
  every suite.** The check for stored sbx secrets ran `sbx secret ls` with the
  caller's whole environment, and on the local tier (`GENTAR_BENCH_HOST=local`)
  that is the coordinator's, forwarded provider keys included. With
  `ANTHROPIC_API_KEY` set, sbx 0.39 prints "Note: 1 additional environment
  variable found" where it would print "No secrets found"; the check counted
  that line as a stored secret and refused the run with exit 2. It now runs
  under `env -i` with only what sbx reads to find its config, state and
  keyring (`HOME`, the four `XDG_*_HOME` directories, `XDG_RUNTIME_DIR`,
  `DBUS_SESSION_BUS_ADDRESS`, and `PATH` to find `sbx`), each passed only when
  set, on the ssh tier too. A stored secret is still refused, and still
  reported as a count only. Engine only (`coordinator/gentar/benchhost.py`);
  no kit file changed.
- **`verify-ref.sh`'s cleanup no longer fails an admitted commit.** A
  private mirror's gate admitted a commit and then exited 1: `git fetch`
  starts a detached `git maintenance run --auto` that can still be writing
  into the temporary clone while `rm` removes it, and under `set -e` the
  failing `rm` in the EXIT trap became the script's status. Its git runs
  with automatic maintenance off now, the cleanup retries for up to 2 s and
  runs without `-e`, and a clone that will not go is left behind with a
  warning while the verdict stands. Mirrors re-vendor the file
  (`subject-template/mirror/arena/verify-ref.sh`).
- **The kit reads a suite's TOML with a TOML parser** (ground-up review
  A7). `gentar/run.sh` read scenarios with awk and grep, and its reading
  diverged from the engine's: a deterministic step that prints `goal=1`
  made a suite judged, so a sweep skipped it without the judge key; a
  comment mentioning triple quotes hid the `[scenario]` table, so its
  subject and credentials went unread; `credentials = []` read as a
  credential never set, so a sweep skipped a suite that needs none. Now
  `plan.py scenarios` reads every suite with tomllib (subject, judged by
  the engine's rule, credential groups, forwarded names), and run.sh asks
  it. A test holds that reading to the engine's `TomlScenario` on every
  scenario in the repo and on each judged spelling. The kit reads TOML as
  UTF-8 whatever the locale, as the engine does, and `--check`'s lint lists
  every suite run.sh would refuse. Kit files changed: `gentar/run.sh`,
  `gentar/plan.py`.
- **`credentials` or `pass_env` written as a string is refused** (engine
  and kit). The engine read `credentials = "KEY_A"` as five one-letter
  names (`list()` of a string) instead of refusing it.
- **A suite is its file name.** A `[scenario] name` other than the file
  name broke the sweep (the engine resolves the declared name, run.sh
  passed the file's) and let `run.sh <name>` pass the pull request guard
  under a name with no file (review GB2). The kit now refuses it (exit 2);
  so do `plan.py`'s plan and lint. No scenario in gentar, its examples or
  the known adopters' checkouts declares such a name. A suite file name
  outside letters, digits, dot, dash and underscore is refused too.
- `bin/arena`, gentar's own runner, keeps its awk reader (it needs no
  python on the host) with the comment bug fixed: a comment line no longer
  flips its multi-line-string state, and an inline comment declares
  nothing, as in the kit.
- **A waiting run no longer changes a running one's files** (ground-up
  review B3, SB05). `gentar/run.sh` fetched the engine into
  `gentar/.arena` and replaced `subjects/<subject>` before it took the host
  lock, so a run queued behind another swapped both under the suites the
  other was still running: one invocation could test two snapshots. The
  lock is now taken before the first of those writes. `--stage-engine` and
  `--check` wait for a running arena of the subject too; `--check` holds
  the lock through its lint and dry-run, which read the engine it staged.
  Kit file changed: `gentar/run.sh`.
- **In local mode the bench workspace root is the account's own.** Each
  bench's workspace, the subject's code with it, lives under
  `GENTAR_BENCH_WORKSPACE_ROOT` (default `/tmp/gentar-workspaces`), and compose
  binds that root into the arena. `run.sh` and `bin/arena` made it with a bare
  `mkdir -p`: on a host with several accounts the first one to run made it
  0755, readable by the others, and an account that made the path first, or a
  symlink there, had the arena use its directory. Now a symlink, a
  non-directory, a directory another user owns, a relative path, or a path
  ending in `/` or holding a `.` or `..` component (through which `[ -L ]`
  would read a symlink's target) is refused (exit 2); a new root is made 0700 under `umask 077`, and one of ours is kept
  at 0700. The default path is unchanged, so a host's existing 0700 tmpfiles
  rule passes as it is. The same block in both scripts, held equal by a test.
  **Upgrade note:** on a host with more than one account, give each runner its
  own `GENTAR_BENCH_WORKSPACE_ROOT`, a 0700 directory it owns, from its own
  tmpfiles rule; the default is shared. Kit file changed: `gentar/run.sh`.
- **The template builder's workspace is the account's own.**
  `bench-template/build.sh` mounted a shared `/tmp/gentar-template-build` into
  its builder sandbox, after `rm -rf "$WS" && mkdir -p "$WS"`, where a failed
  `rm` does not stop a `set -e` script. On a host with several bench accounts,
  another account could make that directory first, or a symlink there, and the
  template was built from that account's directory (a failed `rm` could also
  empty a world-writable one of theirs). The default is now
  `${TMPDIR:-/tmp}/gentar-template-build-<user>`, made 0700 without `-p` and
  removed on exit, failures included. A symlink, or a directory another user
  owns, is refused (exit 2) before any `sbx` call, also for an explicit
  `GENTAR_TEMPLATE_WS`, and a path that was absent at that check is not
  removed before it is made. An explicit `GENTAR_TEMPLATE_WS` must sit in a
  directory only this account can write to, or in a sticky one such as
  `/tmp`: its parents are not checked. A path ending in `/` or holding a `.`
  or `..` component is refused first: `[ -L "link/" ]` reads through the link,
  and `rm -rf "link/"` removed the directory a symlink given that way pointed
  to (the old `rm -rf && mkdir -p` had the same hole). **Upgrade note:** a `/tmp/gentar-template-build` left
  by an older build is no longer used; remove it by hand.
- **Two `bin/arena run` calls in one checkout no longer tear each other
  down** (review B3, S2-2). They shared a compose project, and the second's
  teardown stopped the first's coordinator. `run`, `dashboard` and `ls`
  now take a host lock named after the compose project before they build
  (flock where available, else a lock directory, as the kit's), and
  `bin/arena down` leaves a live run's arena alone, refusing (exit 2) when
  it cannot check the lock.
- **A dead holder's lock is reclaimed by one waiter only** (#100). On a host
  without `flock` (stock macOS), the lock is a directory, and a waiter that
  finds its holder dead removes it and takes the lock. Two waiters could both
  read the dead holder's note before either removed it; the second then
  removed the lock the first had just taken, and two arenas of one subject,
  or two runs of one compose project, ran at once. Now a reclaim takes a reap
  mutex (`<lock>.d.reap`, held for milliseconds, cleared when a minute old),
  re-reads the note under it, and removes the directory only if the note is
  still the one judged dead, or, with no note, if the directory is still over
  a minute old. A lock root this user cannot write is named (exit 2), and so
  is a stale lock or mutex it cannot remove, with the command to remove it:
  never waited on. Before, a waiter on such a root with no lock in it yet
  waited forever. The same block in `run.sh` and `bin/arena`, held equal by a
  test. Linux hosts take the `flock` path, which never had this race.
  **Upgrade note:** a waiter on an older pin takes no mutex, so the race
  stays open between it and one on this version. Kit file changed:
  `gentar/run.sh`.

### Changed
- **On rootless Docker, the arena lock is private to the account.** `run.sh`
  and `bin/arena` kept every lock in a world-writable `/tmp/gentar-locks`, so
  that accounts sharing a Docker daemon would exclude each other. Accounts on
  rootless Docker share no daemon, and any of them could hold or remove
  another's lock. On rootless Docker the root is now `/tmp/gentar-locks-<user>`,
  0700, and one that another account made first is refused (exit 2). On rootful
  Docker, or when `docker info` gives no clear answer, it stays
  `/tmp/gentar-locks`. An explicit `GENTAR_LOCK_DIR` still wins. **Upgrade
  note:** on a rootless host, a run on an older pin and a run on this one no
  longer exclude each other, so do not run one subject on both at once. Kit
  file changed: `gentar/run.sh`.
- `gentar/run.sh --down` reads the scenarios with `plan.py` too, so it
  needs what every other mode already needed: python 3.11+, or tomli. A
  suite that does not parse is refused (exit 2) by every mode that uses
  suite facts; `--stage-engine`, `--check` and `--review` use none and go
  on, and `--check` reports each broken suite through lint and the
  dry-run.

### Docs
- **Example 10, self-report.** `examples/10-self-report/` shows the drop
  file, `GENTAR_RUN_ID` and `[verify] self_report = true` in a shell-only
  suite, with what passing and failing look like. `[verify] self_report`
  had no example; a test now requires one.

## 0.11.1 — 2026-11-05

Release notes: [docs/releases/v0.11.1.md](docs/releases/v0.11.1.md) (what changed and why, upgrade for adopters, verification).

### Security
- **gentar's own pull requests are scanned for environment data and
  credentials.** A required job in `gentar.yml`, `scan (added lines)`, runs
  `bin/pr-scan` over the lines a pull request adds and its commit messages. A
  finding prints as `path:line: class`, never the matched text. A file git
  calls binary is diffed as text, so its lines are scanned too, and it must
  also be allowlisted by its blob id before it lands. Synthetic fixtures that
  keep a credential's shape are allowlisted in `.github/scan-allowlist.toml`,
  each entry matching the whole fixture line, with its reason. This is this
  repository's CI; no kit file changes.

### Fixed
- **`bin/sbx-file-login` works on rootless Docker.** It ran the login
  container as `--user $(id -u):$(id -g)`. Under rootless Docker that uid
  maps to a subordinate uid, so the login files were written as a stranger,
  the final `chmod` failed, and local-mode benches failed at PREPARE IMAGE.
  It now takes the daemon and the uid from `bin/docker-identity --local`: 0:0
  on rootless Docker (there, the calling user), the user's own uid on rootful
  Docker. A daemon that script cannot identify is refused before anything is
  written, and so is running it as root on rootful Docker.
- **A forwarded provider key no longer makes the bench-host check refuse
  every suite.** The check for stored sbx secrets ran `sbx secret ls` with the
  caller's whole environment, and on the local tier that is the coordinator's,
  forwarded provider keys included. With `ANTHROPIC_API_KEY` set, sbx 0.39
  prints a note where it would print "No secrets found", and the check counted
  that line as a stored secret. It now runs under `env -i` with only what sbx
  reads to find its config, state and keyring. v0.10.1 carried this fix;
  v0.11.0 did not. Engine only (`coordinator/gentar/benchhost.py`).
- **`verify-ref.sh`'s cleanup no longer fails an admitted commit.** `git fetch`
  starts a detached `git maintenance run --auto` that can still be writing into
  the temporary clone while `rm` removes it, and under `set -e` the failing
  `rm` in the EXIT trap became the script's status. Its git runs with automatic
  maintenance off now, the cleanup retries for up to 2 s and runs without `-e`,
  and a clone that will not go is left behind with a warning while the verdict
  stands. Mirrors re-vendor the file
  (`subject-template/mirror/arena/verify-ref.sh`).

### Changed
- Comments, docs and test fixtures use synthetic stand-in values and neutral
  wording, kit comments included. No behaviour changes.

## 0.11.0 — 2026-10-23

Release notes: [docs/releases/v0.11.0.md](docs/releases/v0.11.0.md) (what changed and why, the breaking schema change, upgrade for adopters, what is not live-proven, known limits, verification).

### Added
- **`gentar/run.sh --review --since <ref>`**: what changed since a ref (the
  adoption, say), from git objects only, deterministic and bench-free:
  - the changed paths outside `gentar/`;
  - the executables added, removed or changed;
  - the suites that mention a changed path (re-read them);
  - the changed paths no suite mentions.
  It reports and never fails a build, and works with a broken policy.
  Guide: `docs/guides/review-an-adaptation.md`.
- **Failure snapshot** (engine): when a driver turn fails (or the final
  wait times out, the danger gate or a goal pilot ends the run, or the
  program's exit status fails it), the
  report gets the rendered last screen, the raw tail of the pty stream
  with escapes visible, the bench's process tree, and the output of a new
  optional `[on_failure] commands` table, captured before the session is
  closed. A stuck TUI used to leave only the transcript (an
  adopter's first-run scenario, parked after three rounds).
- A warning (printed, and in the report) when a scenario with driver turns
  starts its command under plain `timeout`: GNU timeout's child runs in a
  background process group, so a TUI is stopped by SIGTTIN on its first tty
  read (found by an adopter). Use `timeout --foreground`. The engine's own
  `agent-pty-smoke` now does; unverified live until its next dispatch.

### Changed
- **The scenario schema is closed: an unknown table or key is refused.**
  A scenario that misspelled a key used to load and run a weaker test that
  still passed: `contain = "x"` in `[[verify.files]]` became a bare
  existence check, and a `[[verify.command]]` table (singular) was dropped
  without a word. The engine now refuses any table or key it does not read,
  per turn type too (`send` on an `expect` turn), and names the closest
  allowed key: `unknown key(s) 'contain' (did you mean 'contains'?)`. An
  array of tables written with single brackets (`[verify.files]`) is
  refused the same way. The dry-run uses the engine's parser, so it fails
  such a suite as well. **Schema change:** a suite with a stray key that
  loaded on 0.10.x or earlier is refused from this release, so it ships in a minor
  version (0.11.0). Every scenario in gentar, its examples, and the known adopters'
  repositories loads unchanged.
- **The kit stages only the files git would ship.** `gentar/run.sh` copied
  the whole working tree into `subjects/<name>/`, so a gitignored `.env`,
  `.npmrc`, `.netrc` or build output on a developer's machine rode into the
  bench, where the subject's own agent can read it (ground-up review C2).
  For a checkout with a `.git` of its own, the kit now stages tracked files
  plus the untracked ones git does not ignore (`git ls-files --cached
  --others --exclude-standard`, in the new `plan.py stage-tree`); a
  submodule or nested repository goes through its own git, without its
  `.git`, and a checkout git cannot list is refused rather than copied
  whole. A checkout with no `.git` is still copied whole. The dry-run stages
  its workspace the same way, so a suite that reads an ignored local file
  fails there too, as it would in CI's clean checkout. `.git` handling and
  `[stage] git = true` are unchanged. Kit files changed (`gentar/run.sh`,
  `plan.py`, `dryrun.py`): subjects pick it up at their next kit re-copy.

### Docs
- `GENTAR_CI_RUNNER`: on GitHub Free, an organisation variable reaches
  public repositories only; a private subject sets it as a repository
  variable, or the workflow never sees it: `plan` silently falls back to
  `ubuntu-latest` and `checks` to `[phase1] os` (every OS listed there)
  (an adopter's v0.9.0 re-pin, 2026-09-30). Check the plan's `runner=` line.
- Kit README: with `GENTAR_CI_RUNNER` set, only same-repository PRs get
  phase 1 checks; a fork's all-skipped run is not a pass. The "Secrets/vars
  the workflow reads" list now holds every name the workflow reads,
  including `TYPESAFE_API_KEY` (unset: `--sweep` skips judged suites by
  name, so phase 2 can be green without them), the OTLP pair,
  `GENTAR_CI_RUNNER` and `GENTAR_FLOOR`; a test keeps it complete.
- **The docs tell the truth** (ground-up review 2026-10-19, D3, C5, B4).
  Corrected:
  - **One mode.** `docs/subject-integration.md` and the kit READMEs still
    offered the retired central dispatch as a first-class mode, with its
    YAML. There is one mode, the own arena, on the repo's own runner or
    through the arena mirror for a public repo; the dispatch keeps a short
    record. `AGENTS.md` no longer says "both trigger modes are first-class".
  - **Local bench mode needs no SSH secrets.** `BENCH_SSH_KEY` and
    `GENTAR_BENCH_USER` were listed as always required (AGENTS.md, the kit
    READMEs, the deploy guide, tutorial 2, the mirror README); with
    `GENTAR_BENCH_HOST=local` neither is read.
  - **The examples work when followed.** Copied over the kit, every
    example was refused (`scenarios disagree on subject: example
    REPLACE-ME`, exit 2): the kit's `first-suite.toml` stays behind. The
    example READMEs now say to delete it (`examples/README.md`, *Trying an
    example*). The template suite no longer sets `name`, so a copy under a
    new file name is a new suite instead of a second `first-suite` that
    `run.sh <your-suite>` cannot find. Example 09's suite reads a secret
    only its mirror holds, so it declares `bench_only` and `--check` is
    clean as its README says. Example 08 says that its `[check] docs`
    needs a repo with the docs standard.
  - **Never edit `run.sh`.** The kit README said to edit `SUBJECT` in
    `run.sh`, and every doc said to bump the engine by changing the
    `GENTAR_REF` default there; `run.sh` is a kit file `--check` holds
    byte-identical. The subject comes from the scenarios (`GENTAR_SUBJECT`
    overrides), and a bump is a re-copy of the kit from the new tag. The
    kit file lists now include `mirror.sh`.
  - **Symlinks do not survive the bind mount.** `subjects/README.md`
    suggested `ln -s` a checkout in; inside the coordinator the link
    points at a host path that is not mounted. Copy it.
  - **The danger gate, as it is.** The README said it "aborts anything
    destructive". It matches about ten command patterns (`rm -rf ~`
    passes), regex `expect` and `abort` turns check it only at an approval
    prompt and press Enter on any other, the expected pattern wins over a
    danger match, and `answer`, `pick` and `key` turns are not checked.
    The pilot-simulator reference has a section on it; a test holds the
    listed commands to `gates.DANGER_RE`.
  - **`sbx` is the 1.0 tier.** `tart` (workspace never created for a
    subjectless suite), `osb` (gentar's pty bridge drops a session
    silent for 30 s; credentialed driver scenarios refused) and `daytona` (a sandbox can
    leak) are marked experimental wherever tiers are documented.
  - The scenario inventory counted 20 TOML suites and left out
    `semantic-demo` and `goal-demo`; a test now holds it to
    `coordinator/scenarios/`. The docs index lists the public-repository
    guide.

### Fixed
- **A subject suite can no longer hide behind a builtin's name.** A suite
  named `smoke` or `smoke-fail` used to run the engine's own self-test
  instead, silently (review A5). It is now refused with a "rename it".
- **File assertions reach the bench's shell literally.** Paths and
  `contains` text were quoted with Python's `repr()`, which switches to
  double quotes when the text holds a `'`, and then `$` and backticks
  expanded in the bench's shell (review A9). They are now quoted with
  `shlex.quote`. Only a leading `~` means the home directory.
- **A subject name can no longer reach outside the subjects root.** The
  engine joined a scenario's `subject` onto the subjects root unchecked, so a
  direct run (`docker compose run --rm coordinator run <suite>`) of a
  scenario with `subject = "../run/secrets"` shipped the coordinator's bench
  key into the bench. The kit's `run.sh` name check stopped it there; the
  engine did not (ground-up review C3). The engine now refuses (exit 2, a
  report, before any bench) a subject that is not one directory name
  (letters, digits, dot, dash, underscore; not starting with a dot or a
  dash; not empty), or whose directory, symlinks resolved, is outside the
  subjects root. That also refuses a subject symlinked to a checkout
  elsewhere, which `subjects/README.md` used to suggest; it never resolved
  inside the coordinator container, where the target is not mounted.
- **The subject guard reads `.git/logs` too.** `git pull <url with a
  token>` writes the URL, token included, into `.git/logs/HEAD` and the
  branch's reflog (git 2.50 still does), and the guard skipped every reflog
  while the engine ships `.git` whole. A credential in a reflog or in
  `FETCH_HEAD`, of the subject, a submodule or a worktree, is now refused
  like one in a config, naming the file, never the value (ground-up review
  C2).
- **The dry-run no longer turns a suite with a `pick`, `key` or `abort`
  turn into FAILURES.** It kept driving past the turn it cannot take, so
  the next turn timed out, then ran the suite's assertions against a drive
  that never finished. It now replays the turns before the first such
  turn, stops there, runs neither the later turns nor the assertions, and
  reports the suite `UNVERIFIED` (a nonzero exit, which `run.sh --check`
  accepts). A failing step, or a failing turn before the stop, is still a
  FAILURE. Kit file: `gentar/dryrun.py` (ground-up review D3).
- **`bench-template/build.sh` runs the way its header says.** Piped to the
  bench-host (`sh -s`), it read `VERSION` from a directory that has none
  and stopped there. The pin now travels as the first argument:
  `ssh bench-host sh -s -- "$(cat bench-template/VERSION)" < bench-template/build.sh`.
- **Commit-sha checks no longer depend on the locale.** `mirror.sh`,
  `release-gate.sh`, the mirror's `verify-ref.sh` and `bin/bench-reap`
  checked hex with the range `[0-9a-f]`. A shell that orders ranges by the
  locale's collation (macOS's bash 3.2 under `en_US.UTF-8`) let uppercase
  A-E through, so an uppercase sha without an F passed the "lowercase hex"
  check. The sixteen digits are now spelled out. Linux's bash 5 orders ranges
  by code point, so the mirrors were not affected; the kit's own test failed
  intermittently on macOS.
- Driver `pick` turns recognise **unnumbered** pickers (`❯ No, exit` /
  `Yes, I trust this folder`, Claude Code 2.1.283's API-key and trust
  dialogs); only `❯ N.` lines counted before, so an optional pick was
  skipped silently and a required one failed "not reachable" (found by an adopter).
  A label missing from the list fails instead of cycling: on a numbered
  picker once the cursor wraps, on an unnumbered one before any key (it
  counts as the turn's picker only when the label is in its aligned option
  block, so a prompt with typed text never gets keys). A slow redraw is
  waited for, not read as a wrap, and a skipped optional pick is named in
  the report's warnings.
- **The driver command's exit status counts; EOF alone is no longer a
  pass.** The driver waited for the command to end and never asked how it
  ended, so an agent that crashed, was stopped by its own `timeout`, or
  lost its ssh after writing half the work could still pass on the files it
  left. Now a non-zero exit or a death by signal fails the run, and the
  message names the status: `timeout`'s 124, ssh's own 255 on the ssh
  tiers, a signal by name. A scenario whose last turn presses ctrl-c to end
  the program still passes on that SIGINT. A goal pilot's `done` does not
  wait for the program, but if the program already ended on its own, its
  status counts too (ground-up review A3).
- **The report directory is no longer opened to everyone** (D4). Every report
  write ran `chmod 0777` on the report dir, a host bind, so any account on the
  host could plant or delete reports. It existed so the host user could clean
  what root wrote. Reports already go to the dir's owner on the open
  descriptor, and the dir itself is never chmodded or chowned. `bin/arena run`
  now makes the bind source `./out` as the user before compose can, as the
  kit's `run.sh` already did.
- **A report's subject no longer reads `«redacted:GENTAR_BENCH_USER»`.**
  v0.10.0 scrubs the whole report and every exported span with the bench
  identity. The default bench account `arena` (bin/bench-host-provision's
  documented default) is also the default subject, so every subject was
  blanked, in reports and in exported traces, for a name the docs publish.
  That pairing is now exempt, like `GENTAR_BENCH_HOST=local`. Any other
  account name is still scrubbed.
- **A quarantined suite gets the same outcome everywhere, and it is never a
  pass.** Quarantine (`GENTAR_QUARANTINE`) wrote no report: a direct run
  exited 0 with nothing to read, and the kit's `run.sh`, which expects a
  report from every terminal outcome, failed the suite with "no report
  written" (ground-up review A4). The coordinator now prints
  `QUARANTINED [<suite>]: not run` and writes a report whose verdict is
  `skip (exit 0)`; the span still says `skip`. The kit reads that verdict,
  keeps the run's exit code, and ends with
  `run summary: N suite(s) quarantined, not run: …`, which is also a warning
  annotation in Actions. The exit code is still 0: a known flake must not
  turn a run red.

## 0.10.0 — 2026-10-22

Release notes: [docs/releases/v0.10.0.md](docs/releases/v0.10.0.md) (what changed and why, upgrade for adopters, what is not live-proven, known limits, verification).

### Changed
- **The mirror's schedule is documented.** `docs/reference/ci-and-releases.md`
  says what the private mirror runs on its own: the gate daily at 00:17 UTC
  and the nightly at 01:17 UTC, on the head of `main`. The times are
  nominal and the schedule is best-effort: GitHub can delay a scheduled run,
  or under heavy load drop it, so a dispatch is the certain path. The
  nightly's agent suite skips without a provider key, and its subject
  suites without a subject token.
- **gentar's public CI is GitHub-hosted only; the bench suites moved to a
  private mirror.** gentar is public, and a self-hosted runner registered
  to a public repository can be reached by a fork's own workflow (decided
  2026-10-08). `.github/workflows/gentar.yml` now runs only two hosted jobs:
  the unit suite on every PR and every push to `main`, and the release-tag
  check on `v*` tags. The gate, nightly and dispatch jobs and every bench
  secret and variable reference are gone from it. The bench suites run in
  the private mirror `agent-realm/gentar-arena`, on commits reachable from
  `main` or a `v*` tag. That makes them a **post-merge check, not a PR
  gate**. A release is proven by dispatching the mirror's gate on the
  release commit before tagging. The central dispatch to `agent-realm/gentar`
  is retired, and `docs-honesty-gentar` checks the new claims.

### Added
- **The arena mirror: phase 2 for a PUBLIC repository, with no self-hosted
  runner on it.** `[arena] bench = "mirror"` (with `mirror = "owner/name"`)
  puts the repository on the kit's public variant workflow
  (`subject-template/mirror/public/`: plan and checks, GitHub-hosted, no
  self-hosted job), which `--check` holds it to; `plan.py` then plans no
  bench here, and refuses a floor, `bench = "declared"` or a
  `GENTAR_CI_RUNNER`. A private mirror (`subject-template/mirror/arena/`)
  pulls the public repository and runs the kit's own bench job on a commit
  `verify-ref.sh` admitted: reachable from the default branch or a `v*` tag,
  or any branch head when the MIRROR's variable `GENTAR_ALLOW_BRANCH_HEADS`
  is `true` (default off). Since GitHub serves a fork's commit by sha
  through the parent's URL, it fetches only those refs (never
  `refs/pull/*`, no partial clone) and checks ancestry. `verify-ref.sh` is
  self-contained, so a mirror can vendor one file. The mirror's daily
  schedule is a no-op on an already-green default-branch head.
  Routed secrets have an upper bound in the MIRROR: its variable
  `GENTAR_ROUTE_ALLOW` names what it will route, and a commit's
  `[secrets] route` can only narrow it (`route.py`; a dropped name keeps its
  slot empty and is logged by name). The mirror's plan job runs none of the
  public repository's code, so a branch editing its own policy or `plan.py`
  reaches no secret the mirror did not offer.
- **`gentar/mirror.sh dispatch <sha> [suites]`** runs the mirror, waits (by
  polling the run's own status, so a fine-grained token works; at most
  `GENTAR_MIRROR_WAIT` seconds, after which it posts nothing), and
  for a full phase 2 posts the commit status `arena/phase2` (success,
  failure, or error) linking the mirror run. It finds its own run by a
  request id, never "the newest". `mirror.sh status <sha>` reads it back. A
  mirror holding `GENTAR_STATUS_TOKEN` posts the status itself, and
  `mirror.sh` then leaves that status as it is.
- **`[phase2] evidence = "status"`**: `release-gate.sh` then requires the
  latest `arena/phase2` commit status on exactly the release sha to be
  `success` and to link a run of `[arena] mirror` by its run number (it
  needs that mirror set; `max_age_days` applies). Mirror mode requires it
  whenever the gate is on.
- **A mirror's phase 2 that skipped a suite is not green.** `run.sh --sweep`
  writes the suites it skipped, with each reason, to
  `gentar/reports/sweep-skipped.txt` (empty when none). The mirror's bench job
  fails on a non-empty or missing list ("phase 2 ran every suite") before it
  marks the commit green, so `arena/phase2` is a `failure` naming the skipped
  suites and the release gate refuses it. Without this, a sweep that skipped
  every keyed suite posted success and its `phase2-green-<sha>` marker kept
  the schedule from ever sweeping that commit again (ground-up review, A1).
- **`[secrets] route` — a subject's own secrets reach its suites by name.**
  Declare up to 8 repository secrets in `gentar/policy.toml`; the kit's bench
  job looks each one up in a fixed slot (`secrets[<declared name>]`, never the
  whole set), and `run.sh` clears the slots at once, gives each value its
  name inside the script, and exports a name only while the coordinator of
  a suite that declares it (`credentials` or `pass_env`) runs, so another
  suite's coordinator never sees it; a routed name set by hand, with no
  slot, goes the same one way. Routed values are scrubbed from reports and
  spans, a `pass_env` declaration included (the kit names them to the
  coordinator in `GENTAR_REDACT_NAMES`). Reserved names (the kit's own,
  GitHub's, the runner's, bash's read-only variables, and names that steer
  a shell, the loader or libc, the locale, git, ssh, docker, python, node,
  perl, ruby or java) are refused,
  and `--check` flags a route no suite declares. `gentar/run.sh --route`
  reports names and state, never values. The workflow stays byte-identical,
  so a subject with its own secret no longer has to fork it.
- **`bin/bench-host-provision`** builds an Ubuntu 24.04 bench host. The
  isolated bench account (`arena` by default) has its password locked, no
  sudo, and the groups its own plus `kvm`. The host gets rootless Docker
  with the rootful daemon disabled, sbx pinned and held, the headless
  unlocked keyring with its restart and D-Bus pieces, and a 0700 workspace
  root. The script refuses before any change on another OS, a bad
  parameter, a workspace root that is not a dedicated directory, or an
  existing account with another uid or in another group than its own and
  kvm. It verifies the Docker apt key's fingerprint and masks the rootful
  daemon. It exits 1 unless every proof is refused for the expected reason,
  and it contains no secret value. It is adopted from the operator's build
  of the 2026-10-11 bench host. The guide (section 1) now points to it, and
  section 2 adds the runner's rootless `DOCKER_HOST` and repository-level
  registration.

### Security
- **Credential values never ride a command line, an error, a report or a
  span (C1, the 2026-10-19 ground-up review).** Env values used to be put
  on the command line: `export K='v'` in the `sbx exec … sh -lc` argv for
  oracle steps, `env K=v` in the pty's `sbx exec -t` line, run through ssh
  (the tart and daytona tiers did the same). Any account on the bench-host
  could read them in `/proc`, and a timeout's error text was that argv, so
  it reached the report and the spans. Now every tier with a shell
  transport writes the env into an owner-only file inside the bench over
  stdin, in an exec of its own (`sbx exec -i`), which reports the absolute
  path it used; the command reads that file, deletes it and only then
  applies it (so an env that moves `HOME` cannot strand it), all before it
  runs; a name that is not a shell identifier is
  refused. All env takes this path, not only credentials, so the run id
  now also reaches driver sessions. A timeout names the operation (`sbx
  exec`), never the argv. As defence in depth, the run's scrubber (bench
  identity plus the declared credentials' values) now runs over the whole
  report, the run's error text in the CI log, and every local span row,
  not only the export. Reports are written owner-only (`0600`, given to the
  report directory's owner when the coordinator runs as root) instead of
  world-readable (handed to the owner through the open descriptor, never by
  name), and the kit's staged copies are owner-only too. The osb tier types
  its pty command into a shell, which echoes it, so it refuses a driver
  scenario that forwards any env (`credentials` or `pass_env`) before any
  bench (exit 2). Not live-proven:
  a real provider key end to end through the new path. The gate suites
  exercise it with non-secret env (the run id, the OTLP endpoint); the
  provider-key suites run only where a key is configured.

### Fixed
- **`GENTAR_BENCH_WORKSPACE_ROOT` reaches the coordinator in SSH mode.**
  `docker-compose.yml` forwarded it only in local bench mode, so over SSH the
  coordinator always used `/tmp/gentar-workspaces` while `bin/bench-reap`
  followed the caller's value. An arena whose bench user has its own
  workspace root (one 0700 root per bench user) made its workspaces in
  the shared default instead. The compose default repeats config.py's,
  behind `:-`, so an empty value also falls back (config.py treats empty as
  set).
- **Local bench mode on rootless Docker.** The local coordinator ran as the
  user's own uid, which under rootless Docker maps to a subordinate uid
  owning none of the user's files (workspace root, sbx state). The new
  `bin/docker-identity` asks the daemon the run actually uses: rootless runs
  the coordinator as `0:0` (there, the user); rootful keeps the user's uid
  and refuses local mode run as root (never `0:0`); a daemon it cannot read
  is refused, never guessed. No variable or flag chooses the uid. `bin/arena`
  and the kit's `run.sh` export that daemon as `DOCKER_HOST` and its socket
  as `GENTAR_DOCKER_SOCK`, which the `osb` tier's server now mounts instead
  of a hard-coded `/var/run/docker.sock` (unchanged for rootful). The kit's
  local mode refuses an engine without the script. `bin/arena` reads
  `GENTAR_BENCH_HOST` as `run.sh` and the coordinator do, spaces and
  quotes stripped.
- **The kit's CI jobs do not leave SSH keys behind on a self-hosted runner.**
  `checks` and `bench` write `bench_key` and `gentar_clone_key` under
  `umask 077` (never readable by others, not even for a moment), remove stale
  ones when they start, and remove their own however the job ends. In
  `bench` the clone key goes right after the suites, and the teardown
  removes the bench key itself through a shell trap (run with `wait`, so a
  cancellation's signal is handled at once) under a 180 s timeout, before
  the reports upload: GitHub gives a cancelled run's `always()` steps five
  minutes in all, so a later step cannot be trusted to run. A last
  `always()` step stays as a backstop. A self-hosted runner does not always
  empty `RUNNER_TEMP` when a job is cancelled.
- **A fresh bench account's sbx setup wizard is named, not guessed at.** On
  a new bench account, the first interactive sbx session shows sbx's
  one-time first-run wizard ("sbx setup — detected configuration … continue
  without importing") and waits for a key, so the first suite with a
  terminal failed with a bare "prompt … never appeared" (found on a new
  bench host, 2026-10-12). The driver now recognises the screen and says
  what to do: run `sbx setup` once as the bench user and press `q`.
  `bin/bench-host-provision` and the deploy guide list it among the steps
  after `sbx login`.
- **`bin/bench-host-provision` no longer closes gpg's pipe early.** The
  fingerprint read used `awk … { print; exit }`, which can SIGPIPE gpg under
  `pipefail` and stop the script with no message. awk now reads everything
  and prints the first fingerprint at the end.

### Changed
- **License: MIT to Apache-2.0**, from v0.10.0 (decided
  2026-10-10). `LICENSE` is apache.org's LICENSE-2.0.txt verbatim, and `NOTICE`
  holds the copyright line, which Apache-2.0 asks redistributors to keep.
  Releases v0.1.1 through v0.9.3 remain MIT (v0.1.0 shipped without a
  license).
- **The kit's files carry their license.** Each file a subject copies byte
  for byte (`gentar/run.sh`, `dryrun.py`, `plan.py`, `release-gate.sh` and
  the arena workflow) starts with `SPDX-License-Identifier: Apache-2.0` and
  the copyright line, after a shebang where there is one, so the license
  travels with the copy (decided in #73). Subjects pick it up at
  their next kit re-copy.

## 0.9.3 — 2026-10-08

Release notes: [docs/releases/v0.9.3.md](docs/releases/v0.9.3.md) (what changed and why, upgrade, the lifted `--check` guard, the `/tmp/dryrun-home-*` cleanup, known limits).

### Added
- **`[scenario] bench_only = "<why>"`** for a suite only a bench can prove
  (it deploys a service through the bench's Docker, say). The bench-free
  dry-run reports it `UNVERIFIED (bench only: <why>)` without running or
  preparing it; phase 1 accepts that, a plain dry-run does not, and the
  arena runs it as before. `GENTAR_DRYRUN_BENCH_ONLY=run` runs it on a host
  that has what it needs. Found by memhouse's adoption review: its house
  suite's verify commands ran in the dry-run without the house and turned
  every memhouse pull request red.

### Fixed
- **A dry-run suite that does not parse is a reported FAILURE**, and the sweep
  goes on; it used to end the whole dry-run with a traceback. Such a suite
  is never prepared.
- **The kit's CI jobs keep temp files in the job's own temp dir.** `plan`,
  `checks` and `bench` (the jobs that can run on a self-hosted runner) start
  by pointing `TMPDIR` at `$RUNNER_TEMP`, which the runner empties after every
  job. On a self-hosted runner `/tmp` is shared and never cleaned: a failing
  dry-run keeps its scratch homes there, and a suite's own `mktemp` steps add
  more (a runner LXC's tmpfs once filled with 7.4 GB of leaked test dirs).
  The arena's lock and bench workspaces keep their fixed `/tmp` paths.

### Engine CI
- **`unit-checkout`**: the unit suite also runs on the checkout (GitHub-hosted,
  read-only, no secrets), so the tests that read the kit run in CI too.

## 0.9.2 — 2026-10-04

### Fixed
- **A subject's own suite now wins over the engine's copy of the same
  name.** The coordinator searched the engine's baked scenarios before the
  subject's (`GENTAR_SCENARIOS_DIR`), so a subject suite named like one of
  the suites gentar used to run for other repos was silently replaced by
  the engine's copy: kommander-playbook's first own-arena run executed
  gentar's stale `docs-honesty-kommander`, not its own. The subject's dir is
  now searched first, and the coordinator prints a note when a subject
  suite hides an engine one.
- **Local bench mode on a host whose sbx login is in a keyring.** sbx in
  the coordinator has no session bus and reads the Docker login only from
  files, so on a host with gnome-keyring (a bench host, sbx 0.39) every bench
  failed at `PREPARE IMAGE`: "no default account profile set: secret not
  found". New `bin/sbx-file-login` signs sbx in from a container, so the
  login is also written as files; the host's keyring login stays. The kit's
  `run.sh` and `bin/arena` now refuse with exit 2 while the file login is
  missing, instead of failing every suite.
- **Bench errors keep the reason.** A failing bench command's output was cut
  to its first 400 characters, and sbx prints the reason last; errors now
  keep the start and the last 400 characters, with credential shapes masked
  first: token fields in JSON or Python reprs (either quote), Authorization /
  X-Registry-Auth headers of any scheme, `key=value` and `user:pass@` in
  URLs, Docker PAT/OAT and legacy UUID tokens, JWT/JWE, bearer/basic,
  GitHub tokens. The run's redaction is value-based and knows nothing of the
  host's sbx login, and an error text reaches the CI log, the report
  artifact and the spans.
- **`bin/sbx-file-login` keeps the token secret.** It passes `sbx login`
  only `--username`, `--password-stdin` and `--help`, refuses anything else
  without echoing it, refuses `--password-stdin` from a terminal, and makes
  the login store owner-only after the login.

## 0.9.1 — 2026-10-03
### Added
- **Local bench mode** (engine and kit): `GENTAR_BENCH_HOST=local` when the
  arena runs on the bench host itself (a runner on that VM). sbx is called
  directly instead of over SSH, so an adopter needs no SSH account, no
  bench key and no bench secrets: the runner and one repository variable.
  - `SbxBenchHost`: `sh -c` in place of the ssh transport (the same
    quoting), and the coordinator's own pty.
  - `compose.local-bench.yml`: the coordinator runs as the host user, with
    the host's `sbx` binary, state and config, and the workspace root
    mounted at the same paths.
  - `bin/arena` and the kit's `run.sh` layer it and create the workspace
    root first. The kit workflow takes `GENTAR_BENCH_HOST` from a secret or
    a variable and skips the key checks in local mode.
  - `local` is a mode, not a locator, so it is never redacted.

  Proven on a test bench host: `smoke` and `scripted-onboarding` pass end to end,
  with no sandbox left.
- Kit `[stage] git = true` (`gentar/policy.toml`): ship git history into the
  bench for suites that clone their own release tags. `plan.py stage-git`
  gives the staged copy a fresh `.git` from a local clone (history and tags,
  a new config, no remote), so CI's auth header is never copied. A shallow
  checkout is refused. Needed by the own-repo move: kommander-update and
  agent-profile-smoke clone from `$WORKSPACE_DIR/.git`.
### Fixed
- Kit `plan.py`: a `workflow_dispatch` run **on a tag ref** is a dispatch.
  The release rule caught it first, so a drift run of a release planned
  nothing and read "success" with the arena skipped, and a dispatch naming
  suites on a tag was swallowed the same way (claude-playbooks' drift
  monitor). Tag rules now apply to tag pushes only; a dispatch on a tag
  runs phase 2 when `dispatch` is in `[phase2] on`, or the suites it names.
### Changed
- Kit `run.sh --sweep`: judged suites skipped for want of
  `TYPESAFE_API_KEY` are summarised once more at the end of the selection
  (`sweep summary: N judged suite(s) skipped …`), and as a warning
  annotation in GitHub Actions, since a green phase 2 did not run them.
### Security
- **No credential rides into a bench in a subject's git metadata.** gentar's
  own nightly and dispatch cloned private subjects with the token in the
  clone URL, so git saved it in `.git/config`, and the engine copied the
  subject, `.git` included, into benches where agents run with skipped
  permissions (found in the 2026-10-02 design review). The workflow now
  passes the token through env only, as an HTTP header in git's env config,
  which is not saved into the clone. The engine refuses (exit 2, before any
  bench) a subject whose `.git/config` holds a credential or that carries a
  git credential store. Rotate any token that went through the old path.

## 0.9.0 — 2026-09-28
### Added
- **`GENTAR_CI_RUNNER`** (kit): an optional repository or organisation
  variable, a JSON runs-on value such as `["self-hosted", "linux-ci"]`.
  With it set, the kit workflow's bench-free `plan` and `checks` jobs run
  on that runner instead of GitHub-hosted ones. That is for an
  organisation without hosted minutes (agent-realm, September 2026) or one
  that keeps CI in-house. Unset, nothing changes.
  - The resolved runner is in the plan output (`runner=`).
  - `plan.py` refuses a malformed value, any value mentioning `arena` in
    any case (the checks run pull request code, and runner labels match
    case-insensitively), and macOS in `[phase1] os` with the variable set.
  - The workflow refuses an `arena` value itself, before any job is
    scheduled (`ci-runner-refused`); otherwise `plan` would already be
    running the PR's `plan.py` on the bench runner.
  - With it set, a fork's pull request runs nothing, not even the plan: its
    code never reaches a self-hosted runner.
  - The `bench` job is unchanged, on `arena`. The release-gate snippet in
    the docs uses the same expression.
### Changed
- Kit workflow: the "make the runner bench-like" step (`sudo chown` of
  `/usr/local/bin`) runs on GitHub-hosted runners only; on a persistent
  self-hosted runner it would change the host.

## 0.8.1 — 2026-09-27

### Fixed

- **A goal pilot hung `run.sh --check`** (claude-playbooks' first subject
  goal pilot). The dry run started the driver of a suite with no turns and
  waited on an interactive program forever. A goal suite is now UNVERIFIED
  in the dry run: its driver is not started and its assertions are not run,
  since nothing was driven. `--check` accepts it, and the arena proves it.
- **A judged `expect` crashed the dry run** (`KeyError: 'pattern'`, since
  0.7.0). A suite with judged turns is now handled like a goal pilot: not
  started, UNVERIFIED.
- **No dry run can hang on its driver any more.** After its turns, a driver
  still waiting for input (an interactive program behind an unreplayed
  `pick` / `abort`) is ended after a bounded drain, not waited on forever.
- **The kit's pull-request guard covers `pull_request_target`,** so a repo
  on that trigger no longer bypasses the refusal of judged suites.
- `plan.py`: a dead `JUDGED` regex is removed.

### Added

- **The docs standard** (2026-09-26: no release without it):
  - a short README (what, why, how), with the manual moved to
    `docs/reference/`;
  - `docs/tutorials/` (first run, adopting a repo, a judged turn, a goal
    pilot) and `docs/guides/` (deploying an arena, telemetry, run policy
    and releases, measuring a judge, debugging a red run, bench tiers);
  - `examples/`, from a one-step oracle to a full subject, each with its
    own README;
  - AGENTS.md as the entry for agents: adapting, *Deploying an arena*,
    *Before any release*.
  - `coordinator/tests/test_docs_standard.py` holds gentar to it.
- **Kit: `[check] docs`.** `plan.py lint` (so `run.sh --check` and phase 1)
  checks the mechanical half of the standard: files present, README short,
  relative links resolve. It is on in the template's `policy.toml` and off
  when absent, so existing adopters opt in.

## 0.8.0 — 2026-09-26

**Goal pilots and rates.** The judge can drive toward a goal over a closed
set of actions, a judged suite can be judged over N runs, and a soft check
can flag a run without deciding it. Minor bump: the scenario schema gains
`[driver] goal` / `[[driver.actions]]`, `[semantic]` and `[[verify.judge]]`.

### Added

- **Rates over N runs** (step 2b of the semantic-suites design).
  `[semantic] runs` / `pass_rate_min` repeat a judged suite on fresh
  benches. The verdict is passes/N against the minimum. A refusal is exit 2
  at once, and it stops early once the minimum is out of reach. Judged
  suites only.
- **Soft judgments:** `[[verify.judge]]` asks about the final screen after
  reality has passed. Reported only ("judge-flagged"), never the verdict,
  never a rescue. The kit treats such suites as judged.
- **Goal pilots** (step 2a of the semantic-suites design): `[driver] goal`
  plus a closed `[[driver.actions]]` list. The judge picks one action (or
  wait / done / stuck) per poll, via a TypeSafe Choice over what the
  screen allows.
  - An action is taken only on the same confident pick on two polls
    running.
  - The danger gate is checked first, on every poll.
  - Approval is explicit and anchored (`approve = true` plus `on`).
  - There's a loop guard, a step cap and a timeout, and `done` is not a
    verdict.
  - `bin/judge-eval` measures goal fixtures.
  - `goal-demo` is the engine's example.
- **The judge behind a backend interface.** Capability flags `calibrated`
  and `egress` are on every `judge.call` span. An uncalibrated backend is
  refused wherever a threshold decides. The egress policy lives in one
  function (`egress_allowed`, rule B: synthetic only).

### Changed

- The danger and approval patterns move to `gentar/gates.py`, and the goal
  offer to `gentar/goal.py`. Both are pexpect-free, so host-side
  `judge-eval` asks exactly what a run asks.

## 0.7.0 — 2026-09-26

**Semantic turns.** A regex that breaks on rewording can be replaced by a
typed judgment of the screen, under the egress rule. Minor bump: the
scenario schema gains `[scenario] data`, `[judge]` and `[driver.turns.judge]`,
and the kit gains judged-suite rules (AGENTS.md decision 7).

### Added

- **Semantic turns — a judged `expect`** (step 1 of the semantic-suites
  design). `[driver.turns.judge]` asks TypeSafe (`jev-1.13.0`, pinned) a
  yes/no question about the screen, and the turn needs P(yes) >= `p_min`
  on `hold` consecutive polls. It never presses anything, and the danger
  gate is checked first.
  - **Synthetic data only:** `[scenario] data = "synthetic"` is required,
    and anything else is refused (exit 2) before a bench exists.
  - **Only the scrubbed current screen is sent,** and the `judge.call`
    span keeps a hash, not the text.
  - **The key (`TYPESAFE_API_KEY`) stays with the coordinator.** It is
    never forwarded to a bench, and the loader refuses it in
    `credentials` or `pass_env`.
  - **Per-run call and token caps.**
  - **`bin/judge-eval`** measures judged turns against fixture screens.
  - **Kit:** `plan.py` keeps judged suites out of phase 1 and lints for
    fixtures and the synthetic declaration. `--sweep` skips a judged suite
    without the key, and the workflow passes the secret.
  - **`semantic-demo`** is the engine's example.

## 0.6.4 — 2026-09-26

### Fixed

- **A secret cut at its start lost nothing but its head.** The prefix rule
  catches what survives when a window keeps a value's beginning; a TAIL
  window — a failed step's last lines (0.6.3), a report's `…` tail — can
  start inside a secret and keep only its end, which nothing matched
  (an adopter's report) — and a value longer than a window, cut at both ends, keeps
  its middle. Credentials now lose ANY 8+ character piece — head, tail or
  middle — in every form, found in one pass over the text (the value's
  8-grams are indexed and each hit extended along it). One rule in the
  scrubber, so every truncation site is covered, including report tails
  that `bin/redact` only sees rendered.

### Removed

- **The v0.5.0 history store** — superseded by the telemetry destination
  (0.6.0), proven in CI. Gone: `history/`, `bin/history`,
  `compose.history.yml`, the coordinator's history writer and its
  `GENTAR_HISTORY_*` settings, the dashboard's `--history` trends mode, and
  (with this release) the kit's history wiring. The scrubber the writer carried stays, as the
  run's `Redactor`, for everything the export sends. Its data (1,323 spans,
  2 agent turns, 1 tool call) was dumped before removal.

## 0.6.3 — 2026-09-25

### Fixed

- **A failed step now says why.** `BenchHost.exec` returns stdout only
  (assertions match on it), so a failing build's error — on stderr — never
  reached the report: a red suite showed its command and `rc=1` and nothing
  else (claude-playbooks). A failed oracle step now carries the last 40
  lines of its stderr into the report, the span and the failure message,
  redacted like everything else. Passing steps are unchanged.
- **A redacted host or user matches only as a whole token.** Bench user
  `user` redacted the middle of `github.com/someuser/…` in live
  reports (claude-playbooks), and a host `192.0.2.5` would have taken the
  head of `192.0.2.52` (another adopter). A locator is now replaced only where no
  host/user character (`[A-Za-z0-9-]`, or a `.` followed by one) continues
  it on either side — a sentence-final `.` still ends it, `_` ends it, and
  so does any escape right before it (terminal colour codes, `\n`/`\x0a`/
  `\012`/`\u00e9`, `%2F`, `&quot`), which would otherwise hide the value
  behind a letter or digit. Credentials keep plain substring matching.

## 0.6.2 — 2026-09-25

### Fixed

- **After the danger gate fired, the driver's teardown typed into the
  refused prompt.** `abort()` sends Esc and ctrl-c to stop the command, and
  `close()` then sent `exit` + Enter to leave the shell — without knowing
  whether the ctrl-c had landed. On a loaded bench host it had not, and the
  line answered the still-live dangerous prompt: the gate refused, its own
  teardown replied (scripted-danger, v0.6.1 tag run). After an abort the
  driver now sends nothing; it waits for EOF and force-closes the
  transport, which hangs the command up. Pre-existing since the scripted
  driver; 2 of the last 40 gate runs.

## 0.6.1 — 2026-09-25

### Fixed

- **Redaction no longer mistakes every URL for the collector.** The prefix
  rule (any 8+ character head of a value) is for credentials. Applied to
  `GENTAR_OTLP_EXPORT`, its head `http://1` redacted every `http://1…`
  address in a report — a provider route, `127.0.0.1` — and an `https://`
  destination would have redacted every https URL; a bench host's head
  `192.0.2.` did the same to its whole subnet. Reports looked like they
  leaked the collector when they had not (an adopter's report, reproduced with the
  engine's scrubber). A **locator** — a `*_HOST`, `*_USER`, `*_URL`,
  `*_ENDPOINT`, `*_EXPORT` or `*_JUMP` setting whose value is shaped like a
  URL or host — is now replaced in every form of its exact value, and a URL
  also by its host:port and host. Everything else keeps the prefix rule —
  a token-shaped value behind such a name, and a URL that carries a
  credential (user:pass@, a query, a fragment, or a path segment over 12
  characters, as in webhook URLs). A host counts only when shaped like
  one: IPv4, a lowercase dotted name, or a short lowercase label.
- **Every value is now also redacted URL-encoded** (`user%40host`,
  `sk%2Fabc…`) — credentials included; no form matched it before. Trade-off: a locator cut
  mid-value keeps its surviving head, a partial address.

## 0.6.0 — 2026-09-25

**Every run leaves the arena as a trace.** A repo declares a telemetry
destination and the arena forwards everything to it — the organisation's
ClickStack first.

### Added

- **Telemetry destination** (AGENTS.md decision 6): `GENTAR_OTLP_EXPORT` +
  `GENTAR_OTLP_KEY`, both or neither. Set, `compose.export.yml` gives the
  arena's collector an `otlphttp` exporter (queued and retried) fed ONLY by
  an unpublished `otlp/scrubbed` receiver, and the coordinator sends each
  run there as one OTLP trace rooted at `scenario` with every step as a
  child span and the CI identity on the resource. Scrubbed by the history
  store's scrubber before it leaves; transcripts only by length; a bench's
  self-report re-sent scrubbed and joined to the run's trace, its raw copy
  local only; best-effort, never the verdict.
  The kit's `run.sh` refuses one without the other (exit 2) and redacts
  both from published files; `bin/arena` and CI layer the file when the URL
  is set. The kit workflow passes both from repository secrets.
- **The agent as spans**: `agent.session` → `agent.turn` → `agent.tool`
  with real start/end times from the Claude Code transcript and numbers
  only (`gentar.agent.*`) — HyperDX shows where the agent's time went
  without a word of what it said. `agentstats` turns and tools now carry
  timestamps, and tools the turn that called them.

### Changed

- Kit pin `v0.6.0`. Nothing is sent anywhere unless a repo sets both
  settings; an adopter that moves the pin and sets nothing sees no change.

### Fixed

- **A hung bench could crash a run's teardown.** Reading the bench's
  self-report file ran in the run's `finally` outside any guard; when sbx
  hung, the read timed out and the traceback skipped the scenario's end,
  its report and the bench's removal. Now it warns and moves on.
- Refused and quarantined runs now leave a trace too (they used to return
  with their spans unsent), and `bin/arena` refuses half a telemetry
  destination as the kit's `run.sh` does.

## 0.5.0 — 2026-09-24

**History, and the agent's own numbers.** Runs outlive their stack, and an
agent suite finally says what the agent did.

### Added

- **The history store** (`history/`, `bin/history`): one persistent
  ClickHouse per arena host, bound to 127.0.0.1 and reached by arenas over
  the `gentar-history` docker network. Admin / insert-only writer /
  select-only reader, passwords generated on the host and moved only by
  pipe (into a repo's Actions secret, or this Mac's Keychain). The
  identities guard the network edge, not code running on the arena host
  (runners share its user and docker group); that trust is the run
  policy's, as for the bench key. Every run
  also writes its spans there when `GENTAR_HISTORY_URL` is set — scrubbed
  of the bench-host settings and declared credentials, transcripts never
  kept, CI identity attached. Best-effort: a failed write never changes a
  verdict.
- **Agent numbers from the session transcript** (`gentar.agentstats`):
  after each scenario the coordinator reads the bench's Claude Code
  transcripts back and derives turns, tokens (input, output, cache) and
  tool calls (duration, errors), into the arena, history and a new report
  section. Numbers and a closed label set only — a test plants a secret in
  every text field of a fixture and finds it nowhere in the output. Tool
  names outside Claude Code's built-ins become `mcp` or `other`.
- **History dashboard**: `bin/history dashboard` renders trends per suite
  and subject — runs, pass rate, last result, median duration, agent
  tokens, tool calls — from the store, through a tunnel, as the reader.

### Changed

- The run dashboard shows agent turns, tokens and tool calls per run,
  replacing the self-report count that was always empty for real agents.
- **Redaction is one implementation** (`gentar.redaction`), shared by
  `bin/redact` and the history writer, and now also replaces any 8+
  character prefix of a secret: a report's command column or a span's
  detail cap can cut a value, and its head used to survive
  (claude-playbooks, scanning its public artifacts).

### Fixed

- **The dashboard could be made to run a step's output as markup.** Text
  from runs is now escaped, and the embedded data cannot close its
  `<script>` block — the page can be a public artifact someone opens.

## 0.4.2 — 2026-09-23

**Every run leaves a dashboard.**

### Added

- After its suites, `run.sh` renders `gentar/reports/dashboard.html` from
  the run's own ClickHouse before teardown takes it: a verdict per suite
  and every step with duration, status and output, as one self-contained
  file, uploaded with `arena-reports` for phase 2, targeted and floor runs
  alike. Previously the spans died with the stack and a run left a page of
  text. A render failure is reported and skipped — never the verdict,
  never the reports.
- `bin/redact`: before a run's files are published, the values of the
  bench-host settings and of every declared credential are replaced by
  `«redacted:NAME»` — in the dashboard AND the reports. A public repo's
  artifacts are downloadable by any logged-in GitHub user, and GitHub
  masks secrets only in logs; an ssh error naming the bench-host, or a step
  echoing a token, used to reach the report artifact as-is. A dashboard
  that cannot be redacted is not published.
- The dashboard shows an agent's screen transcript only by its length; it
  stays in the run report for the fix loop.

### Changed

- The kit's policy template warns that `[phase1] setup` applies to every
  `os` leg: Go 1.21 builds binaries current macOS refuses ("missing
  LC_UUID load command") — claude-playbooks, first macOS run.

## 0.4.1 — 2026-09-23

Queued kit feedback from claude-playbooks, released on gentar's schedule.
No schema or exit-code change; everything new is opt-in except the guard.

### Added

- **An sbx bench-host with stored secrets is refused** (exit 2, before any
  bench exists). Every sbx sandbox carries `proxy-managed` placeholders for
  the common provider keys and a token-shaped fake `GH_TOKEN`, and sbx's
  credential proxy swaps in a real value for any service with a stored
  secret — so one `sbx secret set` on a shared host would hand that key to
  every suite there, whatever credential group the engine forwarded
  (claude-playbooks, measured on a bench host: placeholders present, no secrets
  stored). The guarantee now holds by construction, not by host state.
  sbx 0.39 cannot turn the injection off per sandbox; an arena that uses sbx
  secrets on purpose sets `GENTAR_SBX_SECRETS=allow`. Only a count is
  reported, never the listing. New `BenchHost.preflight()` hook.
- **`TEMPLATES` in `hooks.py`**: a suite whose bench template supplies a
  tool the dry-run host lacks is `UNVERIFIED (template …)` unless the
  repo's stager installs the real tool; a stager that raises is a failure.
  Undeclared templates run as before.
- **`[phase1] os`**: run the bench-free checks on `macos-latest` too (the
  default stays `ubuntu-latest`). GitHub-hosted labels only — the checks
  job runs PR code. On macOS it is the dry-run on macOS userland, which
  finds real bugs (bash 3.2 silently sources nothing from `source <(…)`),
  not a macOS bench.

### Changed

- The kit README says benches carry placeholder keys: pick a credential by
  the declared group's variables, never by presence (a presence test sent
  the placeholder to the real API and got a 401).
- The checks job's bench-like step is OS-aware (`root:wheel` on macOS) and
  only touches `/usr/local/{bin,sbin}`.

## 0.4.0 — 2026-09-23

**The run policy.** Which suites run when is decided once, at adaptation,
and then automated — a policy shaped with the first adopter
(claude-playbooks):

- **Phase 1** on every pull request and every push to the default branch:
  bench-free checks on a GitHub-hosted runner (`gentar/run.sh --check`),
  plus a floor of cheap suites on the bench for pushes — and for PRs only
  when the policy allows PR code on the self-hosted runner.
- **Phase 2**, the full regression, only on a dispatch, the `arena` tag or
  a `v*-rc*` tag, as the job `arena / phase2`.
- **A release is gated**, not tested after: `gentar/release-gate.sh <sha>`
  refuses unless that exact commit has a green `arena / phase2`.

No change to the scenario schema or the exit-code contract. What changes is
the kit, which is why this is a minor bump.

### Added

- `gentar/policy.toml` (the subject's) and `gentar/plan.py` (the kit's, its
  only reader). `plan` maps an event to `checks` / `bench`
  (`none`·`targeted`·`phase2`) / `suites`; an unknown key, trigger or suite
  is refused with exit 2, never defaulted. Without a policy.toml the kit
  behaves as 0.3.x did. `gentar/run.sh --plan` shows it for any event.
- `gentar/run.sh --check` — stage the engine, lint the adaptation (a flat
  credential list holding an endpoint; a kit file that differs from the
  pinned engine's copy — the workflow and release gate may be absent, for a
  central-dispatch subject or one that never releases), dry-run every suite.
  Exit 0 clean · 1 a check failed · 2 a refusal (bad policy, an untrusted
  host), a refusal winning. Usage and configuration errors across the kit
  now exit 2 as the contract says: `run.sh` with no scenario (it exited 1
  or 127), `release-gate.sh` without `GITHUB_REPOSITORY`, and `dryrun.py` /
  `plan.py` without an engine or a TOML parser (they exited 1). A fork's PR, which gets no
  secrets and so cannot stage a private engine, is a named skip.
- `gentar/release-gate.sh` — names what it found when it refuses: a failed
  phase 2, a cancelled one, or a run GitHub cancelled before any job
  started. Optional `[phase2] max_age_days`, compared in seconds (a pass
  7 days 23 hours old is refused by a 7-day limit). With
  `release_gate = false` it always passes, even when the API cannot answer.
- `gentar/hooks.py` — the dry-run hooks (`prepare()`, `HIDE_FROM_PATH`,
  `SKIP_STEP_SUBSTR`) move out of `dryrun.py`, so every kit file can stay
  byte-identical to the kit.

### Changed

- **The kit workflow** is built around a `plan` job on ubuntu-latest; the
  `checks` job is GitHub-hosted too, and only the `bench` job is
  self-hosted. It runs only when the plan asks and never for a fork's PR
  (checked from GitHub's context, not from the PR's files). It triggers on
  pushes to every branch, since only the planner knows which one is the
  default (main, master, trunk…); anything else plans to nothing. Host ports and
  the budget cap come from repository variables, so the file needs no
  edits. So does the engine ref: `vars.GENTAR_REF` overrides `run.sh`'s pin
  on every event, which is how an adopter proves an untagged engine in CI
  before it is released (claude-playbooks: the pin cannot be edited without
  failing `--check`, and a dispatch only exists once the workflow is on the
  default branch).
- **Arenas of one repo are serialised on the host, not by GitHub.** A
  repository-wide concurrency group CANCELS a pending run when a newer one
  queues, so phase 2 and keyword runs were silently dropped behind ordinary
  main pushes (claude-playbooks, observed) — and even a per-ref group drops
  a phase 2 dispatched on main behind the next main push. Now only a pull
  request's runs share a group (a newer push supersedes an older one);
  every other run has its own and is never dropped. `run.sh` takes a host lock
  per `arena-<subject>` — flock, or a mkdir lock with stale-holder
  detection on macOS — and a later run waits, saying for whom. Locks live
  in a shared, non-sticky `gentar-locks/` directory, so any runner user
  can clear a dead run's lock; one it cannot remove is named with the
  command to remove it, never hung on. Shared means advisory between local
  users, not a way to redirect this one's writes: a symlinked lock root or
  lock file is refused, the lock file is created with O_EXCL, and holder
  notes are written to a temp file and renamed into place (claude-playbooks).
  A mkdir lock with no readable holder note that is over a minute old — a
  run killed between creating it and writing the note — counts as stale. The
  `--down` never tears down an
  arena another live run holds.
- The workflow's bench-key guard treats a whitespace-only secret as blank,
  agreeing with `run.sh` (claude-playbooks).
- **The dry-run describes a bench, not its host** (claude-playbooks, first
  CI run of `--check`). `prepare()` runs only for suites with a step it
  stands in for (a `SKIP_STEP_SUBSTR` match; a repo declaring none keeps
  prepare-for-every-suite) — its build no longer shadows what an unrelated
  suite installs. And a host whose system install dirs are writable (a
  hosted runner's `/usr/local/bin`, an Intel Mac's) is warned about locally
  and refused in CI: an install there writes outside the scratch home and
  passes or fails for the host's reasons. The kit's `checks` job makes the
  hosted runner bench-like (system bin dirs root-owned, 0755) first.
- `dryrun.py` reports an UNVERIFIED-only suite without failing when run by
  `--check`: those turns need the arena, and a check that always fails is
  a check people learn to ignore.

### Fixed

- The kit README claimed the dashboard shows "the agent's own telemetry".
  No agent CLI writes the self-report relay, so that panel is empty for an
  agent suite; the sentence now says so (claude-playbooks).

### Upgrading from 0.3.x

1. Re-copy `run.sh`, `dryrun.py`, `plan.py`, `release-gate.sh` and the
   workflow from the `v0.4.0` kit. Do not edit them.
2. Move your `prepare()` / `HIDE_FROM_PATH` / `SKIP_STEP_SUBSTR` into
   `gentar/hooks.py` (start from the kit's).
3. Write `gentar/policy.toml` (start from the kit's): the floor, whether a
   PR may use the bench, any `[phase1] setup` toolchain.
4. Port pins you had in the workflow become repository variables
   `GENTAR_CLICKHOUSE_HOST_PORT` / `GENTAR_OTLP_HOST_PORT`; `GENTAR_FLOOR`
   becomes `[phase1] floor`.
5. Add `gentar/release-gate.sh` as the first job of your release workflow.
6. `gentar/run.sh --check` must say `check: clean`.

## 0.3.1 — 2026-09-23

Fixes only, from the first adopter's re-adaptation to 0.3.0
(claude-playbooks) and one gap of the engine's own. No change to the
scenario schema or the exit-code contract; an adopter re-copies the kit.

### Fixed

- **A cancelled CI job left its bench sandbox on the shared bench-host.**
  The coordinator removes its sandbox when a scenario ends; a job
  cancelled mid-bench never gets there, and teardown only *reported*
  strays. CI now gives every job its own `GENTAR_NAME_PREFIX`
  (`g<repository_id>-<run_id>-a<attempt>-<job><index>`: GitHub promises
  run ids unique only within a repository) and teardown runs the new
  `bin/bench-reap`, which removes exactly the sandboxes and workspaces
  whose whole name is that prefix plus the coordinator's run-id shape —
  including a workspace whose sandbox was never created, since sbx pushes
  before it creates. `…-123-…` never matches `…-1234-…`; attempt 2 never
  reaps attempt 1; the unscoped default prefix is refused. It takes the
  bench settings from `docker compose config` — what compose resolved
  for the coordinator, `.env` interpolation, comments and relative paths
  included — and falls back to the shell only without compose. In the kit,
  `gentar/run.sh --down` reaps when the prefix is set and does not touch
  the bench-host when it is not (every local run). Proven by SIGKILLing a
  live coordinator mid-bench and reaping the stranded sandbox, with a
  same-shaped decoy left untouched.
- **`GENTAR_NAME_PREFIX` never reached the coordinator.** The compose file
  did not forward it, so the knob in `.env.example` did nothing. It is
  forwarded now, and an empty value reads as the default. On the sbx
  tier (the only one whose sandbox NAME starts with it), a prefix sbx
  cannot use in a name (CI embeds the GitHub job id, which may hold `_`)
  is refused with exit 2 before any bench exists, rather than failing
  every create; it is not mapped, since `a_b` and `a-b` would then share
  a prefix and reap each other's benches. (claude-playbooks.) So is one
  over 41 characters: sbx rejects a name over 64 (measured; its help does
  not say) and the run id appends 23.
- **`bin/arena`'s bench-key check did nothing on macOS.** It read the
  key path compose resolved with a BRE using `\|`, which BSD sed does not
  support, so it matched nothing and fell back to the shell variable: a
  bad path set only in `.env` reached Docker's mount error instead of the
  exit-2 refusal that names it. Now `sed -E`.
- **The dashboard read the wrong ClickHouse** when an adopter had moved
  the port: it defaulted to 8123 and ignored `GENTAR_CLICKHOUSE_HOST_PORT`
  — on a host where another arena holds 8123, it rendered *that* arena.
  It now follows the host port unless `GENTAR_CLICKHOUSE_URL` is given.
- **The dashboard could not run on a host.** Its default output was
  `/out/dashboard.html`, the compose container's mount; run on a host
  there is no `/out`, and a non-root user cannot create one. Outside the
  container it now writes `dashboard/out/dashboard.html` — the same
  place the container's mount lands — and the kit's printed command
  passes `--out gentar/reports/dashboard.html`.
- **The dashboard logged an HTTP 404 on start.** That is ClickHouse's
  unknown-table answer while the arena is still creating its schema; it
  now says it is waiting.

### Kit

- `GENTAR_KEEP_ARENA=1` prints `gentar/run.sh --down` instead of two raw
  docker commands, and the dashboard command to watch the run — with the
  ClickHouse port compose actually published, so a port moved only in the
  arena's `.env` is not printed as 8123.
- The kit README documents the dashboard (it was undiscoverable from an
  adopter's repo), and no longer says the subject name lives in `run.sh`.
- The workflow's cost comment no longer calls its concurrency group
  per-ref; it is one per repository.
- `HIDE_FROM_PATH` covers the second reason to hide a name: a host tool
  the subject CALLS that a bench does not have.
- Documented: a tag push runs the tagged commit's workflow even before it
  is on the default branch, which is how an adoption PR gets a CI arena
  before merge.
- `GENTAR_REF` pins `v0.3.1`.

## 0.3.0 — 2026-09-23

The first real adoption. claude-playbooks adapted gentar v0.2.0 into a
repo it actually ships, ran it in CI, and patched a dozen kit defects in
its own copy — patches it would have had to re-apply on every engine
bump. Every one is fixed here, and each was reproduced before it was
fixed. Three of them could make a result lie.

Also ships two changes that were reviewed as their own PRs but never
tagged on their own: pull-request narrowing (#34) and a dry-run that
works on the python an adopter actually has (#35).

### Fixed — results that could lie

- **A cancelled run reported success.** Signal traps tore down and then
  *returned*, so bash resumed the script: the next suite started against
  a torn-down arena and the run ended with status 0. A CI cancel is a
  SIGTERM to the shell, so a cancelled run read as a pass. INT and TERM
  now exit 130/143, in `bin/arena` and the kit. (Earlier signal tests
  signalled the whole process group, where the child dies with 130 and
  hides it.)
- **The dry-run could modify the pilot's machine.** One scratch home was
  shared across suites and PATH fell through to the real one, so after
  an uninstall suite, the next suite ran the pilot's *installed* CLI —
  which created launchers in the real `~/.local/bin`. Every suite now
  gets a fresh home, and runs on a PATH sealed against the subject's own
  executables: whatever `prepare()` installed is hidden automatically,
  `HIDE_FROM_PATH` adds the rest.
- **A declared credential was dropped silently.** A flat
  `["ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"]` means *either one*;
  the token won alone and the URL never reached the bench, surfacing as
  "Invalid API key". Forwarding is unchanged (only the winning group
  travels), but the engine now names a set-but-dropped credential in the
  log and in a new report **Warnings** section.

### Fixed — adoption that could not work

- **No adopter's CI could have run.** The kit workflow never passed
  `GENTAR_BENCH_HOST`/`GENTAR_BENCH_USER`, and the engine has shipped no
  bench-host since 0.1.0. They now come from repo secrets, and the
  workflow refuses an unset or placeholder host, or an unset
  `BENCH_SSH_KEY`, before staging anything.
- **A blank bench key passed every check.** `printf '%s\n'` of an unset
  secret writes a one-byte file that passes `-r` and `-s`, then fails at
  ssh. The key must now be non-blank.
- **The subject name was wrong in a git worktree** — it came from the
  directory, which a worktree names after the branch. It is now read from
  the scenarios' `subject =` and refuses the template's `REPLACE-ME` or
  scenarios that disagree. `GENTAR_SUBJECT` overrides.
- **Parsing a `key` driver turn needed pexpect**, so such suites failed to
  load in the dry-run on a host without it. The key vocabulary moved to a
  leaf module.

### Fixed — correctness and noise

- The frozen version used `git describe --tags`, which returns the nearest
  tag of any kind — the floating `arena` trigger could become the version.
  Now `--match 'v*'`.
- Switching `GENTAR_REPO_URL` to a fork with its own same-named tag failed
  the fetch, reported as "GENTAR_REF not found". Now fetched with `--force`.
- The workflow's concurrency group was per-ref while every run shares one
  compose project and one set of ports. Now constant per repository.
- `--review` listed every file under `cmd/` — a Go CLI's implementation,
  27 names burying one real gap. Candidates are now files with the
  executable bit, plus `bin/`.
- The kit ignores `__pycache__/` and `*.pyc`; dry-run scratch homes of
  passing suites are deleted (the old dry-run leaked one per run).

### Changed — security

- The kit workflow's `pull_request` job runs only PRs whose head is in the
  same repository. On a **public** repo that is not enough on its own — a
  fork can add its own workflow aimed at the self-hosted runner — and the
  workflow, both kit READMEs and `AGENTS.md` now say so: require approval
  for all external contributors, or drop the trigger.

### Added

- **A pull request can narrow its own arena run.** A `gentar: <suites>`
  line in the PR body picks the suites; `GENTAR_FLOOR` (a repo variable)
  names suites that run whatever the body says. The bench-host is one
  shared machine, so without this a README typo and an install-path
  rewrite cost the same wall-clock — and an expensive tier that makes
  every PR slow is a tier people stop running.

  **Declared, not inferred.** A rule that reads the diff and picks for
  you fails by silently excluding the suite that mattered: a green PR
  that never tested the change, which is the one outcome this engine
  exists to refuse. A human narrowing on purpose is visible in the PR and
  reviewable like any other claim in it. The floor means a too-narrow
  pick costs coverage on the slow tier, never on the fast guard rails,
  and only pull requests narrow — the default branch and `v*` tags run
  everything, so nothing a PR skipped stays skipped.

  A suite name is `[A-Za-z0-9._-]`; anything else on that line is
  refused with exit 2 before a bench is spent. A PR body is text a
  stranger can write, and it reaches the runner through step `env`,
  never `${{ }}` interpolation into the script body.

- The dry-run runs on python 3.9/3.10 with `tomli` (the same parser
  as stdlib `tomllib`, under its pre-stdlib name), and says exactly what
  to install when neither is present.
- `gentar/run.sh --sweep` — every suite whose credentials are present,
  decided by the engine's own grouping; the rest skipped by name.
- `gentar/run.sh --down` — tear down this subject's arena; the project
  name is derived in one place.

`AGENTS.md` gains the credential-grouping rule, the public-repo warning
for decision 2, the three required CI secrets, and "a local pass is not a
CI pass". No schema or exit-code change: a suite written against 0.1.x
runs unchanged.

## 0.2.0 — 2026-09-23

Adaptation is a process, and this release adds the part that was missing:
a way to notice when a repo has outgrown its suites.

### Added

- **`gentar/run.sh --review`** in the adoption kit. Lists what the repo
  ships that no suite mentions, and the diff since the scenarios last
  changed. Needs no engine, no Docker and no bench; it reports and
  stops, never failing and never writing.

  The case it exists for has no failure of its own: a repo grows a
  command or an install step, the existing suites still pass because
  they never mentioned it, and the board stays green while coverage
  decays. Running the suites cannot catch that — someone has to look.

  It deliberately stops short of deciding. A gap is a question, not a
  defect: some deserve a suite and some never will, and telling them
  apart needs someone who has read the repo. `AGENTS.md` carries the
  agent's half of that job, including the check's blind spot — it
  compares names, so a behaviour change inside a file a suite already
  mentions does not show up.

### Changed

- `AGENTS.md` gains a "Reviewing an adaptation" section, which also
  names the distinction the word "refresh" obscures: **the arena cannot
  go stale** — it is rebuilt every run, every container is `--rm`, and
  benches are disposable. Only the adaptation drifts.
- The kit's `GENTAR_REF` default moves to `v0.2.0`.

No schema or exit-code change: a suite written against 0.1.x runs
unchanged.

## 0.1.1 — 2026-09-23

Post-release fixes. No schema or exit-code change: a suite written
against 0.1.0 runs unchanged.

### Added

- **LICENSE** (MIT). 0.1.0 shipped without one — the file landed after
  the tag was cut — so the version adopters pin carried no terms. That
  is the reason this release exists.
- Refusal-path coverage in the test suite. Three of the defects found
  reviewing 0.1.0 had shipped past a fully green board because no gate
  suite ever took a refusal path; `RefusalPathCoverageTest` now runs the
  real coordinator for the name-level refusals with the bench factory
  booby-trapped, so "refused before any bench exists" is asserted
  rather than assumed (tests 54 → 57).

### Changed

- The nightly and dispatch jobs no longer clone subject repos by
  hardcoded owner. The list comes from the repo variable
  `GENTAR_NIGHTLY_SUBJECTS` (`owner/repo[:full]`, `:full` meaning clone
  with history and tags); unset means a subjectless run, which is the
  right default for a fork that has named no subjects.
- That variable reaches the job through step `env` rather than `${{ }}`
  interpolation, so its value cannot reach the shell parser.
- The adoption kit's default engine pin moves to `v0.1.1`.

## 0.1.0 — 2026-09-22

First release. The arena runs standalone: one compose file, four bench
tiers, 22 suites, exit code as the verdict.

### End-to-end test runner

- Compose-native arena — coordinator, ClickHouse, otelcol and dashboard
  in one `docker-compose.yml`. Benches are not compose services: the
  coordinator mints one per run and destroys it.
- Declarative TOML scenario schema v1 — subject, bench tier, template,
  credentials, `[oracle] steps`, `[driver] turns`, `[budget]`, and
  `[[verify.files]]` / `[[verify.commands]]` assertions.
- Exit code is the verdict: `0` pass, `1` fail, `2` usage/config
  refusal. Refusals (unknown scenario, missing credential, over-budget)
  happen before any bench is created.
- Four bench tiers behind one interface: `sbx` Docker Sandboxes microVMs
  (default, nested Docker per bench), `tart` macOS VMs, `osb`
  OpenSandbox containers driven entirely over HTTP/WebSocket, and
  `daytona` cloud sandboxes over an expiring-token ssh gateway.
- Deterministic bench templates — `bench-template/build.sh` snapshots a
  template with the agent CLI pinned by `bench-template/VERSION`; the
  `bench.create` span records template tag and image digest.
- Telemetry: every step is an OTel span in ClickHouse with 14 provenance
  attributes, plus a `latest_scenario_status` view. Software inside a
  bench can self-report OTLP that joins harness spans on `run_id` in one
  SQL query.
- Stateless dashboard — `docker compose run --rm dashboard` renders one
  self-contained HTML file of verdicts with span drill-down.
- Guards in the engine, not in forge features: a budget guard
  (`GENTAR_BUDGET_CAP` against each scenario's declared spend,
  accumulated from past runs' spans) and a flake quarantine
  (`GENTAR_QUARANTINE`) that skips rather than fails.
- `bin/arena` — the local entry point that cannot strand a stack. Every
  service starts as a one-off `compose run -d --rm` for daemon-level
  `AutoRemove`, `compose.rm.yml` makes the ClickHouse volume anonymous,
  and a trap tears the project down on every exit path. `bin/arena gc`
  collects arenas stranded by older runs.

### Reviver

- Every terminal outcome — pass, fail and refusal alike — writes
  `out/report-<run_id>.md`: header table, reproduce command, every step
  with its exit code and output tail, every assertion with what it
  expected and what reality showed, the pty transcript when a driver
  ran, and the summary.
- Reports carry credential **names**, never values, and are safe to hand
  to an agent or a human. Writing one is best-effort and can never
  change a verdict.

### Pilot simulator

- pty driver over the bench's terminal with scripted turns: `answer`,
  `expect`, `pick` (❯-cursor picker navigation), `key` (raw key events,
  optionally anchored to a screen and paced), `abort`.
- Cell-model screen reconstruction — the driver replays the pty stream
  through a terminal cell model rather than tailing bytes, because a
  diff-rendering TUI re-sends only changed cells. Unit-tested in
  `coordinator/tests/test_render.py`, which runs in the coordinator
  image build.
- Danger gate — the driver aborts rather than approving a prompt whose
  command matches the destructive pattern. Enforced by the
  `scripted-danger` gate suite, not by documentation.
- Runtime credential injection, never baked. Declared entries are
  alternatives and a list entry is an all-of group, so a token without
  its endpoint refuses (exit 2) instead of starting a misconfigured
  bench. Only the winning group is forwarded. Any Anthropic-protocol
  endpoint works.
- `agent-pty-smoke` — a real `claude-code` TUI driven through its whole
  first run (theme, declining the sandbox's placeholder key, confirm
  footer, intermittent security notes, trust folder,
  bypass-permissions) and a task; the verdict is a byte-exact `cmp` of
  the file, never the agent's reply.
- `agent-smoke` — the headless real-agent path, provider-agnostic, with
  an optional cheaper-model pin forwarded via `pass_env`.
- `agent-profile-smoke` — a real agent running under a configuration
  install pinned to the newest release tag, so the ref under test is
  never its own tool; triple reality verdict.

### Infrastructure

- 22 suites: 20 TOML files plus the `smoke` and `smoke-fail` built-ins,
  covering bench lifecycle, the four substrates, template pinning,
  telemetry join, budget refusal, driver mechanics, the danger gate,
  three real-agent tiers, subject install/update/lock suites, a real
  deployed service inside a bench, and docs-honesty for two subjects
  including this repo.
- CI tiers in `.github/workflows/gentar.yml`: a six-suite PR gate;
  keyword tags (`arena`, `arena-<scenario>`, `v*`) that run the gate at
  any commit; a nightly subject sweep behind the budget cap; and
  `workflow_dispatch` at an arbitrary engine and subject ref.
- Release proof — a `v*` tag runs the full gate, and a guard fails the
  job if the tag does not equal `v$(cat VERSION)`.
- Adoption kit — `subject-template/` is a copyable `gentar/` directory
  (commented scenario, runner, bench-less dry-run replay, workflow) with
  the contract in `docs/subject-integration.md`. Subjects mount, never
  bake.
