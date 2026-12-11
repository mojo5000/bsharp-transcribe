# /test — Write and run tests for the change

Write the tests that protect what this branch changed, then run them for the touched modules only.

## Steps

1. **Identify what changed:** `git diff origin/<base> --name-only`, then map each path under `src/bsharp_transcribe/` to its test file under `tests/`.

2. **Propose a test plan.** List what each test would cover and anything you'd skip and why. Wait for the user to approve, trim or extend it.

3. **Write the tests next to their peers:**
   - One `tests/test_<module>.py` per module; extend an existing file before adding one
   - Table-driven with `pytest.mark.parametrize` before a new test function
   - Mock Transkun at its boundary; never download a model or run real inference (`CLAUDE.md`)
   - A bug fix gets a regression test at the lowest layer that reproduces it

4. **Run the touched tests, quietly:**
   ```bash
   uv run pytest tests/test_<module>.py -q 2>&1 | tail -5
   ```
   Pull the full output only for a failure, and fix failures before finishing.

5. **Do NOT write tests for** config, docs, constants, thin wrappers, or behavior ruff already enforces.

## Rules

- Tests codify approved behavior, not speculative behavior
- Run the whole suite through `/ship`'s gate, not here
- Conventions are in `CLAUDE.md`
