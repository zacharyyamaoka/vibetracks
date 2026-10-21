"""Installing Vibe Tracks on a machine (PEP 0011 §8): ``vibetracks install`` and ``vt service install``.

- ``installer``: the steps the one install line runs (uv tool install, vt init, vt doctor, vt service install).
- ``service``: the logon service that runs ``vt service run`` (systemd user unit, launchd agent, Task Scheduler task).
- ``windows``: the Windows-only probe the installer needs (is this process inside a packaged app?).

Nothing here runs at import: every module only defines functions (tests/test_packaging.py checks it).
"""
