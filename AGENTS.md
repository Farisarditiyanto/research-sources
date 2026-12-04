# AGENTS.md

See `CONTRIBUTING.md` for repository rules, offline test constraints, and setup.

## Commands

- Setup: `uv sync --locked`
- Check: `uv run pytest -q` (includes Node.js page script tests via `tests/test_page_scripts.py`; must run as a non-root user so `chmod(0)` permission checks apply)

`.hoplite/settings.json` mirrors the setup and test commands above: whenever you change the test command, update `.hoplite/settings.json` too.
