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

## Builds of the packaged app

The packaged app (`Loro.app`, `Loro.exe`, `loro-api`) updates itself from the release it was published with
(`server/loro_api/app_update.py`). The release workflow `.github/workflows/release.yml` builds it on macOS (arm64 and Intel),
Windows and Linux (x64 and arm64) when a release is published, and attaches `Loro-<version>-<os>-<arch>.zip` plus its `.sha256`.
For an existing tag, run the workflow by hand (Actions → Release builds → tag). To build one system yourself:
`python scripts/package_release.py` (needs `pip install -r server/requirements.txt pyinstaller`), then
`gh release upload vX.Y.Z release/* --clobber`. Installations made with the installer do not use these files.
