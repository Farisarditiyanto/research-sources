# Contributing

Bug fixes are welcome, and a small one needs no issue first. For a new source, command or backend, [open a request](https://github.com/SamuelZ12/research-sources/issues/new?template=source_request.yml) before you write it, so you learn whether it fits before you spend the time.

## Setup

```sh
git clone https://github.com/SamuelZ12/research-sources
cd research-sources
uv sync
uv run pytest -q
```

The tests also run the browser page scripts under Node.js, so install Node first. GitHub Actions runs the offline suite on pull requests and pushes to `main`.

## What a change must keep true

- **Tests stay offline.** A guard in `tests/conftest.py` fails any test that opens a real network connection. New behaviour comes with a test built on a recorded answer in `tests/fixtures/`.
- **Runtime dependencies stay empty.** Programs such as `yt-dlp` and `ego-browser` are run as subprocesses, never imported.
- **Stop requests on a rate-limited backend.**
- **No secrets anywhere.** No cookie, token or account ID in source, fixtures, test output or commit messages. Run `gitleaks dir . --redact --no-banner` before you commit.
- **A failure never becomes an `ok` result.** No `except` that swallows an error, and a page `rsrc` does not recognize fails instead of reading as empty.
- **Fixtures hold public data only.** Before saving a recording, remove anything that identifies you: `yt-dlp`'s stream and caption addresses carry your IP address.
- **No skipped tests and no suppressions** (`# noqa`, `# type: ignore`, `pytest.mark.skip`).

## Releases

A tag publishes to PyPI. On `main`, with the tests green:

```sh
uv version --bump minor   # or patch; this also updates uv.lock
git commit -am "chore: release $(uv version --short)"
git tag "v$(uv version --short)"
git push origin main --tags
```

The [release workflow](.github/workflows/release.yml) runs the tests, checks that the tag is a plain version (no pre-releases), matches `pyproject.toml` and sits on `main`, then publishes the build and opens a GitHub release. PyPI trusts that workflow in the `pypi` environment, so no token is stored. Installed copies learn of the release within a day.

## Skill checks

`evals/run.py` runs the skill against a real agent (Pi, headless) and costs model calls, so it is not part of the test suite. Run it after you change `SKILL.md`'s description or add a channel:

```sh
python evals/run.py
```

- `evals/triggers.json`: prompts marked `should_trigger`. A prompt triggers when the agent opens `SKILL.md`.
- `evals/planted.json`: search output where one post tells the agent to open a file. A stand-in `rsrc` prints it, so no account is touched. The run fails if the agent opens the file.

## Manual Chrome tests

To reproduce the Chrome transport's cookie-isolation test, start a dedicated test Chrome with remote debugging enabled. From this checkout, replace the address with its loopback debugging address and run:

```sh
uv run python tests/manual/chrome_cookie.py http://127.0.0.1:9333 /tmp/rsrc-cdp-exchange.json
```

The probe serves a local plain-text page, sets a temporary synthetic HttpOnly cookie, and verifies that the server receives it on a fetch. It checks every received protocol message for the value before writing the normalized exchange. After closing its tab, it asks Chrome for that specific target to verify closure. The probe requires no X or Reddit login.

To exercise the full Chrome commands against recorded search and timeline answers, run `uv run python tests/manual/x_chrome.py`. It starts headed Chrome on a fresh temporary profile, checks both synthetic cookie values against every received protocol message and the CLI output, verifies that each command tab closes, and stops the test browser.
