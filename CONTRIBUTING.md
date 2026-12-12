# Contributing to bsharp-transcribe

Thanks for helping. Bug reports, fixes, docs and features are all welcome. Everyone taking
part follows the [Code of Conduct](CODE_OF_CONDUCT.md).

- **A bug:** open an issue with the bug template. Include the output of
  `bsharp-transcribe doctor`; it answers most of the questions we'd ask.
- **A feature or a large change:** open an issue first, so we can agree on the shape before
  you spend time on code.
- **A security problem:** don't open an issue; follow [SECURITY.md](SECURITY.md).

## Set up

You need [uv](https://docs.astral.sh/uv/) and git. uv fetches Python 3.12 and everything else:

```sh
git clone https://github.com/mojo5000/bsharp-transcribe
cd bsharp-transcribe
uv sync
uv run bsharp-transcribe doctor
```

The first `uv sync` downloads PyTorch and Transkun with its checkpoint: about 300 MB on a Mac,
more on Linux. After that, `./run …` (or `uv run bsharp-transcribe …`) runs your working copy;
`./run` alone opens the menu.

## Make the change

- **Branch from `dev`**, named `feature/…`, `fix/…` or `chore/…`. `dev` is the trunk and
  every pull request targets it. `main` only follows the latest release.
- **Run the check before you push.** It is what CI runs:

  ```sh
  ./scripts/check.sh   # ruff, ruff format --check, pytest
  ```

- **Tests never download a model or run real inference.** They mock the transcriber at its
  boundary (see `tests/test_engine.py` and `tests/test_runner.py`) and use the tiny files in
  `tests/fixtures/`. One opt-in test loads the real checkpoint:
  `BST_REAL_MODEL=1 uv run pytest tests/slow`. It is never part of the check.
- **Start each new source file** (`.py` or `.sh`) with
  `# SPDX-License-Identifier: Apache-2.0`, after the shebang if it has one. The check fails
  without it.
- **Keep the docs in step.** [docs/usage.md](docs/usage.md) is the command reference and
  [docs/protocol.md](docs/protocol.md) the JSON-lines contract; a change to a command or an
  event updates them in the same pull request. Add a line under "Unreleased" in
  [CHANGELOG.md](CHANGELOG.md) for anything a user would notice.
- **Use `uv run`** for Python (`uv run pytest`, `uv run python -m …`), not a bare `python`.

### Dependencies

A new dependency may be permissive (MIT, BSD, Apache-2.0, ISC, PSF) or weak copyleft (LGPL,
MPL), used unmodified as a separate library; bsharp-transcribe never redistributes it. A GPL
or AGPL dependency would make the combined program GPL, so ask in an issue first. GPLv2-only
is incompatible with Apache-2.0 and can't be used. Add the package with `uv add`, commit
`uv.lock`, and add a row for it, and for any new package it brings, to
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md); a test fails until the table matches
`uv.lock`. Model weights are never committed: they come from their upstream at install time.

## Sign off your commits

bsharp-transcribe is licensed under the Apache License 2.0, and contributions come in under
the same license. Each commit must be signed off under the
[Developer Certificate of Origin](https://developercertificate.org/) (DCO): a line at the end
of the message stating that you wrote the change, or otherwise have the right to submit it
under the project's license.

```sh
git commit -s -m "Read AIFF-C files"
```

`-s` adds `Signed-off-by: Your Name <you@example.com>` from your git config. The name and
email must match the commit's author. A check on each pull request looks for the line. If you
forgot it, sign off the commits you already made and force-push:

```sh
git rebase --signoff origin/dev
git push --force-with-lease
```

## Open the pull request

- Target `dev`, with a title under 70 characters.
- In the body, write a **Summary** (what changed and why) and a **Test plan** (what you ran,
  and what you tried by hand). The template has both.
- CI runs the check on macOS, Linux and Windows, scans for secrets, and checks the
  sign-offs. A maintainer reviews once it is green.

## Releases (maintainers)

1. Set the version in `pyproject.toml`, run `uv lock`, and move "Unreleased" in
   `CHANGELOG.md` under the new version.
2. Change the tag in the README's install lines and in `scripts/bootstrap.sh` (`git grep -n
   'v0\.'` finds them all).
3. Merge to `dev`, then tag the merge: `git tag -a vX.Y.Z -m "bsharp-transcribe X.Y.Z"` and
   `git push origin vX.Y.Z`.
4. Fast-forward `main` to the tag (`git push origin vX.Y.Z^{commit}:refs/heads/main`), and
   publish a GitHub release from the tag with the changelog entry as its notes.

## Files for AI agents

The maintainers also work with AI coding agents. `CLAUDE.md`, `blockhead.toml` and `.claude/`
configure them; you can ignore those files. `CLAUDE.md` restates the rules above, so a change
to how the project works updates both.
