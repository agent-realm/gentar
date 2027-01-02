"""[secrets] route: a subject's own secrets reach its suites BY NAME.

2026-10-08 (for one adopter's read key): the kit's workflow named every secret it
passes, so a subject needing one more had to edit a kit file and lose
byte-identity. Now the adopter declares names in policy.toml; the bench
job looks each one up by name in a fixed slot (never toJSON(secrets));
run.sh clears the slots at once, gives each value its declared name, and
forwards a name only to suites that declare it. Values are never printed.
"""

import importlib.util
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.kit import copy_kit, TEMPLATE

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "kit"
PLAN = KIT / "plan.py"
RUN = KIT / "run.sh"
WORKFLOW = ROOT / "subject-template" / ".github" / "workflows" / "gentar-arena.yml"

SECRET = "s3cr3t-value-7f1d"          # must never appear in any output


def load_plan():
    spec = importlib.util.spec_from_file_location("gentar_plan_route", PLAN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def kit_repo(policy, scenarios):
    """A throwaway subject repo holding the kit, a policy and scenarios."""
    tmp = Path(tempfile.mkdtemp())
    repo = tmp / "repo"
    copy_kit(repo / "gentar")
    shutil.rmtree(repo / "gentar" / "scenarios")
    (repo / "gentar" / "scenarios").mkdir()
    (repo / "gentar" / "policy.toml").write_text(policy)
    for name, body in scenarios.items():
        (repo / "gentar" / "scenarios" / f"{name}.toml").write_text(
            '[scenario]\nsubject = "x"\n' + body + '[oracle]\nsteps = ["true"]\n')
    return tmp, repo


@unittest.skipUnless(PLAN.exists(), "the kit is not in the image build context")
class RouteNamesTest(unittest.TestCase):

    def setUp(self):
        self.plan = load_plan()

    def names(self, route):
        return self.plan.route_names({"secrets": {"route": route}})

    def refused(self, route):
        with self.assertRaises(self.plan.Refuse):
            self.names(route)

    def test_declared_names_in_order(self):
        self.assertEqual(self.names(["SUBJECT_KEY", "OTHER_B64"]), ["SUBJECT_KEY", "OTHER_B64"])

    def test_absent_is_empty(self):
        self.assertEqual(self.plan.route_names(None), [])
        self.assertEqual(self.plan.route_names({"secrets": {"route": []}}), [])

    def test_no_more_names_than_slots(self):
        self.assertEqual(self.plan.ROUTE_SLOTS, 8)
        self.names([f"K{i}" for i in range(8)])
        self.refused([f"K{i}" for i in range(9)])

    def test_bad_names_are_refused(self):
        for bad in ("lower", "1LEADING", "HAS-DASH", "SPACE IN", "", "X;Y"):
            with self.subTest(name=bad):
                self.refused([bad])

    def test_reserved_names_are_refused(self):
        # the kit's own, GitHub's and the runner's, and names that steer the
        # arena's shell, loader, git, ssh, docker or python
        for bad in ("BENCH_SSH_KEY", "GENTAR_ROUTE_1", "GENTAR_BENCH_KEY", "GITHUB_TOKEN",
                    "ACTIONS_RUNTIME_TOKEN", "RUNNER_TEMP", "ANTHROPIC_API_KEY",
                    "TYPESAFE_API_KEY", "PATH", "HOME", "IFS", "LD_PRELOAD", "DYLD_INSERT_LIBRARIES",
                    "BASH_ENV", "DOCKER_HOST", "GIT_SSH_COMMAND", "SSH_AUTH_SOCK",
                    "PYTHONPATH", "NODE_OPTIONS", "OTEL_EXPORTER_OTLP_ENDPOINT",
                    # agy on #79: libc and locale, read-only bash variables, other runtimes
                    "GLIBC_TUNABLES", "MALLOC_ARENA_MAX", "GCONV_PATH", "LC_ALL", "BASHOPTS",
                    "UID", "EUID", "PPID", "NODE_PATH", "PERL5OPT", "RUBYOPT",
                    "JAVA_TOOL_OPTIONS", "HOSTALIASES", "RES_OPTIONS"):
            with self.subTest(name=bad):
                self.refused([bad])

    def test_duplicates_and_non_lists_are_refused(self):
        self.refused(["A_KEY", "A_KEY"])
        self.refused("A_KEY")
        self.refused([["A_KEY"]])

    def test_the_policy_loader_validates_the_route(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        good, bad = tmp / "good.toml", tmp / "bad.toml"
        good.write_text('[secrets]\nroute = ["SUBJECT_KEY"]\n')
        bad.write_text('[secrets]\nroute = ["GITHUB_TOKEN"]\n')
        self.assertEqual(self.plan.load_policy(good)["secrets"]["route"], ["SUBJECT_KEY"])
        with self.assertRaises(self.plan.Refuse):
            self.plan.load_policy(bad)
        typo = tmp / "typo.toml"
        typo.write_text('[secrets]\nroutes = ["SUBJECT_KEY"]\n')
        with self.assertRaises(self.plan.Refuse):
            self.plan.load_policy(typo)

    def test_the_template_policy_routes_nothing(self):
        self.assertEqual(self.plan.load_policy(TEMPLATE / "policy.toml")["secrets"]["route"], [])


@unittest.skipUnless(PLAN.exists(), "the kit is not in the image build context")
class PlanOutputTest(unittest.TestCase):

    def emit(self, policy):
        tmp, repo = kit_repo(policy, {"s1": 'credentials = ["SUBJECT_KEY"]\n'})
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_OUTPUT"}
        env.update(GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REF="refs/heads/main",
                   GITHUB_REPOSITORY="o/r", DEFAULT_BRANCH="main")
        r = subprocess.run(["python3", "gentar/plan.py", "plan"], cwd=repo, env=env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return dict(l.split("=", 1) for l in r.stdout.splitlines())

    def test_every_slot_is_an_output_named_or_empty(self):
        out = self.emit('[secrets]\nroute = ["SUBJECT_KEY", "OTHER_KEY"]\n')
        self.assertEqual(out["route"], "SUBJECT_KEY OTHER_KEY")
        self.assertEqual(out["route_1"], "SUBJECT_KEY")
        self.assertEqual(out["route_2"], "OTHER_KEY")
        for i in range(3, 9):
            self.assertEqual(out[f"route_{i}"], "")
        self.assertNotIn("route_9", out)

    def test_no_route_is_eight_empty_slots(self):
        out = self.emit('[phase2]\non = ["dispatch"]\n')
        self.assertEqual(out["route"], "")
        self.assertEqual([out[f"route_{i}"] for i in range(1, 9)], [""] * 8)

    def test_route_command_prints_names_only(self):
        tmp, repo = kit_repo('[secrets]\nroute = ["SUBJECT_KEY", "OTHER_KEY"]\n', {})
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        r = subprocess.run(["python3", "gentar/plan.py", "route"], cwd=repo,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "SUBJECT_KEY\nOTHER_KEY\n")


@unittest.skipUnless(PLAN.exists(), "the kit is not in the image build context")
class RouteLintTest(unittest.TestCase):

    def lint(self, policy, scenarios):
        tmp, repo = kit_repo(policy, scenarios)
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        engine = tmp / "engine"               # only its format, no kit to compare with
        shutil.copytree(ROOT / "migrations", engine / "migrations")
        r = subprocess.run(["python3", "gentar/plan.py", "lint", str(engine)],
                           cwd=repo, capture_output=True, text=True)
        return r.returncode, r.stderr

    def test_a_route_no_suite_declares_is_a_problem(self):
        rc, err = self.lint('[secrets]\nroute = ["NOBODY_KEY"]\n',
                            {"s1": 'credentials = ["SUBJECT_KEY"]\n'})
        self.assertEqual(rc, 1)
        self.assertIn("[secrets] route has NOBODY_KEY, but no suite declares it", err)

    def test_declared_as_credential_group_or_pass_env_is_clean(self):
        rc, err = self.lint('[secrets]\nroute = ["IN_GROUP", "PASSED"]\n',
                            {"s1": 'credentials = [["IN_GROUP", "SOME_URL"]]\n',
                             "s2": 'pass_env = ["PASSED"]\n'})
        self.assertEqual(rc, 0, err)


def workflow_steps():
    """{job: [step text, ...]} from the workflow text (no PyYAML)."""
    from tests.test_kit_keys import steps_by_job
    return steps_by_job()


@unittest.skipUnless(WORKFLOW.exists(), "the kit is not in the image build context")
class WorkflowSlotsTest(unittest.TestCase):

    def test_the_plan_job_outputs_every_slot(self):
        text = WORKFLOW.read_text()
        for i in range(1, 9):
            self.assertIn(f"      route_{i}: ${{{{ steps.plan.outputs.route_{i} }}}}\n", text)

    def test_the_run_step_looks_up_each_slot_by_its_declared_name(self):
        run = [s for s in workflow_steps()["bench"] if s.startswith("name: run suites")]
        self.assertEqual(len(run), 1)
        slots = re.findall(r"GENTAR_ROUTE_(\d+): \$\{\{ (.*?) \}\}", run[0])
        self.assertEqual([int(n) for n, _ in slots], list(range(1, 9)))
        for n, expr in slots:
            with self.subTest(slot=n):
                self.assertEqual(expr, f"needs.plan.outputs.route_{n} && "
                                       f"secrets[needs.plan.outputs.route_{n}] || ''")

    def test_slots_reach_no_other_step(self):
        for job, steps in workflow_steps().items():
            for s in steps:
                if s.startswith("name: run suites"):
                    continue
                with self.subTest(job=job, step=s.splitlines()[0]):
                    self.assertNotIn("GENTAR_ROUTE_", s)

    def test_the_whole_secret_set_is_never_handed_over(self):
        self.assertNotRegex(WORKFLOW.read_text(), r"toJSON\(\s*secrets\s*\)")

    def test_run_sh_has_as_many_slots(self):
        self.assertIn("ROUTE_SLOTS=8\n", RUN.read_text())


@unittest.skipUnless(RUN.exists(), "the kit is not in the image build context")
class RunShRouteTest(unittest.TestCase):

    POLICY = '[secrets]\nroute = ["SUBJECT_KEY", "OTHER_KEY"]\n'
    SCENARIOS = {"needs-key": 'credentials = ["SUBJECT_KEY"]\n', "plain": ""}

    def run_sh(self, *args, **env):
        tmp, repo = kit_repo(self.POLICY, self.SCENARIOS)
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        e = {k: v for k, v in os.environ.items()
             if not k.startswith("GENTAR_ROUTE_")
             and k not in ("SUBJECT_KEY", "OTHER_KEY", "GITHUB_EVENT_NAME", "CI",
                           "GITHUB_ACTIONS", "TYPESAFE_API_KEY")}
        e.update(GENTAR_REPO_URL=str(tmp / "no-engine"), **env)
        r = subprocess.run(["/bin/bash", "gentar/run.sh", *args], cwd=repo, env=e,
                           capture_output=True, text=True)
        self.assertNotIn(SECRET, r.stdout + r.stderr, "a routed value was printed")
        return r

    def test_route_reports_names_and_state_never_values(self):
        r = self.run_sh("--route", GENTAR_ROUTE_1=SECRET)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("secret route: SUBJECT_KEY set, declared by: needs-key", r.stdout)
        self.assertIn("secret route: OTHER_KEY missing, declared by: no suite", r.stdout)

    def test_slots_are_cleared_and_names_not_exported(self):
        # A routed value is a variable of run.sh only, until a suite that
        # declares it is about to start; the slot itself is gone at once.
        r = self.run_sh("--route", GENTAR_ROUTE_1=SECRET)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("still in the environment", r.stderr)
        self.assertNotIn("(in the environment)", r.stdout)

    def test_a_value_in_an_unnamed_slot_is_dropped_by_number(self):
        r = self.run_sh("--route", GENTAR_ROUTE_5=SECRET)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("slot 5 holds a value but [secrets] route names no secret for it", r.stderr)

    def test_no_route_says_none(self):
        self.POLICY = '[phase2]\non = ["dispatch"]\n'
        r = self.run_sh("--route")
        self.assertIn("secret route: none", r.stdout)

    def test_a_sweep_sees_the_routed_credential(self):
        # The suite needing SUBJECT_KEY is picked only because the routed
        # value reached the sweep's credential check (the run then stops at
        # the missing engine, which is beside the point).
        r = self.run_sh("--sweep", GENTAR_ROUTE_1=SECRET)
        self.assertIn("sweep: needs-key plain", r.stderr)
        r = self.run_sh("--sweep")
        self.assertIn("skipping needs-key — no credential group of it is fully set", r.stderr)

    def test_routed_names_are_redacted_and_exported_only_when_declared(self):
        # (the run path itself: RunPathRouteTest)
        text = RUN.read_text()
        loop = text[text.index("# Routed secrets ([secrets] route) leave this shell only here"):
                    text.index("coordinator run \"$s\"")]
        self.assertIn('extract_env_names "$HERE/scenarios/$s.toml" | grep -qx "$_n"', loop)
        self.assertIn('export "$_n"', loop)
        red = text[text.index("redact() ("):text.index('exec "$ARENA/bin/redact"')]
        self.assertIn('export "$_n"', red)
        self.assertEqual(text.count('export "$_n"'), 2, "exported somewhere else too")
        after = text[text.index("coordinator run \"$s\""):]
        self.assertIn('export -n "$_n"', after.split("set -e", 1)[0])
        self.assertIn('REDACT_NAMES="$REDACT_NAMES $_n"', text)


FAKE_DOCKER = r"""#!/usr/bin/env bash
# a fake docker: the arena's services are "up" and healthy; a coordinator
# run records which -e names it was given and what its environment holds,
# and writes the report the run loop looks for. Any other call that can see
# a routed value says so.
case " $* " in
  *" coordinator run "*) ;;
  *) [ -z "${SUBJECT_KEY:-}" ] || echo "other call sees SUBJECT_KEY: $1 $2" >> "$FIX/docker.log" ;;
esac
case "$*" in
  ps\ *) echo cid1; exit 0 ;;
  inspect\ *) echo healthy; exit 0 ;;
  stop\ *) exit 0 ;;
esac
[ "$1" = compose ] || exit 0
args=" $* "
case "$args" in
  *" run "*" coordinator run "*)
    suite=${args##* coordinator run }; suite=${suite%% *}
    given=""; prev=""; dir=""
    for a in "$@"; do
      if [ "$prev" = -e ]; then
        case "$a" in GENTAR_REPORT_DIR=/out/*) dir=${a#GENTAR_REPORT_DIR=/} ;; GENTAR_SCENARIOS_DIR=*) ;; *) given="$given $a" ;; esac
      fi
      prev=$a
    done
    {
      echo "suite=$suite given=$given"
      for n in SUBJECT_KEY OTHER_KEY; do
        [ -n "${!n:-}" ] && echo "suite=$suite env-has=$n value-ok=$([ "${!n}" = "$EXPECT" ] && echo yes || echo no)"
      done
      env | cut -d= -f1 | grep '^GENTAR_ROUTE_' | sed "s/^/suite=$suite slot-in-env=/"
    } >> "$FIX/docker.log"
    echo "Reproduce: \`x\`" > "$dir/report-$suite-$$.md"
    exit 0 ;;
  *" run "*" dashboard "*) exit 1 ;;
esac
exit 0
"""

FAKE_REDACT = r"""#!/usr/bin/env bash
# a fake bin/redact: records which named values it can see
for n in $(printf '%s\n' $GENTAR_REDACT_NAMES | sort -u); do
  case "$n" in SUBJECT_KEY|OTHER_KEY) [ -n "${!n:-}" ] && echo "redact sees $n" >> "$FIX/redact.log" ;; esac
done
exit 0
"""


@unittest.skipUnless(RUN.exists() and shutil.which("git"), "the kit is not in the image build context")
class RunPathRouteTest(unittest.TestCase):
    """The real run path, with a fake engine and a fake docker: a routed
    secret reaches the coordinator of the suite declaring it, and no other
    (agy, second look on the secret route, 2026-10-08)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        eng = self.tmp / "engine"
        (eng / "bin").mkdir(parents=True)
        (eng / ".env.example").write_text("")
        shutil.copytree(ROOT / "migrations", eng / "migrations")
        (eng / "bin" / "redact").write_text(FAKE_REDACT)
        (eng / "bin" / "redact").chmod(0o755)
        g = lambda *a: subprocess.run(["git", "-C", str(eng), *a], check=True, capture_output=True,
                                      env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                                           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})
        g("init", "-q", "-b", "main")
        g("add", "-A")
        g("commit", "-q", "-m", "fake engine")
        self.engine = eng
        self.fix = self.tmp / "fix"
        self.fix.mkdir()
        (self.tmp / "bin").mkdir()
        (self.tmp / "bin" / "docker").write_text(FAKE_DOCKER)
        (self.tmp / "bin" / "docker").chmod(0o755)
        (self.tmp / "key").write_text("not-a-real-key\n")

    SCENARIOS = {"needs-key": 'credentials = ["SUBJECT_KEY"]\n', "plain": ""}

    def run_suites(self, *suites, slot=True, **env):
        _, repo = kit_repo('[secrets]\nroute = ["SUBJECT_KEY", "OTHER_KEY"]\n', self.SCENARIOS)
        self.addCleanup(shutil.rmtree, repo.parent, ignore_errors=True)
        e = {k: v for k, v in os.environ.items()
             if not k.startswith(("GENTAR_", "GITHUB_")) and k not in ("SUBJECT_KEY", "OTHER_KEY", "CI")}
        e.update(PATH=f"{self.tmp / 'bin'}:{os.environ['PATH']}", FIX=str(self.fix), EXPECT=SECRET,
                 GENTAR_REPO_URL=str(self.engine), GENTAR_REF="main",
                 GENTAR_BENCH_HOST="bench.test", GENTAR_BENCH_USER="u",
                 GENTAR_BENCH_KEY_FILE=str(self.tmp / "key"), GENTAR_LOCK_DIR=str(self.tmp),
                 **env)
        if slot:
            e["GENTAR_ROUTE_1"] = SECRET
        r = subprocess.run(["/bin/bash", "gentar/run.sh", *suites], cwd=repo, env=e,
                           capture_output=True, text=True, timeout=120)
        self.assertNotIn(SECRET, r.stdout + r.stderr, "a routed value was printed")
        log = (self.fix / "docker.log").read_text() if (self.fix / "docker.log").exists() else ""
        red = (self.fix / "redact.log").read_text() if (self.fix / "redact.log").exists() else ""
        return r, log, red

    def test_only_the_declaring_suite_gets_it_before_and_after(self):
        r, log, red = self.run_suites("needs-key", "plain", "needs-key")
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        lines = log.splitlines()
        given = [l for l in lines if " given=" in l]
        self.assertEqual(len(given), 3, log)
        self.assertEqual([l.split()[0] for l in given],
                         ["suite=needs-key", "suite=plain", "suite=needs-key"])
        self.assertIn(" SUBJECT_KEY", given[0])
        self.assertNotIn("SUBJECT_KEY", given[1])          # not declared by plain
        self.assertIn(" SUBJECT_KEY", given[2])
        has = [l for l in lines if "env-has=" in l]
        self.assertEqual(has, ["suite=needs-key env-has=SUBJECT_KEY value-ok=yes"] * 2)
        self.assertNotIn("OTHER_KEY", log)                     # routed, but no slot value
        self.assertNotIn("slot-in-env", log)                  # slots never reach a child
        self.assertNotIn("other call sees", log)
        # every report is redacted with the routed value in view
        self.assertEqual(red.splitlines(), ["redact sees SUBJECT_KEY"] * 3)

    def test_the_coordinator_is_told_which_names_carry_a_secret(self):
        # names only; it scrubs them even when declared in pass_env
        r, log, _ = self.run_suites("needs-key", "plain")
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        given = [l for l in log.splitlines() if " given=" in l]
        self.assertIn(" GENTAR_REDACT_NAMES=SUBJECT_KEY", given[0])
        self.assertNotIn("GENTAR_REDACT_NAMES", given[1])

    def test_without_a_slot_a_routed_name_still_goes_only_to_its_suite(self):
        # set (and exported) by the caller by hand -- a developer's shell, a
        # runner's environment -- with no slot: before, the route was not
        # even read, and the name went in FORWARD to every suite (agy on #79)
        r, log, red = self.run_suites("needs-key", "plain", slot=False, SUBJECT_KEY=SECRET)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        given = [l for l in log.splitlines() if " given=" in l]
        self.assertIn(" SUBJECT_KEY", given[0])
        self.assertNotIn("SUBJECT_KEY", given[1])
        has = [l for l in log.splitlines() if "env-has=" in l]
        self.assertEqual(has, ["suite=needs-key env-has=SUBJECT_KEY value-ok=yes"])
        self.assertNotIn("other call sees", log)
        self.assertEqual(red.splitlines(), ["redact sees SUBJECT_KEY"] * 2)

    def test_a_name_in_an_inline_comment_is_not_a_declaration(self):
        self.SCENARIOS = {"needs-key": 'credentials = ["SUBJECT_KEY"]\n',
                          "commented": 'pass_env = ["PLAIN_VAR"]  # was "SUBJECT_KEY"\n'}
        r, log, _ = self.run_suites("commented", "needs-key")
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        given = [l for l in log.splitlines() if " given=" in l]
        self.assertEqual(given[0].split()[0], "suite=commented")
        self.assertNotIn("SUBJECT_KEY", given[0])
        self.assertIn(" SUBJECT_KEY", given[1])


class CoordinatorScrubsRoutedNamesTest(unittest.TestCase):
    """The engine half: a routed secret a suite declares in pass_env, not as
    a credential, is scrubbed from the report, the CI log and the spans when
    the kit names it in GENTAR_REDACT_NAMES (agy on #79). pass_env is
    otherwise for non-secrets, and stays readable."""

    def run_leaky(self, **extra):
        from unittest import mock
        from gentar import coordinator as coord
        from gentar.config import Config
        from gentar.spans import Spans
        printed, rows, written = [], [], []

        class Bench:
            push_before_create = True
            def workspace(self, name): return f"/ws/{name}"
            def preflight(self): return []
            def create(self, *a, **k): raise RuntimeError(f"create failed: export K={SECRET}")
            def template_digest(self, tag): return ""
            def exec(self, *a, **k): return 1, ""
            def rm(self, name): pass

        def insert(self, *a):
            rows.append(a)

        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as out:
            (Path(d) / "leaky.toml").write_text(
                '[scenario]\nname = "leaky"\npass_env = ["SUBJECT_KEY"]\n'
                '[oracle]\nsteps = ["true"]\n')
            env = {"GENTAR_SCENARIOS_DIR": d, "GENTAR_BENCH_HOST": "bench.example.org",
                   "GENTAR_BENCH_USER": "arena", "GENTAR_REPORT_DIR": out,
                   "SUBJECT_KEY": SECRET, **extra}
            with mock.patch.dict(os.environ, env, clear=True):
                c = Config()
                with mock.patch.object(coord, "make_bench", return_value=Bench()), \
                     mock.patch.object(Spans, "_insert", insert), \
                     mock.patch("builtins.print",
                                side_effect=lambda *a, **k: printed.append(" ".join(map(str, a)))):
                    rc = coord._run("leaky", c)
            for p in Path(out).glob("report-*.md"):
                written.append(p.read_text())
        self.assertEqual(rc, 1)
        self.assertTrue(written)
        return "\n".join(written), "\n".join(printed), repr([r for r in rows if "run.end" in r])

    def test_a_routed_pass_env_secret_is_scrubbed_everywhere(self):
        report, log, spans = self.run_leaky(GENTAR_REDACT_NAMES="SUBJECT_KEY not;a-name")
        self.assertNotIn(SECRET, report)
        self.assertNotIn(SECRET, log)
        self.assertNotIn(SECRET, spans)
        self.assertIn("«redacted:SUBJECT_KEY»", report)

    def test_unnamed_pass_env_stays_readable(self):
        # which is why the kit has to name the routed ones
        report, _, _ = self.run_leaky()
        self.assertIn(SECRET, report)


if __name__ == "__main__":
    unittest.main()
