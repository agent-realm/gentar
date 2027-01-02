"""Run loop: one scenario, one sandbox lifetime, verdict from reality.

The run itself is a TWO-ROW scenario span (gauntlet policy, ported):
a `running` row opens it, the terminal row carries status/duration and
the full provenance attrs — stamped on BOTH rows, because the terminal
row is the one a duration-comparison query selects. Exit code is the
verdict: 0 pass · 1 fail · 2 usage/config refusal · 3 the arena itself
failed on every attempt (gentar.faults); a quarantined suite exits 0 and
its report and span say skip. Dispatches Python
builtins (smoke) and TOML scenarios (oracle runner)."""

import os
import re
import shlex
import time
from pathlib import Path

from gentar.benchhost import BenchHost, BenchHostError, make_bench
from gentar.config import Config
from gentar.faults import ATTEMPTS, EXIT_FAULT, PAUSE, ArenaFault
from gentar.oracle import run_oracle, subject_dir
from gentar.provenance import run_attrs
from gentar.report import RunReport
from gentar.scenarios import REGISTRY, known_names
from gentar.spans import Spans, agent_rows, exporting, new_run_id
from gentar.toml_scenario import (TomlScenario, credentials_satisfied,
                                  dropped_credentials, satisfied_group,
                                  load_dir)

# Subject label for subjectless builtins/scenarios: the arena itself.
ARENA_SUBJECT = "arena"


class RunError(RuntimeError):
    pass


# A credential in a subject's git metadata: a user:password (or token) in a
# remote URL, an http.extraheader (actions/checkout's auth header), or a
# credential store file. The engine copies the subject, `.git` included,
# into the bench, where agents may run with skipped permissions.
# Any user info in an http(s) URL: `user:pass@`, `token@` (GitHub accepts a
# bare token as the user), `:token@`, `token:@`, in a remote or in a
# `[url "..."]` insteadOf header. For other schemes only a password counts:
# `ssh://git@host` is a user name, not a secret.
_CRED_IN_URL = re.compile(r"https?://[^/\s\"']*@|[a-z][a-z0-9+.-]*://[^/\s@:\"']*:[^/\s@\"']+@",
                          re.IGNORECASE)
_CRED_KEYS = re.compile(r"^\s*(extraheader|cookiefile)\s*=|x-access-token|authorization:",
                        re.IGNORECASE | re.MULTILINE)
# An env var name, as the kit passes them in GENTAR_REDACT_NAMES.
_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def subject_credential_problems(subject_dir: str) -> list[str]:
    """Why this subject must not be copied into a bench: a credential in
    its .git/config, a reflog or a .git-credentials file. Names the file
    and the kind, never the value. A worktree's `.git` pointer file is not
    a directory and holds no config."""
    out = []
    gitdir = os.path.join(subject_dir, ".git")
    configs, reflogs = [], []
    if os.path.isdir(gitdir):
        # Every git config the copy carries: the repo's, each submodule's
        # (.git/modules/**/config) and each worktree's config.worktree. And
        # every reflog (logs/**, theirs too): `git pull <url with a token>`
        # writes the URL, token included, into logs/HEAD (git 2.50 does).
        for root, dirs, files in os.walk(gitdir):
            if "logs" in os.path.relpath(root, gitdir).split(os.sep):
                # inside a reflog tree `objects` or `lfs` is a branch
                # namespace, never pruned (Codex on #92)
                reflogs += [os.path.join(root, f) for f in files]
            else:
                dirs[:] = [d for d in dirs if d not in ("objects", "lfs")]
                # FETCH_HEAD records the last fetch's URL too (agy on #92)
                reflogs += [os.path.join(root, f) for f in files if f == "FETCH_HEAD"]
            # by name, wherever it sits: a submodule named `logs` keeps its
            # config checked as a config (agy on #92)
            configs += [os.path.join(root, f) for f in files if f in ("config", "config.worktree")]
    for log in sorted(reflogs):
        try:
            with open(log, encoding="utf-8", errors="replace") as fh:
                found = bool(_CRED_IN_URL.search(fh.read()))
        except OSError as exc:
            out.append(f"cannot read {log} to check it for credentials: {exc.strerror}")
            continue
        if found:
            out.append(f"{log} has a credential in a URL (a reflog entry: a pull or "
                       f"fetch from a credentialed URL)")
    for config in sorted(configs):
        try:
            with open(config, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError as exc:
            out.append(f"cannot read {config} to check it for credentials: {exc.strerror}")
            continue
        if _CRED_IN_URL.search(text):
            out.append(f"{config} has a credential in a URL (a remote or an insteadOf)")
        if _CRED_KEYS.search(text):
            out.append(f"{config} has an auth header, token or cookie file "
                       f"(http.extraheader / http.cookieFile)")
    for name in (".git-credentials", os.path.join(".git", "credentials")):
        if os.path.exists(os.path.join(subject_dir, name)):
            out.append(f"{os.path.join(subject_dir, name)} exists (a git credential store)")
    return out


def _write_report(report: RunReport, cfg: Config) -> None:
    """Best-effort, like all artifacts: a report failure must never
    change the verdict. Empty report_dir disables writing."""
    if not cfg.report_dir:
        return
    try:
        path = report.write(cfg.report_dir)
        print(f"report: {path}")
    except Exception as exc:
        print(f"warn: report write failed (non-fatal): {exc}")


# (name, winning dir, hidden dir) notes already printed: _resolve runs more
# than once per suite, and one note per pair is enough.
_SHADOW_NOTED: set[tuple[str, str, str]] = set()


def _builtin_clash(name: str, cfg: Config) -> str:
    """The scenarios dir holding a TOML suite with a builtin's name, or ""."""
    for d in cfg.scenarios_dirs:
        if (Path(d) / f"{name}.toml").is_file():
            return str(d)
        # File by file: one broken TOML must neither block the builtin nor
        # hide a valid clash in a sibling file (Codex on #90).
        for f in sorted(Path(d).glob("*.toml")):
            try:
                if TomlScenario(f).name == name:
                    return str(d)
            except Exception:       # a broken TOML is not this run's problem
                continue
    return ""


def _resolve(name: str, cfg: Config) -> tuple:
    """-> (callable(bench, run_id, spans) -> summary, TomlScenario | None)"""
    if name in REGISTRY:
        # A subject's own `smoke` used to run the engine's self-test instead,
        # silently (review A5): refuse the name, never pick one quietly.
        clash = _builtin_clash(name, cfg)
        if clash:
            raise RunError(f"scenario {name!r} in {clash} has the name of an engine "
                           f"builtin ({', '.join(sorted(REGISTRY))}); rename it")
        return REGISTRY[name], None
    found = [(d, load_dir(d)) for d in cfg.scenarios_dirs]
    hits = [d for d, tomls in found if name in tomls]
    if hits:
        scenario = dict(found)[hits[0]][name]
        for other in hits[1:]:
            if (name, hits[0], other) not in _SHADOW_NOTED:
                _SHADOW_NOTED.add((name, hits[0], other))
                print(f"note: scenario {name!r} from {hits[0]} hides the one in {other}")
        return (lambda bench, run_id, spans, subject="arena",
                report=None: run_oracle(
            scenario, bench, run_id, spans, cfg, subject=subject,
            report=report)), scenario
    raise RunError(f"unknown scenario {name!r}; known: {', '.join(known_names(cfg))}")


def _spent_so_far(spans: Spans) -> int:
    """Units already burned by past runs, accumulated from spans.
    Best-effort like all telemetry: unreadable == 0."""
    if spans.client is None:
        return 0
    try:
        result = spans.client.query(
            "SELECT toUInt64OrZero(JSONExtractString(attrs, 'tokens')) "
            "FROM {db}.spans WHERE step='budget.spend'".format(
                db=spans.cfg.clickhouse_db))
        return sum(int(v) for v in result.result_columns[0])
    except Exception:
        return 0


# Where Claude Code keeps session transcripts: <config dir>/projects/<cwd>/
# <session>.jsonl, the config dir being ~/.claude or a playbook's own.
_TRANSCRIPTS = ("find \"$HOME\" -maxdepth 7 -path '*/projects/*' -name '*.jsonl' "
                "-size -20M 2>/dev/null | head -20")


def _collect_agent_stats(bench: BenchHost, run_id: str, spans: Spans,
                         subject: str, name: str, report) -> None:
    """Numbers from the agent's session transcript(s), if an agent ran:
    tokens, turns, tool calls — into the arena, the export and the report.
    The transcript text is read into memory here and dropped; agentstats
    returns numbers and labels only. Best-effort, never the verdict."""
    try:
        rc, listing = bench.exec(run_id, _TRANSCRIPTS, timeout=60)
        paths = [p for p in listing.splitlines() if p.strip()] if rc == 0 else []
        if not paths:
            return
        texts = []
        for p in paths:
            rc, text = bench.exec(run_id, f"cat {shlex.quote(p)}", timeout=120)
            if rc == 0:
                texts.append(text)
        from gentar.agentstats import extract
        turns, tools, totals = extract(texts)
        del texts
        if not turns:
            return
        agent_rows(spans, subject, run_id, name, turns, tools)
        report.agent_stats = totals
        spans.emit(subject, run_id, name, "agent.stats", "pass",
                   attrs={k: str(v) for k, v in totals.items()},
                   detail=f"{totals['turns']} turns, {totals['tool_calls']} tool calls, "
                          f"{totals['input_tokens'] + totals['output_tokens']} tokens")
    except Exception as exc:
        print(f"warn: agent stats not collected (non-fatal): {type(exc).__name__}")


def _relay_agent_spans(bench: BenchHost, run_id: str, spans: Spans,
                       cfg: Config, subject: str, name: str) -> None:
    """Ship the bench's self-report drop file (OTLP/HTTP-JSON at
    $WORKSPACE_DIR/gentar-otlp.json, if any) to otelcol. Best-effort,
    like all telemetry: a missing file is normal (most scenarios don't
    self-report); a failed relay warns and moves on. It runs in the run's
    `finally`, so NOTHING here may raise: a bench that hangs (the read times
    out) once escaped and skipped the scenario's end, report and teardown.
    A scenario with `[verify] self_report = true` has relayed it already, as
    an assertion (gentar.selfreport): never twice."""
    from gentar import selfreport
    if run_id in selfreport.RELAYED:
        selfreport.RELAYED.discard(run_id)
        return
    try:
        rc, out = bench.exec(
            run_id, "cat \"$WORKSPACE_DIR/gentar-otlp.json\" 2>/dev/null")
    except Exception as exc:
        print(f"warn: agent self-report not read (non-fatal): {type(exc).__name__}")
        return
    if rc != 0 or not out.strip():
        return
    # The copy that may leave the arena goes scrubbed, through its own door;
    # the raw file below reaches the local ClickHouse only.
    spans.otlp.relay(subject, run_id, out)
    try:
        import urllib.request
        req = urllib.request.Request(
            f"{cfg.otlp_endpoint}/v1/traces",
            data=out.encode(), method="POST",
            headers={"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
        spans.emit(subject, run_id, name, "otlp.relay", "pass",
                   attrs={"endpoint": cfg.otlp_endpoint},
                   detail=f"relayed {len(out)} bytes of agent self-report")
    except Exception as exc:
        print(f"warn: agent self-report relay failed (non-fatal): {exc}")


def run(name: str, cfg: Config | None = None) -> int:
    """Run one scenario; every terminal path — pass, fail, refusal,
    quarantine — then flushes its trace (best-effort, never the verdict)."""
    cfg = cfg or Config()
    runs, rate_min = _rate_plan(name, cfg)
    if runs <= 1:
        return _run_past_faults(name, cfg)
    return _run_rate(name, cfg, runs, rate_min)


def _run_past_faults(name: str, cfg: Config) -> int:
    """One run, tried again on a fresh bench while the ARENA is what fails
    (gentar.faults). A pass or a fail is final at once: only a fault is
    repeated, so a flaky subject is never retried into a pass. Every attempt
    writes its own report."""
    for attempt in range(1, ATTEMPTS + 1):
        with exporting():
            try:
                rc = _run(name, cfg)
            except BenchHostError as exc:      # the host went away before the run began
                rc = _fault_before_the_run(name, cfg, exc)
        if rc != EXIT_FAULT:
            return rc
        if attempt < ATTEMPTS:
            wait = PAUSE * attempt
            print(f"arena fault [{name}]: attempt {attempt} of {ATTEMPTS}; "
                  f"trying again on a fresh bench in {wait}s")
            time.sleep(wait)
    print(f"ARENA FAULT [{name}]: {ATTEMPTS} attempts, none reached a verdict. "
          f"This says nothing about the subject (exit {EXIT_FAULT})")
    return EXIT_FAULT


def _fault_before_the_run(name: str, cfg: Config, exc: Exception) -> int:
    spans = Spans(cfg)
    error = spans.redactor.scrub(f"no bench: {exc}")
    print(f"FAULT [{name}]: {error}")
    report = RunReport(scenario=name, run_id=new_run_id(cfg.name_prefix), subject=ARENA_SUBJECT,
                       reproduce=f"docker compose run --rm coordinator run {name}", error=error)
    report.scrub = spans.redactor.scrub
    report.mark("fault", EXIT_FAULT)
    spans.emit(ARENA_SUBJECT, report.run_id, name, "run.end", "error",
               attrs={"verdict": "fault"}, detail=error[:2000])
    _write_report(report, cfg)
    return EXIT_FAULT


def _rate_plan(name: str, cfg: Config) -> tuple:
    """(runs, pass_rate_min) from the scenario's [semantic] table; (1, 1.0)
    for a builtin, an unknown name (let _run refuse it) or no table."""
    try:
        _, scenario = _resolve(name, cfg)
    except RunError:
        return 1, 1.0
    if scenario is None or name in cfg.quarantine:
        return 1, 1.0                   # quarantine skips once, it does not "pass" N times
    return int(getattr(scenario, "semantic_runs", 1)), float(getattr(scenario, "pass_rate_min", 1.0))


def _rate_budget_refusal(name: str, cfg: Config, runs: int) -> str:
    """The WHOLE rate's spend, checked before the first bench (Codex): one
    repetition within the cap and the next refused would be an exit 2 after
    a bench already existed."""
    try:
        _, scenario = _resolve(name, cfg)
    except RunError:
        return ""
    each = scenario.budget_tokens if scenario else 0
    if not (cfg.budget_cap and each):
        return ""
    with exporting():
        already = _spent_so_far(Spans(cfg))
    if already + each * runs > cfg.budget_cap:
        return (f"budget guard: {runs} runs x {each} units would spend {each * runs}, "
                f"{already} already burned, cap {cfg.budget_cap} (refusing before any bench exists)")
    return ""


def _run_rate(name: str, cfg: Config, runs: int, rate_min: float) -> int:
    """A judged suite's verdict over N runs, each on a fresh bench: exit 0
    iff passes/N >= pass_rate_min. A refusal (exit 2) ends it at once — it
    would refuse every time. Stops early once the minimum is out of reach
    (every further run is judge calls spent on a known verdict)."""
    import math
    refusal = _rate_budget_refusal(name, cfg, runs)
    if refusal:
        print(f"Error: {refusal}")
        return 2
    need = math.ceil(rate_min * runs - 1e-9)
    passes = done = 0
    for i in range(runs):
        print(f"semantic run {i + 1}/{runs} of {name}")
        rc = _run_past_faults(name, cfg)
        if rc in (2, EXIT_FAULT):         # neither says anything about the rate
            return rc
        done += 1
        passes += rc == 0
        if passes + (runs - done) < need:
            print(f"semantic rate: {passes}/{done} so far — {need}/{runs} is out of reach, stopping")
            break
    rate = passes / runs
    ok = passes >= need
    print(f"semantic rate of {name}: {passes}/{runs} passed ({rate:.2f}; needs {rate_min:.2f}) "
          f"— {'PASS' if ok else 'FAIL'}")
    with exporting():
        Spans(cfg).emit(ARENA_SUBJECT, new_run_id(cfg.name_prefix), name, "semantic.rate",
                        "pass" if ok else "fail",
                        attrs={"runs": str(runs), "run": str(done), "passes": str(passes),
                               "pass_rate_min": str(rate_min)},
                        detail=f"{passes}/{runs} passed")
    return 0 if ok else 1


def _run(name: str, cfg: Config | None = None) -> int:
    cfg = cfg or Config()

    # -- quarantine: not run — neither a pass nor a failure -------------
    # Exit 0, so a known flake cannot turn a sweep red while its owner
    # investigates. But nothing was checked, so the line below, the span
    # and the report all say SKIP, never PASS. The report also keeps the
    # rule that every terminal outcome writes one: without it the kit read
    # a quarantined suite as broken reporting and failed it (rc 1), while
    # a direct caller saw a silent 0.
    if name in cfg.quarantine:
        print(f"QUARANTINED [{name}]: not run (GENTAR_QUARANTINE) — neither a pass nor a failure")
        spans = Spans(cfg)
        skip_id = new_run_id(cfg.name_prefix)
        spans.emit(ARENA_SUBJECT, skip_id, name, "run", "skip",
                   attrs={"quarantined": "true"},
                   detail="quarantined scenario skipped")
        report = RunReport(
            scenario=name, run_id=skip_id, subject=ARENA_SUBJECT,
            reproduce=f"docker compose run --rm coordinator run {name}",
            summary=("Quarantined (GENTAR_QUARANTINE): not run. Nothing was "
                     "checked, so this is not a pass. Remove the name from "
                     "GENTAR_QUARANTINE to run it."))
        report.mark("skip", 0)
        _write_report(report, cfg)
        return 0

    try:
        fn, scenario = _resolve(name, cfg)
    except RunError as exc:
        print(f"Error: {exc}")
        return 2

    # -- budget guard: refuse before any bench exists ---------------------
    budget_tokens = scenario.budget_tokens if scenario else 0
    if cfg.budget_cap and budget_tokens:
        spans = Spans(cfg)
        already = _spent_so_far(spans)
        if already + budget_tokens > cfg.budget_cap:
            msg = (f"budget guard: run would spend {budget_tokens} units, "
                   f"{already} already burned, cap {cfg.budget_cap}")
            print(f"Error: {msg}")
            spans.emit(ARENA_SUBJECT, "", name, "budget.refuse", "error",
                       attrs={"tokens": str(budget_tokens),
                              "already_burned": str(already),
                              "cap": str(cfg.budget_cap)},
                       detail="run refused by budget guard")
            report = RunReport(
                scenario=name,
                run_id=f"refused-{name}-{time.strftime('%Y%m%d-%H%M%S')}",
                subject=ARENA_SUBJECT,
                reproduce=f"docker compose run --rm coordinator run {name}",
                error=msg)
            report.mark("refuse", 2)
            _write_report(report, cfg)
            return 2

    # -- credential guard: refuse before any bench exists ----------------
    # Declared credentials (env var names) name the env vars a bench may
    # need. Entries are ALTERNATIVE providers, not conjunctions: a
    # scenario can declare ANTHROPIC_API_KEY (first-party) alongside
    # ANTHROPIC_AUTH_TOKEN+ANTHROPIC_BASE_URL (any Anthropic-compatible
    # endpoint — GLM coding plan, routers, proxies) and each runner sets
    # the one it has — but a provider that IS a pair travels as a group
    # entry (all-or-nothing): a token without its endpoint is half a
    # provider and must refuse, not start a misconfigured bench (PR #26
    # review). The guard refuses (exit 2) when NO group is fully present
    # — no auth at all is a usage error, not a test failure; a
    # present-but-invalid value fails auth INSIDE the bench, honestly,
    # with the transcript as evidence. Names only in the report — a
    # value must never reach a span, a report, or a log line.
    if scenario and scenario.credentials:
        groups = scenario.credential_groups()
        if not credentials_satisfied(groups, os.environ.get):
            shapes = ", ".join("+".join(g) if len(g) > 1 else g[0]
                               for g in groups)
            msg = (f"credential guard: scenario {name!r} needs at least "
                   f"one of {shapes} — no group fully provided (refusing "
                   f"before any bench exists)")
            print(f"Error: {msg}")
            spans = Spans(cfg)
            spans.emit(ARENA_SUBJECT, "", name, "credential.refuse", "error",
                       attrs={"credentials": ",".join(scenario.credential_names())},
                       detail="run refused: missing credentials")
            report = RunReport(
                scenario=name,
                run_id=f"refused-{name}-{time.strftime('%Y%m%d-%H%M%S')}",
                subject=(scenario.subject or ARENA_SUBJECT),
                credentials=scenario.credential_names(),
                reproduce=f"docker compose run --rm coordinator run {name}",
                error=msg)
            report.mark("refuse", 2)
            _write_report(report, cfg)
            return 2

    # -- judge guard: refuse before any bench exists ---------------------
    # A semantic turn sends the current screen to a judge (TypeSafe). That
    # is allowed only for a scenario that declares its data synthetic
    # (2026-09-26) — refusing here, not mid-run, means no bench and
    # no screen ever exists for a scenario that may not use one. A missing
    # key is refused the same way: a semantic suite without its judge is
    # a usage error, never a pass. Names only; the key never reaches a log.
    if scenario and getattr(scenario, "uses_judge", False):
        from gentar.judge import KEY_NAME, TypeSafeBackend, egress_allowed
        problem = ""
        if not egress_allowed(scenario, TypeSafeBackend):
            problem = (f"judge guard: scenario {name!r} uses a judged turn but does "
                       f"not declare [scenario] data = \"synthetic\" — no screen may "
                       f"leave the arena (refusing before any bench exists)")
        elif not os.environ.get(KEY_NAME):
            problem = (f"judge guard: scenario {name!r} uses a judged turn and "
                       f"{KEY_NAME} is not set (refusing before any bench exists)")
        if problem:
            print(f"Error: {problem}")
            spans = Spans(cfg)
            spans.emit(ARENA_SUBJECT, "", name, "judge.refuse", "error",
                       attrs={"data": scenario.data or "(undeclared)"},
                       detail="run refused: judge guard")
            report = RunReport(
                scenario=name,
                run_id=f"refused-{name}-{time.strftime('%Y%m%d-%H%M%S')}",
                subject=(scenario.subject or ARENA_SUBJECT),
                reproduce=f"docker compose run --rm coordinator run {name}",
                error=problem)
            report.mark("refuse", 2)
            _write_report(report, cfg)
            return 2

    # A declared credential that is SET but sits outside the winning group
    # is dropped — correctly — but never silently: see dropped_credentials.
    # Names only; a value never reaches a log line.
    cred_warnings: list[str] = list(getattr(scenario, "warnings", []) or [])
    for w in cred_warnings:
        print(f"warning: {w}")
    if scenario and scenario.credentials:
        dropped = dropped_credentials(scenario.credential_groups(), os.environ.get)
        if dropped:
            won = satisfied_group(scenario.credential_groups(),
                                  os.environ.get) or []
            pair = ", ".join('"%s"' % n for n in won + dropped[:1])
            cred_warnings.append(
                "credential(s) %s are set but NOT forwarded to the bench: %s "
                "won as its own alternative. If they belong together, declare "
                "them as one group — credentials = [[%s]] — a flat list means "
                "any ONE of, not ALL of."
                % (", ".join(dropped), "+".join(won), pair))
            print(f"warning: {cred_warnings[-1]}")

    # -- bench-config guard: refuse before any bench exists --------------
    # The bench tier this run will actually use — the scenario's `bench`
    # key, else the install default. Install-identity vars (which host,
    # which account) have no defaults in config.py: unset means this
    # install was never configured, which is a usage error (exit 2), not
    # a test failure. Refusing here rather than at Config load keeps an
    # unused tier's absence harmless — an sbx-only install never has to
    # configure tart. Names only; a value must never reach a log line.
    bench_kind = (scenario.bench if scenario and scenario.bench
                  else cfg.bench_kind)
    missing = cfg.missing_bench_env(bench_kind)
    if missing:
        # Two shapes: an unknown tier names what it needs in prose, a
        # known-but-unconfigured one names env vars that are unset.
        if len(missing) == 1 and missing[0].startswith("a "):
            msg = (f"bench config: {missing[0]} — refusing before any "
                   f"bench exists.")
        else:
            msg = (f"bench config: {bench_kind} benches need "
                   f"{' and '.join(missing)} — unset (refusing before any "
                   f"bench exists). Copy .env.example to .env and set it.")
        print(f"Error: {msg}")
        spans = Spans(cfg)
        spans.emit(ARENA_SUBJECT, "", name, "bench.config.refuse", "error",
                   attrs={"bench_kind": bench_kind,
                          "missing": ",".join(missing)},
                   detail="run refused: bench tier not configured")
        report = RunReport(
            scenario=name,
            run_id=f"refused-{name}-{time.strftime('%Y%m%d-%H%M%S')}",
            subject=(scenario.subject if scenario and scenario.subject
                     else ARENA_SUBJECT),
            reproduce=f"docker compose run --rm coordinator run {name}",
            error=msg)
        report.mark("refuse", 2)
        _write_report(report, cfg)
        return 2

    # -- osb guard: a credential is never typed -------------------------
    # The osb tier starts a pty session by TYPING its command into a shell,
    # which echoes it into the transcript and puts it on the bridge's argv;
    # it has no way to stage env in a file first. A driver scenario that
    # forwards any env from the runner (credentials, or pass_env, which can
    # carry a routed secret too: agy on #80) is refused there (C1), before
    # any bench. osb is not a 1.0 tier.
    if (bench_kind == "osb" and scenario and scenario.driver_command
            and (scenario.credentials or scenario.pass_env)):
        msg = (f"osb guard: scenario {name!r} drives a pty and forwards env "
               f"(credentials or pass_env); the osb tier would type the values into "
               f"the session (refusing before any bench exists). Run it on the sbx tier.")
        print(f"Error: {msg}")
        Spans(cfg).emit(ARENA_SUBJECT, "", name, "osb.credential.refuse", "error",
                        attrs={"credentials": ",".join(scenario.credential_names())},
                        detail="run refused: credentials on the osb pty")
        report = RunReport(
            scenario=name,
            run_id=f"refused-{name}-{time.strftime('%Y%m%d-%H%M%S')}",
            subject=(scenario.subject or ARENA_SUBJECT),
            credentials=scenario.credential_names(),
            reproduce=f"docker compose run --rm coordinator run {name}",
            error=msg)
        report.mark("refuse", 2)
        _write_report(report, cfg)
        return 2

    subject = (scenario.subject or ARENA_SUBJECT) if scenario else ARENA_SUBJECT
    run_kind = "scripted" if (scenario and scenario.driver_command) else "oracle"
    # Bench tier: the scenario's `bench` key overrides the install default
    # (config bench_kind, "sbx"); builtins always use the default tier.
    # -- subject guard: no credential rides into a bench -----------------
    # The subject name is scenario text, and the engine ships what it names:
    # `../run/secrets` reached the coordinator's bench key (C3). It must be
    # one directory inside the subjects root, symlinks resolved; an empty
    # name is refused too (absent means subjectless, empty is a mistake).
    # The subject is copied whole, `.git` included. A token in its
    # .git/config (a clone URL, actions/checkout's auth header) or a reflog
    # would reach a bench where agents run with skipped permissions (2026-10-02).
    if scenario and scenario.subject is not None:
        try:
            why = subject_credential_problems(subject_dir(cfg, scenario.subject))
            msg = ("subject guard: " + "; ".join(why) + " — strip it (git remote set-url "
                   "origin <url without credentials>; unset http.extraheader; git reflog "
                   "expire --expire=now --all) before staging. Refusing before any bench "
                   "exists.") if why else ""
            detail = "run refused: credential in subject git metadata"
        except ValueError as exc:
            msg = f"subject guard: {exc} — refusing before any bench exists."
            detail = "run refused: subject is not one directory inside the subjects root"
        if msg:
            print(f"Error: {msg}")
            Spans(cfg).emit(ARENA_SUBJECT, "", name, "subject.refuse", "error",
                            attrs={"subject": str(scenario.subject)}, detail=detail)
            report = RunReport(
                scenario=name,
                run_id=f"refused-{name}-{time.strftime('%Y%m%d-%H%M%S')}",
                subject=str(scenario.subject) or ARENA_SUBJECT,
                reproduce=f"docker compose run --rm coordinator run {name}",
                error=msg)
            report.mark("refuse", 2)
            _write_report(report, cfg)
            return 2
    bench = make_bench(cfg, kind=(scenario.bench if scenario else ""))
    # -- host guard: refuse before any bench exists ----------------------
    # What the config cannot know: the state of the bench-host itself
    # (for sbx, stored secrets its credential proxy would hand to every
    # sandbox). Same refusal contract as above: exit 2, no bench.
    problems = bench.preflight()
    if problems:
        msg = ("bench-host: " + "; ".join(problems)
               + " — refusing before any bench exists.")
        print(f"Error: {msg}")
        Spans(cfg).emit(ARENA_SUBJECT, "", name, "bench.preflight.refuse",
                        "error", attrs={"bench_kind": bench_kind},
                        detail="run refused: bench-host preflight")
        report = RunReport(
            scenario=name,
            run_id=f"refused-{name}-{time.strftime('%Y%m%d-%H%M%S')}",
            subject=subject, reproduce=f"docker compose run --rm coordinator run {name}",
            error=msg)
        report.mark("refuse", 2)
        _write_report(report, cfg)
        return 2
    spans = Spans(cfg)
    # Scrub the values of what this run declared from everything it exports:
    # its credentials, and every name the kit says carries a secret
    # (GENTAR_REDACT_NAMES, names only: the routed secrets it exported for
    # this suite, which may be declared in pass_env, not only as credentials).
    if scenario:
        names = list(scenario.credential_names())
        names += [n for n in os.environ.get("GENTAR_REDACT_NAMES", "").split()
                  if _ENV_NAME.fullmatch(n) and n not in names]
        spans.redactor.redact_values([(n, os.environ.get(n, "")) for n in names])
    run_id = new_run_id(cfg.name_prefix)
    report = RunReport(
        scenario=name, run_id=run_id, subject=subject,
        agent=(scenario.agent if scenario else "shell"),
        template=(scenario.template or "") if scenario else "",
        credentials=(scenario.credential_names() if scenario else []),
        sandbox=run_id,
        started=time.strftime("%Y-%m-%d %H:%M:%S %z"),
        reproduce=f"docker compose run --rm coordinator run {name}",
        warnings=list(cred_warnings))
    report.scrub = spans.redactor.scrub

    # Provenance is computed once, stamped on both scenario rows. The
    # template digest needs the bench-host; absent template = empty.
    digest = (bench.template_digest(scenario.template)
              if scenario and scenario.template else "")
    attrs = run_attrs(scenario, cfg, name, run_kind,
                      template_digest=digest)
    scen_span = spans.step_start(subject, run_id, name, "scenario",
                                 attrs=attrs)
    t0_ms = int(time.time() * 1000)  # epoch ms — span columns are wall-clock
    spans.emit(subject, run_id, name, "run.start", attrs={"run_id": run_id})

    sandbox = run_id
    verdict = 0
    summary = ""
    try:
        summary = fn(bench, run_id, spans, subject=subject, report=report)
        print(summary)
        # Budget accounting: a passing run burns its declared spend
        # (simulated for no-LLM runs, real token counts later).
        burned = scenario.simulated_spend if scenario else 0
        if burned:
            spans.emit(subject, run_id, name, "budget.spend", "pass",
                       attrs={"tokens": str(burned)},
                       detail="simulated spend recorded")
        spans.emit(subject, run_id, name, "run.end", attrs={"verdict": "pass"})
    except Exception as exc:
        fault = isinstance(exc, (ArenaFault, BenchHostError))
        verdict = EXIT_FAULT if fault else 1
        # Scrubbed once, here: this text goes to the CI log too.
        error = spans.redactor.scrub(str(exc))
        report.error = error
        print(f"{'FAULT' if fault else 'FAIL'} [{name}]: {error}")
        spans.emit(subject, run_id, name, "run.end", "error" if fault else "fail",
                   attrs={"verdict": "fault" if fault else "fail"}, detail=error[:2000])
    finally:
        _relay_agent_spans(bench, run_id, spans, cfg, subject, name)
        _collect_agent_stats(bench, run_id, spans, subject, name, report)
        status = {0: "pass", EXIT_FAULT: "error"}.get(verdict, "fail")
        report.mark("fault" if verdict == EXIT_FAULT else status, verdict)
        report.summary = summary
        spans.step_end(subject, run_id, name, scen_span, "scenario",
                       status, t0_ms, parent="", attrs=attrs,
                       detail=summary if verdict == 0 else "")
        _write_report(report, cfg)
        # The scenario owns a sandbox named run_id; rm is idempotent and
        # warns instead of raising so teardown never masks the verdict.
        # GENTAR_KEEP_BENCH=1 preserves it for post-mortem (debugging).
        if not os.environ.get("GENTAR_KEEP_BENCH"):
            bench.rm(sandbox)

    return verdict
