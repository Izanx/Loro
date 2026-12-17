# Contributing to Loro

Thanks for wanting to help. Loro is a small project, so the rules are few.

## Set up

```bash
pip install -r server/requirements.txt -r server/requirements-dev.txt ruff mypy
PYTHONPATH="$PWD/server" python -m unittest discover -s server/tests    # the server tests
./scripts/loro-check.sh lint                                             # ruff, mypy, oxlint, detekt
./scripts/loro-check.sh test                                             # server and Android unit tests
```

The Android app builds with `./gradlew assembleFossDebug` (see the README). Web and Android show the same features, so a
change to one usually needs the other.

## Before you open a pull request

- **One change per pull request**, with a test when it fixes a bug or adds behaviour. Run the checks above.
- **Texts the user sees go through the translation lists** (`server/loro_api/server_es.txt`, `web/static/i18n.js`,
  `app/src/main/resources/loro_es.txt`): write the English text in the code and add its Spanish line. A string left in
  Spanish inside the code shows up in English mode too.
- **Web controls use the Loro / daisyUI components** and Android uses the Loro controls; do not add a one-off style. Keep
  the 48 dp touch targets on Android.
- **Nothing personal in the repository**: no real paths, names, e-mail addresses, keys or screenshots from your own
  computer. Test data is made up. Screenshots for the docs come from `scripts/readme_demo/`.
- Keep commit messages short and in the imperative; say what changed and why.

## Reporting a problem

Bugs and ideas go to the issues. For a security problem, do **not** open an issue: follow `SECURITY.md`.

## Where things are

`docs/architecture.md` describes the server, the orchestrator, the web client and the Android app in detail, and
`docs/user-guide.md` is the manual. `AGENTS.md` tells AI agents how to work in this repository.
