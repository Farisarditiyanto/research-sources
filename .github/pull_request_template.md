<!--
Read CONTRIBUTING.md first. One problem per pull request.
Title: a conventional commit in plain words, such as "fix(x): skip reply chains in x replies".
-->

## Problem

<!-- What fails or is missing, with the command that shows it. Link the issue. A new source, command or backend needs an issue that agreed to it first. -->

## Change

<!-- How this fixes it. -->

## Verification

<!-- The commands you ran and what they printed: the new or changed test, and the real command against the live source where you could run it. Say what you could not check. -->

## Checklist

- [ ] `uv run pytest -q` passes, and the new behaviour has a test on a recorded answer in `tests/fixtures/`.
- [ ] No new runtime dependency, API key, paid service or proxy.
- [ ] No cookie, token or account ID in source, fixtures or output. New fixtures hold public data only.
- [ ] No skipped test and no suppression (`# noqa`, `# type: ignore`, `pytest.mark.skip`).

<!-- If an agent wrote this, end with the model and harness. -->
