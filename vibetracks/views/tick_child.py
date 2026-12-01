"""vt serve's tick in a process of its own: ``core.service.loop``, steered over stdin, reporting over stdout.

WHY a process and not vt serve's thread (2026-11-30): a state pass is tens of seconds of CPU on Zach's tree (94 s cold,
measured), and the tick runs one every 10-30 s, so the thread held the GIL most of the time. Every page request waited
its turn behind it: 0.3 ms per box file with the tick idle, 20 ms p50 / 110 ms p90 / over 1 s worst with a pass running,
and a track's Overview reads ~113 files, so opening a prebuilt track took seconds. Here the pass has a core of its own,
keeps its warm caches between passes (one long-lived child, never one per pass), and vt serve answers pages at once.

Protocol, one line each way:

- stdin  ``wake`` | ``person`` (a wake for a person's file) | ``read 0`` / ``read 1`` (the page-demand answer, sent when
  it changes) | ``stop``. End of stdin (vt serve died) stops the loop after the pass in flight and exits.
- stdout ``say <json text>`` per pass line (what ``Ticker._say`` echoes and pushes on), ``exit <code>`` when the loop
  returns, ``error <json text>`` when it raised.
"""

from __future__ import annotations

import json
import os
import sys
import threading

#: After stdin closes (vt serve is gone), how long the pass in flight gets before the process ends anyway.
ORPHAN_JOIN_S = 15.0


def main(argv: list[str]) -> int:
    interval = float(argv[0])
    steps = tuple(argv[1].split(",")) if len(argv) > 1 and argv[1] else ()
    stop, wake, person = threading.Event(), threading.Event(), threading.Event()
    reading = [True]                    # WHY True until told: the first pass computes anyway (service.loop)
    out = threading.Lock()

    def send(kind: str, text: str) -> None:
        with out:
            sys.stdout.write(f"{kind} {json.dumps(text)}\n")
            sys.stdout.flush()

    def listen() -> None:
        for line in sys.stdin:
            word, _, rest = line.strip().partition(" ")
            if word == "wake":
                wake.set()
            elif word == "person":
                person.set()
                wake.set()
            elif word == "read":
                reading[0] = rest.strip() == "1"
            elif word == "stop":
                break
        stop.set()
        wake.set()
        # WHY a timer: the parent is gone or asked to stop; a pass that never ends must not outlive it for good
        threading.Timer(ORPHAN_JOIN_S, lambda: os._exit(0)).start()

    threading.Thread(target=listen, name="vt-tick-child-stdin", daemon=True).start()
    from ..core import service  # noqa: PLC0415 - imported after the reader runs, so a stop during import is seen

    try:
        code = service.loop(stop, interval=interval, say=lambda text: send("say", str(text)), steps=steps, wake=wake,
                            person=person, demand=lambda: reading[0])
    except Exception as exc:  # noqa: BLE001 - reported to vt serve, which keeps serving the last bundle
        send("error", f"{type(exc).__name__}: {exc}")
        return 1
    send("exit", str(code))
    return 0


if __name__ == "__main__":
    os._exit(main(sys.argv[1:]))
