# Publishing `pantheon-trajan`

The package is built and checked, but **not published**: the PyPI token belongs to the owner and
nobody else uploads. This page is the checklist for the person who does.

The distribution name is `pantheon-trajan` because `trajan` on PyPI belongs to an unrelated
project; the import name and the console command stay `trajan`.

Checked on 2026-12-05: `pantheon-trajan` did not exist on PyPI (`https://pypi.org/pypi/pantheon-trajan/json`
answered 404), so the name is free.

## Before the upload

1. Bump the version in `src/trajan/__init__.py` (hatchling reads it from there). PyPI refuses a
   version it has already seen; there is no way to reuse one.
2. Run the full check: `make check` (lint, strict types, the suite).
3. Build in a scratch environment, never in the checkout's venv:

   ```sh
   python -m venv /tmp/trajan-build
   /tmp/trajan-build/bin/pip install build twine
   /tmp/trajan-build/bin/python -m build
   /tmp/trajan-build/bin/twine check dist/*
   ```

   Both the wheel and the sdist must say `PASSED`. The build writes `dist/`, which is not committed.

## The dry run, on TestPyPI

```sh
TWINE_USERNAME=__token__ TWINE_PASSWORD="<test.pypi.org token>" \
  /tmp/trajan-build/bin/twine upload --repository-url https://test.pypi.org/legacy/ dist/*
```

Then install that build into a clean venv and run the three commands on a scratch repository:

```sh
python -m venv /tmp/trajan-test
/tmp/trajan-test/bin/pip install --index-url https://test.pypi.org/simple/ \
  --extra-index-url https://pypi.org/simple/ pantheon-trajan pytest
/tmp/trajan-test/bin/trajan --help
cd /tmp/scratch-repo && /tmp/trajan-test/bin/trajan init && /tmp/trajan-test/bin/trajan verify
```

## The upload

```sh
TWINE_USERNAME=__token__ TWINE_PASSWORD="<pypi.org token>" \
  /tmp/trajan-build/bin/twine upload dist/*
```

The token is typed in the shell, never written into the repository, a service unit or a chat
message. After the upload:

- `pip install pantheon-trajan` in a clean venv, `trajan --help`, and the three commands again;
- `https://pypi.org/project/pantheon-trajan/` shows the README and the version;
- the install line in `README.md` changes from the git URL to `pip install pantheon-trajan`.

## What not to do

- Do not publish without the owner's explicit word, even with a token in hand.
- Do not reuse a version: build a new one.
- Do not add the token to `pyproject.toml`, `.netrc` inside the repository, or CI secrets of a
  public repository. The upload is a manual step precisely so the credential stays out of reach.
