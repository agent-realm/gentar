"""gentar CLI. Exit codes: 0 pass · 1 fail · 2 usage/config error · 3 the
arena failed every time it tried (nothing is said about the subject)."""

import argparse

from gentar.config import Config
from gentar.coordinator import RunError, run
from gentar.scenarios import known_names


def main() -> int:
    parser = argparse.ArgumentParser(prog="gentar")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="run a scenario; exit code is the verdict")
    p_run.add_argument("scenario")

    p_build = sub.add_parser("build", help="the kit's [build]: once, on a bench of its own")
    p_build.add_argument("subject")
    p_build.add_argument("directory")

    sub.add_parser("ls", help="list known scenarios")

    args = parser.parse_args()
    if args.cmd == "ls":
        for name in known_names(Config()):
            print(name)
        return 0
    if args.cmd == "build":
        from gentar.build import build
        return build(args.subject, args.directory)
    try:
        return run(args.scenario)
    except RunError as exc:
        print(f"error: {exc}")
        return 2
