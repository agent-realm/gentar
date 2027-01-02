"""Build once: [build] in the subject's policy.toml.

Without it every suite builds the subject again on its own bench. On a real
subject that was most of a run's time, and every red run of a fortnight
stopped there, on a registry or a name server, before the product was tested.

The build gets a bench of its own, like a suite: the subject's code still runs
nowhere else. What it leaves at the declared paths is handed back as one tar
file, and the kit puts it into the staged checkout every suite receives
(kit/plan.py take-build, which treats the tar as untrusted).

No credential is forwarded to it. Exit codes are a run's: 0, 1 (the build
fails: the subject does not build), 2 (refused), 3 (arena fault, every time).
"""

import base64
import binascii
import json
import os
import shlex
import subprocess
import time
from pathlib import Path

from gentar.benchhost import BenchHost, BenchHostError, make_bench
from gentar.config import Config
from gentar.coordinator import _write_report, subject_credential_problems
from gentar.faults import ATTEMPTS, EXIT_FAULT, PAUSE, ArenaFault, signature
from gentar.oracle import subject_dir
from gentar.report import RunReport, StepRecord
from gentar.spans import Spans, exporting, new_run_id

NAME = "[build]"                 # not a suite's name: a suite may be called "build"
MARK = "GENTAR-BUILD-OUTPUT"     # a login shell may print lines of its own first
MAX_BYTES = 512 * 1024 * 1024


def build(subject: str, directory: str, cfg: Config | None = None) -> int:
    """Run <directory>/build.json's steps; leave <directory>/out.tar.gz."""
    cfg = cfg or Config()
    spec = json.loads(Path(directory, "build.json").read_text())
    out = Path(directory, "out.tar.gz")
    out.unlink(missing_ok=True)
    try:
        path = subject_dir(cfg, subject)
        why = subject_credential_problems(path)
    except ValueError as exc:
        why = [str(exc)]
    missing = cfg.missing_bench_env(cfg.bench_kind)
    if missing:
        why.append(f"{cfg.bench_kind} benches need {' and '.join(missing)}")
    bench = None
    for attempt in range(1, ATTEMPTS + 1):
        report = RunReport(scenario=NAME, run_id=new_run_id(cfg.name_prefix), subject=subject,
                           started=time.strftime("%Y-%m-%d %H:%M:%S %z"))
        with exporting():
            spans = Spans(cfg)
            report.scrub = spans.redactor.scrub
            try:
                if not why:
                    bench = make_bench(cfg)
                    why = bench.preflight()
                if why:
                    rc, text = 2, "; ".join(why) + " (refusing before any bench exists)"
                else:
                    rc, text = _once(bench, report, spec, path, out, spans, subject)
            except (ArenaFault, BenchHostError, subprocess.TimeoutExpired) as exc:
                rc, text = EXIT_FAULT, str(exc)
            verdict = {0: "pass", 1: "fail", 2: "refuse"}.get(rc, "fault")
            text = spans.redactor.scrub(text)
            if rc:
                report.error = text
            else:
                report.summary = text
            report.mark(verdict, rc)
            spans.emit(subject, report.run_id, NAME, "build",
                       {"refuse": "error", "fault": "error"}.get(verdict, verdict),
                       attrs={"verdict": verdict, "attempt": str(attempt)}, detail=text[:2000])
            print(f"{verdict.upper()} {NAME}: {text}")
            _write_report(report, cfg)
        if rc != EXIT_FAULT or attempt == ATTEMPTS:
            return rc
        print(f"arena fault {NAME}: attempt {attempt} of {ATTEMPTS}; trying again in {PAUSE * attempt}s")
        time.sleep(PAUSE * attempt)
    return EXIT_FAULT


def _once(bench: BenchHost, report: RunReport, spec: dict, path: str, out: Path,
          spans: Spans, subject: str) -> tuple[int, str]:
    run_id = report.run_id
    report.sandbox = run_id
    workspace = bench.workspace(run_id)
    t0 = time.time()
    try:
        try:
            for act in ((lambda: bench.push_dir(path, workspace), lambda: bench.create(run_id))
                        if bench.push_before_create else
                        (lambda: bench.create(run_id), lambda: bench.push_dir(path, workspace))):
                act()
        except (BenchHostError, subprocess.TimeoutExpired) as exc:
            raise ArenaFault(f"no bench: {exc}") from None
        for i, step in enumerate(spec["steps"]):
            try:
                rc, text = bench.exec(run_id, step, timeout=spec["timeout"])
            except subprocess.TimeoutExpired:
                return 1, f"step {i} did not end in {spec['timeout']}s: {step}"
            text = (text.rstrip() + "\n" + (getattr(bench, "last_stderr", "") or "")).strip()
            report.steps.append(StepRecord(index=i, command=step, exit_code=rc, output=text))
            if rc:
                fault = signature(text)
                if fault:
                    raise ArenaFault(f"{fault}. step {i}: {step}\n{text[-600:]}")
                return 1, f"step {i} failed rc={rc}: {step}\n{text[-600:]}"
        names = " ".join(shlex.quote("./" + o) for o in spec["outputs"])
        rc, text = bench.exec(run_id, f"cd {shlex.quote(workspace)} && printf '\\n{MARK}\\n' && "
                                      f"COPYFILE_DISABLE=1 tar -czf - -- {names} | base64", timeout=600)
        # tar's own failure is hidden by the pipe: an absent output is asked for by name
        absent = [o for o in spec["outputs"] if bench.exec(
            run_id, f"test -e {shlex.quote(workspace + '/' + o)}")[0]]
        if absent:
            return 1, f"the steps passed and left no {', '.join(absent)} (see [build] outputs)"
        head, mark, body = text.partition(f"\n{MARK}\n")
        try:
            data = base64.b64decode("".join(body.split()), validate=True)
        except binascii.Error:
            data = b""
        if rc or not mark or not data:
            raise ArenaFault("the build's output did not arrive whole")
        if len(data) > MAX_BYTES:
            return 1, f"the output is {len(data) >> 20} MB compressed; the limit is {MAX_BYTES >> 20}"
        fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return 0, (f"{', '.join(spec['outputs'])} built once in {time.time() - t0:.0f}s "
                   f"({len(data) / 1e6:.1f} MB compressed), for every suite of this run")
    finally:
        if not os.environ.get("GENTAR_KEEP_BENCH"):
            bench.rm(run_id)
