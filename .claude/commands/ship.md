# /ship — Run the gate, commit, and open a PR

Finalize the current branch and open a pull request against the repository's base.

## The gate

```bash
blockhead gate run --full
```

The gate is defined only in `blockhead.toml` (`[gate]`): the full plan runs `./scripts/check.sh` (ruff, ruff format, pytest) plus a gitleaks scan of the branch's commits and the index. `/ship` lists no commands of its own; to change what the gate runs, edit `blockhead.toml`. The verb exits non-zero when any step fails; add `--report` for the step-by-step output.

The secret scan reads the branch's commits and the index, so **stage before the gate runs**.

## Steps

### 1. Stage

`git add` the relevant files (be specific, not `git add -A`). Commit `uv.lock` with any dependency change.

### 2. Run the gate

Run `blockhead gate run --full`. If any step fails, fix it, re-stage, and re-run.

- **gitleaks finds a leak**: STOP. Remove the secret and re-stage, or, for a documented placeholder or known false positive, add a narrow allowlist entry and re-stage.
- **Tests fail**: stop and report. Do not create a PR with failing tests.
- **New logic with no new tests**: ask "No new tests for this branch. Want to run `/test` first, or ship without?"

### 3. Commit

- Show the user the file list and a short diff summary
- Commit with a message focused on *why*, not *what*

### 4. Push and open the PR

- `git push -u origin <branch-name>`
- The base is `work_base` in `.blockhead/config.toml` when the worktree was prepared with `--base`, else the repository's default branch (`gh repo view --json defaultBranchRef -q .defaultBranchRef.name`)
- `gh pr create --base <base>`:
  - Title: short (<70 chars)
  - Body: `## Summary` (bullet points) + `## Test plan` (what was run: the full gate)

### 5. Link the PR to its tracker issue

If `blockhead session where` shows a bound issue, run:

```bash
blockhead session pr <pr-url>
```

It links the PR on the bound issue and moves the issue per the project's completion policy. If nothing is bound, skip this step and report "untracked". Never invent an issue to link to.

### 6. Report

Show the PR URL and a one-line summary.

## Rules

- **Never skip the gate**, and re-stage after any fix so the secret scan sees what will be committed
- **Commit before any history operation** (rebase/pull); never rebase or pull a dirty tree
- Never push to the base branch directly
- Do not delete the branch after creating the PR
