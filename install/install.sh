#!/bin/sh
# Vibe Tracks, one line on Linux and macOS (PEP 0011 §8):
#
#   curl -LsSf https://vibetracks.dev/install.sh | sh
#   curl -LsSf https://vibetracks.dev/install.sh | sh -s -- --no-service      (options go to `vibetracks install`)
#
# It finds uv (or installs it with astral's own installer), then runs `uvx vibetracks install`, which installs the
# tool, runs `vt init` and `vt doctor`, and installs the logon service (vibetracks/install/installer.py).
# Run it again to upgrade: it reinstalls from the same source.
#
#   VT_INSTALL_FROM    what to install: a PyPI name (default vibetracks), a wheel, a checkout or a git URL
#   VT_NO_MODIFY_PATH  1: leave your shell profile alone (uv's tool bin folder is then yours to put on PATH)
#
# WHY everything sits in main(), called on the last line: `curl | sh` runs what has arrived so far, and a download cut
# off halfway must run nothing.
set -eu

say() { printf 'vibetracks: %s\n' "$*" >&2; }

find_uv() {
    if command -v uv >/dev/null 2>&1; then command -v uv; return 0; fi
    for candidate in "${XDG_BIN_HOME:-$HOME/.local/bin}/uv" "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
        if [ -x "$candidate" ]; then printf '%s\n' "$candidate"; return 0; fi
    done
    return 1
}

main() {
    from="${VT_INSTALL_FROM:-vibetracks}"
    if ! uv="$(find_uv)"; then
        command -v curl >/dev/null 2>&1 || { say "needs curl (or install uv yourself: https://docs.astral.sh/uv/)"; exit 1; }
        say "installing uv first, with its own installer (https://astral.sh/uv)"
        if [ "${VT_NO_MODIFY_PATH:-0}" = 1 ]; then
            curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh
        else
            curl -LsSf https://astral.sh/uv/install.sh | sh
        fi
        uv="$(find_uv)" || { say "uv was installed but is not where its installer puts it; open a new shell and rerun"; exit 1; }
    fi
    say "uv: $uv; installing $from"
    "$uv" tool run --from "$from" vibetracks install --from "$from" "$@"
    if [ "${VT_NO_MODIFY_PATH:-0}" != 1 ]; then
        # puts uv's tool bin folder (where vt is) on PATH in your shell profile, once; open a new shell after
        "$uv" tool update-shell || say "could not update your shell profile: put \"$("$uv" tool dir --bin)\" on PATH"
    fi
}

main "$@"
