"""Arena faults: a run that stopped because the arena broke, not the subject.

A registry that answers 502, a name server that times out, a sandbox that
loses the command it was running. None of them says anything about the
software under test, so none may read as "fail": whoever acts on a red run
(a person, or an agent asked to repair the product) would repair something
that is not broken. Such a run is tried again on a fresh bench, and when it
keeps happening it ends with its own exit code, 3, never with 1.

What counts is narrow on purpose:
- the bench host's own operations (create a bench, deliver the subject,
  reach it at all), which run none of the subject's code;
- a failed STEP whose output carries one of the signatures below. Each is a
  failure that goes away by itself: a timeout or a 5xx, never "host not
  found" or "connection refused", which a typo in the product also prints.

An assertion is never a fault, whatever it printed: it is the verdict.
"""

import re

ATTEMPTS = 3            # benches a run may use up before the fault is its end
PAUSE = 10              # seconds before the second attempt, twice that before the third
EXIT_FAULT = 3


class ArenaFault(AssertionError):
    """The arena failed. Says nothing about the subject."""


SIGNATURES = [(name, re.compile(rx, re.I)) for name, rx in (
    ("the sandbox lost the command it was running",
     r'exec not found: request failed: 404 Not Found: exec "[0-9a-f]{12,}" not found'),
    ("a name server did not answer in time",
     r"\blookup \S+(?: on \S+)?: (?:[^\n]*: )?i/o timeout|temporary failure in name resolution"),
    ("a container registry failed",
     r"^(?:docker|error)[^\n]*(?:unexpected status(?: code)? from (?:GET|HEAD) request to|"
     r"received unexpected HTTP status:)[^\n]*\b50[0-4]\b"),
    ("a container registry failed",
     r"^(?:docker|error)[^\n]*(?:TLS handshake timeout|toomanyrequests|"
     r"request canceled while waiting for connection)"),
)]


def signature(text: str) -> str:
    """What broke, in words, or "" when nothing here is a known arena fault."""
    for line in (text or "").splitlines():
        for name, rx in SIGNATURES:
            if rx.search(line.strip()):
                return name
    return ""
