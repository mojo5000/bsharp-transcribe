# /start — Begin a new task

Start a new task in its own **session worktree**, cut from a fresh base. `/start` never switches branches in the checkout the session was opened in: the work happens in the worktree, and the session continues there.

## Input

The user names a tracker issue or describes a task.

**Examples:**
- `/start BST-12`
- `/start add a progress bar to the transcribe command`

## Steps

1. **Parse the task.** Decide which case it is:
   - **A tracker issue**: the task names one (`BST-12`, "work BST-12") or plainly maps to one you can find. Never invent an issue, and never borrow an unrelated one to have something to bind.
   - **No issue fits**: pick a 2–4 word kebab-case slug from the task intent.

   If the case or the name is ambiguous, ask before creating anything.

2. **Check where you are.** Run `blockhead session where`. It prints the tracker instance this session targets and the checkout, and warns when they differ. If you are already in a session worktree for this task, continue there and skip step 3; if it is bound to a different issue, ask whether this is a new task.

3. **Create (or reuse) the session worktree:**
   - **Tracker issue:**
     ```bash
     blockhead work prepare BST-N
     ```
     It cuts a `session-…` worktree off a fresh `origin/<base>` (the repository's default branch), pins the tracker instance into it, binds the issue, and moves the issue to In Progress. Run again, it reuses the existing worktree. Add `--base <branch>` to cut from (and PR into) another branch that exists on origin.
   - **No issue:**
     ```bash
     blockhead work prepare --project BST --name <slug>
     ```
     A worktree for the project with no issue bound. `--name` keeps it apart from other parallel worktrees for the same project.

4. **Hand the session over to the worktree.** Tell the user the worktree's path and that the session continues there: `blockhead work open BST-N` (or `blockhead work open BST`) launches Claude in it, or they can `cd` to the path. Every later step (editing, `/test`, `/ship`) runs in the worktree.

5. **Announce the task** in one sentence, plus the branch: "Prepared `BST-12` in `<path>` on `<branch>`."

6. **Do NOT start coding yet.** Wait for the user to confirm or elaborate.

## Session binding

`work prepare BST-N` binds the issue. Inside an existing worktree (for example a `--project` one), `blockhead session start BST-N` binds it instead.

- **During the work:** `blockhead session note "…"` for findings, scope changes and decisions a reader of the issue would be surprised by. A handful per task, not a running commentary.
- **At ship:** `/ship` runs `blockhead session pr`, which links the PR to the bound issue.
- **Untracked work is fine.** If no issue fits, say "untracked" once and move on.
- **A PR for another issue:** use `blockhead issue link-pr BST-N <url>`, never `session pr` (it always links to the bound issue).

## Rules

- Never branch, check out, or pull in the checkout the session was opened in
- Never work directly on the base branch
- Conventions for the code itself are in `CLAUDE.md`
