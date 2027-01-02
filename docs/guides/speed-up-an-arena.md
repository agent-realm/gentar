# Guide: Make the full run quick, and its red mean something

**You want:** phase 2 in minutes rather than an hour, and no red run that is
only a registry having a bad day.

## 1. Build the subject once

When every suite starts by building the same program, every suite downloads
the same toolchain and compiles the same code. Say it once, in
`gentar/policy.toml`:

```toml
[build]
steps = ["""docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$WORKSPACE_DIR":/src -w /src golang:1.26 \
  sh -c 'GOCACHE=/tmp/gocache go build -o tool .' """]
outputs = ["tool"]        # files or directories, as paths in the checkout
timeout = 900             # seconds for each step; 900 is the default
```

Then take that step out of the suites. Each run now builds on a bench of its
own first, and every suite finds `$WORKSPACE_DIR/tool` in its checkout.

- A build that fails ends the run: no suite starts.
- No credential is given to the build.
- A suite that proves the build or the installation itself keeps its own steps.
- `outputs` may not be in `.git` or `gentar/`. An old file at that path is
  replaced.
- The dry-run does not run `[build]`. `prepare()` in `gentar/hooks.py` goes on
  standing in for it. It runs for suites with a step named in `SKIP_STEP_SUBSTR`, so
  name the step that installs the output, not only the build step you removed.

## 2. Run suites side by side

Set the repository variable `GENTAR_PARALLEL` (1 to 16; unset is 1). Locally
it is an environment variable:

```bash
GENTAR_PARALLEL=4 gentar/run.sh --sweep
```

It is a variable and not a policy because it says what the **bench host** can
carry. Each suite is a microVM; start with 3 or 4, and watch memory during a full run.

Suites that declare `credentials` or ask a judge take turns in one lane, so
the budget guard of each one sees what the ones before it spent. Each suite's
log is printed whole when it ends.

With an arena mirror, the variable is set in the mirror. A mirror made before
0.14.0 also needs the new `arena.yml`: `gentar/run.sh --update` names it.

## 3. Tell a broken arena from a broken product

Exit code `3` is an **arena fault**: a bench that could not be created, a name
server that timed out, a registry that answered 502, a sandbox that lost its
command. It says nothing about the subject.

- It is tried three times, each on a fresh bench. Each attempt writes a report.
- Only a fault is repeated. A failed step or assertion is final at once, so a flaky
  product is never retried into a pass.
- A run with a failure and a fault exits `1`: the failure is not hidden.
- It is still red. A release gate does not pass on it. Run it again.

What counts is a short list in `coordinator/gentar/faults.py`. A connection
that is refused or a host that is not found is **not** on it, since a mistake in
the product looks the same. A subject that takes its own machine down can read
as a fault: if `3` keeps coming back on one suite only, look at the suite.
