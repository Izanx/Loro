# Loro — instructions for AI agents

Loro = FastAPI bridge server (`server/loro_api`) + web client (`server/loro_api/web`) +
Android app (`app/`, Jetpack Compose). It lets the owner drive coding agents (Claude Code, Codex CLI,
Antigravity, OpenCode) from a phone or a browser.

- How to set up, run the tests and what a good change looks like: [CONTRIBUTING.md](CONTRIBUTING.md).
- How the code is organised, in detail: [docs/architecture.md](docs/architecture.md). The user manual is
  [docs/user-guide.md](docs/user-guide.md).
- What an agent can do **inside** Loro (the `loro_*` tools, delegating work, proposing memories): the skill
  [`loro-para-agentes`](.agents/skills/loro-para-agentes/SKILL.md).

Rules that always apply:
- Every text the user sees goes through the translation lists (`server/loro_api/server_es.txt`,
  `server/loro_api/web/static/i18n.js`, `app/src/main/resources/loro_es.txt`): write it in English in the code and add its
  Spanish line.
- Web and Android show the same features: a change to one usually needs the other.
- Nothing personal in the repository: no real paths, names, e-mail addresses, keys or screenshots of someone's computer.
  - Accepted exception (owner's decision, 0.8.4 review PUB84-07): the project's public contact address `contacto@sergiomoral.dev` in `SECURITY*.md` and `CODE_OF_CONDUCT.md`, and the owner's name inside the Android package `dev.sergiomoral.loro` (it cannot change without breaking updates). Nothing else.
- Do not use `git commit -a` or `git add -A` blindly: add the files you changed, and look at `git status` first.
