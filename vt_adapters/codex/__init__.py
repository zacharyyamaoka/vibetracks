"""``vt-adapter-codex``: OpenAI Codex's local logs in, ``vt-event/1`` lines and a ``vt-adapter/1`` status line out.

PEP 0011 §2.3 and §2.7; core build plan step 1, lane C. Stdlib only, and it never imports ``vibetracks``: an adapter
speaks the file contracts and nothing else (PEP 0010, "Layers"), so it could live in its own package.

    vt-adapter-codex poll         new vt-event/1 lines, then one vt-adapter/1 status line (vt ingest runs it)
    vt-adapter-codex hook         one Codex hook call on stdin -> one spool file; prints nothing (opt-in, N6b)
    vt-adapter-codex session-env  inside a Codex session: which session this is (CODEX_THREAD_ID)
    vt-adapter-codex doctor       what it can see, why sees_all is what it is, and the opt-in hooks.json lines
    vt-adapter-codex said         a person's own messages in a window, one JSON line each (``vt feedback mine``, said.py)
    vt-adapter-codex classify     stdin {messages, tracks}: the feedback in them, as JSON (``vt feedback mine``)

**What it reads** (``$CODEX_HOME``, else ``~/.codex``):

- ``sessions/YYYY/MM/DD/rollout-<local start>-<thread id>.jsonl`` and ``archived_sessions/rollout-*.jsonl``. The first
  ``session_meta`` line names the thread (``id``), its root (``session_id``), its parent (``parent_thread_id``, a
  subagent), its cwd, git branch and origin, and who started it (``originator``, ``source``). ``event_msg``
  ``task_started`` / ``task_complete`` / ``turn_aborted`` carry the turn id; ``turn_context`` the model and cwd; the
  ``response_item`` lines the model wrote are activity. A forked thread repeats its source's ``session_meta`` as a
  second line: only the first is the thread's own.
- ``session_index.jsonl``: ``{id, thread_name, updated_at}``, the titles.
- ``state_*.sqlite``: recent native archive flags and their thread metadata, read-only. This also covers compressed
  rollouts. Their activity remains unavailable to the stdlib transcript reader and is reported in ``problem``.

**What it never emits** to ``vt ingest`` (PEP 0011 §2.3 "Metadata only"): prompts, assistant text, reasoning, tool input or output,
commands, error message text, account or user ids. A canary test plants strings in every one of those fields. ``said``
prints a person's words to the process that asked, as Claude's does, and sends them nowhere.

**Liveness.** Codex's logs say nothing about whether a process is running, and Codex records no approval requests in
them. So without hooks the status line says ``sees_all: false`` with empty ``open`` and ``unsure`` lists: every Codex
session's process liveness reads null (unknown), and no asks are emitted. Native archive and restore observations are
recorded independently of process liveness. WHY not guess from the rollout's mtime: a
session idle for an hour is still open, and a crashed one stops writing too; a guess would flip between the two.
With the opt-in hooks (N6b), the SessionStart hook records the Codex process's pid by walking the real parent chain,
and poll lists a session as ``open`` only while that pid is alive with the start time it recorded.
"""

NAME = "codex"
#: The env var Codex sets for the commands it runs inside a session (found in the Codex 0.160 binary's strings).
SESSION_ENV = "CODEX_THREAD_ID"
__version__ = "0.1.0"
