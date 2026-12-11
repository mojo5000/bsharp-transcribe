#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Install bsharp-transcribe on macOS or Linux, then check the install.
#
#   sh scripts/bootstrap.sh
#   curl -LsSf https://raw.githubusercontent.com/mojo5000/bsharp-transcribe/v0.1.0/scripts/bootstrap.sh | sh
#
# Installs uv with its official installer when `uv` is missing, installs the tool with
# `uv tool install` from git at the release tag, then runs `bsharp-transcribe doctor` and exits
# with its status. Safe to run again. BSHARP_TRANSCRIBE_REF installs another tag or branch.
set -eu

REPO="https://github.com/mojo5000/bsharp-transcribe"
REF="${BSHARP_TRANSCRIBE_REF:-v0.1.0}"
PYTHON="3.12"

say() {
    printf '==> %s\n' "$*"
}

die() {
    printf 'bootstrap: %s\n' "$*" >&2
    exit 1
}

# uv fetches the tool and one of its dependencies with git. On a Mac without the Command Line
# Tools, /usr/bin/git is only a stub that fails, so check git runs rather than that it exists.
if ! git --version >/dev/null 2>&1; then
    if [ "$(uname -s)" = "Darwin" ]; then
        die "git is missing. Run 'xcode-select --install', finish the install, then run this again."
    fi
    die "git is missing. Install it with your package manager, then run this again."
fi

UV_BIN="${XDG_BIN_HOME:-$HOME/.local/bin}"
# The uv installer adds uv to the shell's startup files, which this shell has already read; an
# earlier run may have installed it there without this terminal seeing it yet.
if ! command -v uv >/dev/null 2>&1 && [ -x "$UV_BIN/uv" ]; then
    PATH="$UV_BIN:$PATH"
    export PATH
fi

if ! command -v uv >/dev/null 2>&1; then
    say "Installing uv"
    if command -v curl >/dev/null 2>&1; then
        curl -LsSf https://astral.sh/uv/install.sh | sh
    elif command -v wget >/dev/null 2>&1; then
        wget -qO- https://astral.sh/uv/install.sh | sh
    else
        die "neither curl nor wget is installed, so uv can't be downloaded."
    fi
    PATH="$UV_BIN:$PATH"
    export PATH
    command -v uv >/dev/null 2>&1 || die "uv installed but isn't on PATH; open a new terminal and run this again."
fi

say "Installing bsharp-transcribe ($REF)"
uv tool install --python "$PYTHON" "git+$REPO@$REF"

# Put uv's tool directory on PATH for new terminals; harmless when it already is.
uv tool update-shell >/dev/null 2>&1 || true

say "Checking the install"
exec "$(uv tool dir --bin)/bsharp-transcribe" doctor
