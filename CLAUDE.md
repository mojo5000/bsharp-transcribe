# CLAUDE.md

bsharp-transcribe turns a recording of a piano piece into MIDI. It is a small wrapper around
[Transkun](https://github.com/Yujia-Yan/Transkun), with an installer and a menu. It is
open source (Apache-2.0) and stands alone: it shares no code with any other product.

## Layout

- `pyproject.toml`: the project, managed with uv. Commit `uv.lock` with any dependency change.
- `src/bsharp_transcribe/`: the package (src layout).
- `tests/`: pytest tests, mirroring the package's modules.
- `README.md`: for users (install, use, formats, devices, speed, licenses). `docs/usage.md`
  is the full command reference and `docs/protocol.md` the JSON-lines contract; keep them in
  step with the CLI.
- `scripts/check.sh`: the one quality check (ruff, ruff format, pytest).
- `run`: runs this working copy's CLI (`uv run bsharp-transcribe "$@"`); with no arguments,
  the menu.
- `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `CHANGELOG.md`: for outside
  contributors. CONTRIBUTING restates the rules below for people; keep the two in step.
- `THIRD_PARTY_NOTICES.md`: every runtime package in `uv.lock` with its license, and the
  model's authors, papers and training data.
- `.github/`: issue and PR templates, and the CI, secret-scan and DCO workflows.
- `blockhead.toml`: how blockhead runs agents here (placeholder static service, a `uv sync`
  hook, and the gate checks below).
- `.claude/commands/`: `/start` (a session worktree via `blockhead work prepare`), `/test`
  (pytest for the touched modules) and `/ship` (the full gate, commit, PR).

## Checks

blockhead runs these from `blockhead.toml`'s `[gate]` (`defaults = "none"`, so nothing else
runs). `blockhead repo checks bsharp-transcribe --ref <ref>` prints the effective plan.

- **Before delivery:** `./scripts/check.sh` for any code change, plus gitleaks. A docs-only
  change (`docs/`, `*.md`) runs gitleaks alone.
- **Before merge, on the merged result, and on each new trunk tip:** `./scripts/check.sh`.
- **Setup** for the worktrees those checks run in: `uv sync --locked`.

GitHub Actions also runs `./scripts/check.sh` on macOS, Linux and Windows, gitleaks, and a
DCO sign-off check, on every pull request. Contributors outside blockhead see only these.

## Rules

- Use `uv run` for all Python (`uv run pytest`, `uv run python -m …`), never bare `python`.
- Run `./scripts/check.sh` before committing. The pre-delivery gate runs exactly this, so
  green locally means green at the gate.
- **Tests never download a model or run real inference.** Transkun and its checkpoint are
  heavy; tests mock the transcriber at its boundary and use tiny fixture files. A test that
  needs the real model is opt-in, never part of `check.sh`.
- **Licenses.** A new dependency may be permissive (MIT, BSD, Apache-2.0, ISC, PSF) or weak
  copyleft (LGPL, MPL), used unmodified as a separate library and never redistributed. A GPL
  or AGPL dependency needs the user's decision first, since it makes the combined program
  GPL; GPLv2-only is incompatible with Apache-2.0 and can't be used. Model weights are never
  committed to this repo; they are downloaded at install time from their upstream. Every
  runtime package in `uv.lock`, direct or transitive, has a row in
  `THIRD_PARTY_NOTICES.md` (`tests/test_third_party_notices.py` fails otherwise); a new
  direct dependency also gets a row in the README's Licenses table. The model's authors,
  papers and training data (MAESTRO, CC BY-NC-SA 4.0) stay named in both files.
- **Every source file** (`.py`, `.sh`) starts with `# SPDX-License-Identifier: Apache-2.0`,
  after any shebang; the same test checks it.
- **Sign off every commit** (`git commit -s`): the DCO check fails a PR with a commit whose
  message lacks `Signed-off-by:` matching its author.
- Add a line under "Unreleased" in `CHANGELOG.md` for any change a user would notice.
- Base branch is `dev`; every PR targets it. Branch prefixes: `feature/`, `fix/`, `chore/`.
- PR titles under 70 characters; the body has a Summary and a Test plan.
