"""Oracle runner — no-LLM execution path. Delivers the subject into the
bench workspace, runs the scenario's reference solution verbatim, then
asserts verdicts from reality. The same assertions are reused unchanged
by the agent driver; only the executor differs."""

import os
import re
import subprocess
import time

from gentar.asserts import AssertResult, check_commands, check_files
from gentar.benchhost import BenchHost, BenchHostError
from gentar.config import Config
from gentar.faults import ArenaFault, signature
from gentar.report import AssertRecord, RunReport, StepRecord
from gentar.spans import Spans
from gentar.toml_scenario import TomlScenario, satisfied_group


_ERR_LINES = 40

# A subject is one directory under the subjects root, named as the kit's
# run.sh allows (letters, digits, dot, dash, underscore), minus a leading dot
# or dash: `..`, a hidden name and an option-shaped one are not repo names.
SUBJECT_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")


def subject_dir(cfg: Config, name) -> str:
    """The directory subject `name` ships from, symlinks resolved; raises
    ValueError saying why when it may not ship. The name is scenario text:
    `../run/secrets` shipped the coordinator's own bench key into a bench
    (C3). So it must be one plain name, and the resolved directory must sit
    inside the subjects root, which also refuses a symlink out of it."""
    if not isinstance(name, str) or not SUBJECT_NAME.fullmatch(name):
        raise ValueError(f"subject {name!r} is not one directory name (letters, digits, "
                         f"dot, dash, underscore; not starting with a dot or a dash)")
    root = os.path.realpath(cfg.subjects_root)
    path = os.path.realpath(os.path.join(root, name))
    if path == root or os.path.commonpath([root, path]) != root:
        raise ValueError(f"subject {name!r} resolves to {path}, outside the subjects "
                         f"root {root} (a symlink out of it)")
    if not os.path.isdir(path):
        # refused before any bench is spent, not at the push (agy on #92)
        raise ValueError(f"subject {name!r} has no directory at {path} (not staged)")
    return path


def _step(bench: BenchHost, subject: str, run_id: str, scenario_name: str,
          spans: Spans, index: int, command: str,
          env: dict[str, str] | None = None,
          report: RunReport | None = None) -> None:
    """One oracle step as a two-row span; a nonzero exit fails the run."""
    span = spans.step_start(subject, run_id, scenario_name,
                            f"oracle.step.{index}")
    t0 = int(time.time() * 1000)  # epoch ms — span columns are wall-clock
    bench.last_stderr = ""
    rc, out = bench.exec(run_id, command, env=env)
    if rc != 0:
        # A failed step keeps its stderr tail — the cause of a red suite
        # (claude-playbooks: a report showing only `rc=1`). Redacted where
        # every report and span is.
        err = "\n".join((getattr(bench, "last_stderr", "") or "").strip().splitlines()[-_ERR_LINES:])
        if err:
            out = f"{out.rstrip()}\n--- stderr (last {_ERR_LINES} lines) ---\n{err}\n"
    spans.step_end(subject, run_id, scenario_name, span, f"oracle.step.{index}",
                   "pass" if rc == 0 else "fail", t0,
                   attrs={"exit_code": str(rc)},
                   detail=f"$ {command}\n{out.strip()[-2000:] if rc else out.strip()[:2000]}")
    if report is not None:
        report.steps.append(
            StepRecord(index=index, command=command, exit_code=rc, output=out))
    if rc != 0:
        why = signature(out)
        text = f"oracle step {index} failed rc={rc}: {command}\n{out.strip()[-600:]}"
        raise ArenaFault(f"{why}. {text}") if why else AssertionError(text)


def cred_env(scenario: TomlScenario) -> dict[str, str]:
    """The ONE winning alternative group, forwarded whole — the tier-1
    transport (env vars on a throwaway bench).

    Not every declared name that happens to be set: a second, partially
    configured alternative would then ride along and reconfigure the
    winner. Concretely, `ANTHROPIC_API_KEY` satisfies the guard while a
    stray `ANTHROPIC_BASE_URL` (its token absent, so its own group never
    won) redirects that key at another endpoint — the exact mixed
    provider the all-of grouping exists to prevent (PR #26 review round
    3). The guard in coordinator.run refused already when no group was
    complete; if a caller reaches here anyway, forward nothing rather
    than a half provider."""
    group = satisfied_group(scenario.credential_groups(), os.environ.get)
    return {c: os.environ[c] for c in (group or [])}


def run_env(scenario: TomlScenario) -> dict[str, str]:
    """Everything the bench run needs from the coordinator's env:
    guarded credentials plus optional pass_env knobs (non-secret, no
    guard — unset = default behavior, e.g. a cheaper model pin)."""
    env = cred_env(scenario)
    env.update({c: os.environ[c] for c in scenario.pass_env
                if os.environ.get(c)})
    return env


def run_oracle(scenario: TomlScenario, bench: BenchHost, run_id: str,
               spans: Spans, cfg: Config, subject: str = "arena",
               report: RunReport | None = None) -> str:
    workspace = bench.workspace(run_id)
    name = scenario.name

    # 1. Fresh bench + subject delivery, order per tier: sbx wants the
    # workspace populated BEFORE create (a tar touching the bind-mount
    # root after create breaks sbx's mount — exec fails getcwd EPERM,
    # reproduced on a Linux bench-host with both GNU and bsdtar
    # streams); tart has no choice — the workspace lives inside the VM,
    # which must boot first. push_before_create states which world
    # we're in.
    def _create() -> None:
        bench.create(run_id, agent=scenario.agent,
                     template=scenario.template)
        attrs = {"sandbox": run_id, "agent": scenario.agent}
        if scenario.template:
            attrs["template"] = scenario.template
            attrs["template_digest"] = bench.template_digest(
                scenario.template)
        spans.emit(subject, run_id, name, "bench.create", attrs=attrs)

    def _push() -> None:
        if not scenario.subject:
            return
        # Resolved again here, not only in the coordinator's guard: a caller
        # that skipped the guard must not push a path out of the root either.
        bench.push_dir(subject_dir(cfg, scenario.subject), workspace)
        spans.emit(subject, run_id, name, "subject.push",
                   attrs={"subject": scenario.subject, "into": workspace})

    try:
        if bench.push_before_create:
            _push()
            _create()
        else:
            _create()
            _push()
    except (BenchHostError, subprocess.TimeoutExpired) as exc:
        # none of the subject's code has run yet
        raise ArenaFault(f"no bench: {exc}") from None

    # 3. Reference solution, verbatim. Steps run with the run id (and
    # the OTLP endpoint, when configured) in their env, so subject
    # scripts can self-report spans tagged back to this run.
    step_env = {"GENTAR_RUN_ID": run_id}
    if cfg.otlp_endpoint:
        step_env["OTEL_EXPORTER_OTLP_ENDPOINT"] = cfg.otlp_endpoint
    step_env.update(run_env(scenario))
    for i, step_text in enumerate(scenario.steps):
        _step(bench, subject, run_id, name, spans, i, step_text, env=step_env,
              report=report)

    # 3b. Interactive driver turns (scripted today; agents phase 6).
    judge, final = None, {}
    if scenario.driver_command:
        from gentar.scripted import make_judge, run_turns
        if getattr(scenario, "uses_judge", False):
            judge = make_judge(scenario, spans, subject, run_id)
        # The run id rides along like an oracle step's: the driven program
        # can self-report, and every driver session then passes env the way
        # a credential would (through the bench's env file, never argv).
        summary = run_turns(scenario, bench, run_id, spans, subject=subject,
                            env={"GENTAR_RUN_ID": run_id, **run_env(scenario)},
                            report=report,
                            judge=judge, state=final)
        if (not scenario.files and not scenario.commands and not scenario.judge_checks
                and not getattr(scenario, "self_report", False)):
            return summary

    # 4. Verdicts from reality.
    rc, home = bench.exec(run_id, "echo $HOME")
    home = home.strip()
    results: list[AssertResult] = (
        check_files(bench, run_id, home, scenario.files)
        + check_commands(bench, run_id, scenario.commands)
    )
    if getattr(scenario, "self_report", False):
        # after the steps wrote the drop file: relay it now and wait for
        # the span to be queryable (gentar.selfreport)
        from gentar.selfreport import check
        results.append(check(bench, run_id, spans, cfg, subject, name))
    failed = 0
    for r in results:
        if not r.ok:
            failed += 1
        if report is not None:
            report.asserts.append(
                AssertRecord(check=r.name, ok=r.ok, detail=r.detail))
        spans.emit(subject, run_id, name, "assert",
                   "pass" if r.ok else "fail",
                   attrs={"check": r.name}, detail=r.detail)
    if failed:
        raise AssertionError(
            f"{failed}/{len(results)} assertions failed — "
            + "; ".join(f"{r.name}: {r.detail}" for r in results if not r.ok))

    ok = sum(1 for r in results)
    flagged = _soft_judgments(scenario, judge, final.get("screen", ""), spans,
                              subject, run_id, report)
    note = f" (judge-flagged: {flagged} soft check(s) not a clear yes)" if flagged else ""
    return f"oracle ok: {ok}/{len(results)} assertions passed{note}"


def _soft_judgments(scenario, judge, screen, spans, subject, run_id, report) -> int:
    """[[verify.judge]] after reality has passed: yes / no / undecided on the
    final screen. REPORTED ONLY — a soft check never changes the verdict
    (reality decides) and never rescues a failure (it only runs after a
    pass). A judge that cannot answer is recorded, not fatal."""
    if not scenario.judge_checks or judge is None:
        return 0
    from gentar.judge import JudgeUnavailable
    flagged = 0
    for i, j in enumerate(scenario.judge_checks):
        try:
            p = judge.noul(screen, j["question"], true=j.get("true", ""),
                           false=j.get("false", ""), turn=f"verify.{i}")
            status = ("pass" if p >= float(j.get("p_min", 0.9))
                      else "fail" if p <= float(j.get("p_max_no", 0.2)) else "undecided")
            detail = f"P(yes)={p:.2f}"
        except JudgeUnavailable as exc:
            status, detail = "unavailable", str(exc)
        except Exception as exc:                    # reported only: nothing here may fail a run
            status, detail = "unavailable", f"judge error: {type(exc).__name__}"
        flagged += status != "pass"
        # The spans table's status is an Enum (running/pass/fail/skip/error):
        # map the soft outcome onto it, keep the outcome itself as an attr.
        spans.emit(subject, run_id, scenario.name, "judge.soft",
                   {"pass": "pass", "fail": "fail", "undecided": "skip"}.get(status, "error"),
                   attrs={"question": j["question"][:200], "soft": status}, detail=detail)
        if report is not None:
            report.soft.append({"question": j["question"], "status": status, "detail": detail})
    return flagged
