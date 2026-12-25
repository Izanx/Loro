# Changelog

All notable changes to Loro. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project is
still in pre-release (0.x): details may change between versions. [Versión en español](CHANGELOG.es.md).

## [Unreleased]

### Fixed
- Rejecting several changes almost at once no longer proposes the same rule twice.

## [0.9.0] - 2026-12-25

Jumps from 0.8.5 to 0.9.0: it gathers versions 0.8.6 to 0.8.9 and the two reviews before release.

**Coming from 0.8.5 or earlier, first close Loro and copy its data folder** (`~/Library/Application Support/Loro` on macOS, `~/.config/loro` on Linux, `%APPDATA%\Loro` on Windows): the update runs with the old version's updater, which does not copy the databases or go back by itself if something fails.

### Added
- **Bots you can see:** each post is a robot of Loro's own family (twelve faces drawn for Loro, each with something of its trade, to choose from, or one picked from its name) in a round avatar whose ring, dot and badge say how it is: disabled, on standby with a countdown, working, needing you or after a failure. Its card shows what it looks after, the start of its last report, its last ten runs as coloured dots, what it spent today and its runs against the daily limit; above them, four figures about the team, and the templates are offered with their face. Tapping a bot opens its page: the last report in full, its spending (last run, today, runs against its limit, tokens of the last 7 days), its history as a timeline and its contract, without opening the conversation. Each run now records its tokens. Web and Android.
- **The browser tab tells how the conversation is going:** the title starts with Working now, Needs you, Finished, Error or Out of quota, and the parrot icon gets a coloured dot. Endings only show if the turn ends while you are on another tab, and go away when you come back.

**Bots**
- **Bots.** Scheduled tasks move to a new section, on the web and Android. Besides the usual tasks you can create **posts**: a name, what they take care of, what they may do (only read, or change files in their copy), limits of actions per hour and per day, of minutes and of files, and whether they notify you on the phone or read their report aloud. They start read-only.
- **Posts keep to their mandate.** Loro enforces it; it does not ask the model: a post works only in a copy, Loro's tools never push for it, discards its changes if it may only read or changes more than allowed, and stops at its limit.
- **Daily report.** The secretary is a read-only post that each morning tells you what awaits you, what your other posts did and which quotas are running out. With nothing new, Loro writes it without spending quota.
- **What wakes a post.** Besides its time: the start of your day, a new commit or a branch change, a failing check, an almost full disk or less than 20 % of quota left.
- **Post templates.** Secretary, Quality guard, Translations, Security and Release.
- **Hand-set autonomy and three histories.** You can let a post apply its changes only in some folders, only if the turn ended well and the proof book has nothing unproven.
- **Auditor from another maker.** Who reviews a change is chosen by the maker of the model, not by the engine. A post can turn on the auditor: an engine from another maker tries to break the changes, read-only, before they reach you, and the post applies by itself only after a clean audit.
- **Compare models with your own tasks.** Loro repeats some of your recent tasks with two models, each in a copy of the project as it was before the task, and runs the project's checks. With «Test new models overnight» (off by default) it compares each new model an engine brings.

**Safety and trust in the agent's work**
- **System limits.** Settings → Security → «System limits»: the operating system itself holds the engines. A held engine writes only in its turn's folder and cannot read your keys or Loro's data. «Limit the network» (off by default) lets it reach only its maker and what you allow. macOS uses the system's own confinement; Linux, bubblewrap; on Windows it is not available yet.
- **Content from outside.** When a turn reads a web page or someone else's MCP tool, the Loro Git it writes and the project's commands ask permission first, even in «auto».
- **Proof book.** When an answer says «the tests pass» or «it compiles», a card shows the command from that same turn that proves it, or why it cannot be trusted.
- **Task contract.** In the «+» menu, «With contract» turns what you wrote into acceptance criteria, each with a command that must finish well. You edit and approve them before starting.
- **Loop detective.** If the agent repeats the same command and fails the same way, Loro warns you and you decide: keep going, give another hint, or stop.
- **Warning about an unannounced proxy** next to the «Behind a proxy or a tunnel» setting.

**Engines**
- **More engines (ACP).** Settings → Engines → «More engines»: Gemini CLI, Qwen Code, GitHub Copilot CLI, Kiro, goose, Cursor, Cline, Kilo, Auggie, Mistral Vibe, Devin, Qoder and Kimi. Loro does not install them or run commands it is sent.
- **Local models through OpenCode** (Ollama, LM Studio, llama.cpp), with the «Local» badge and no quota counted.
- **Helper engine.** Choose who writes the small texts (commit message, summary and name of a conversation).
- **Compatibility canary.** Every night, from the first of the «Night hours» (02:00 by default), each engine answers two fixed requests to check that Loro still understands it (off by default).
- **Safety cuts said plainly.** When the engine's maker stops an answer with its safety checks (a Claude refusal, a Codex «possible cybersecurity risk»), the turn ends saying so and that it is not a Loro error, instead of looking finished or showing only the maker's text.

**Memory and follow-up**
- **Task state.** In a long task the agent notes where it is with `loro_save_state`, and if the turn is cut, the next one resumes from there.
- **Memories.** A «discarded» category (what failed and why) and memories that say «may be out of date» when the files they name change.
- **Rules from your corrections** and **case bank**, both local.
- **Review after big changes** and **adversarial cross-review** (off by default because they spend quota).

**Web and Android**
- Notification of a running task with project, step, model and quota, and the «Open» and «Stop» buttons.
- «Separate copy» notice in a conversation that works in a copy.
- A turn that has already answered and only waits for background commands says so («Waiting for background commands…») with a «Stop the commands» button; Stop asks before ending them, and a queued message says it waits for them to finish.
- Android: a welcome on the first start without a linked server.
- When an engine updates, its row shows the progress and the result.
- **More settings to your measure**, in Automation (web and Android), each with its explanation: what counts as a «large change» for the review afterwards (files and lines, 5 and 150 by default), the quota that automatic jobs keep for you (20 % by default; 0 to 50) and the «Night hours» (2 to 6 by default; they may cross midnight).
- **Android** now has what was only on the web: the kinds of file that go to the artifact gallery, how often the encrypted backups are made, and «Update by itself when the server is idle».
- **Free network for a post:** a switch in the post's form (web and Android) lets its turns skip the network filter; Loro then says it can no longer stop it from publishing and suggests writing the limit in its instructions («Do not publish anything»), and the engine is told to keep to them. It stays held in its folder and Git's push seal stays. Off by default.

### Changed
- **Models are called what their engine calls them** (web and Android): Claude Code shows its real models and versions («Opus 5.6», «Sonnet 5.5»…) instead of «Opus (latest)», and the exact model is saved, so an update does not change it underneath. The defaults of Claude, Codex and OpenCode say which model they are. OpenCode shows names instead of ids, in version 2 too. ACP agents offer their models and you can choose one. Cards, histories, the orchestrator and notices use the same name.
- **System limits says who asked for each blocked site:** «Recently blocked» shows the post (or engine) that asked, and the section explains that on macOS the posts of Bots go through the network filter even with «Limit the network» off, except those with a free network (web and Android).
- **Panel sections on one line:** in Bots (Posts, Scheduled tasks and Compare models), the title sits on the left and its button on the right, with the explanation underneath; every action button carries an icon, and explanations no longer wear a card like the data but read as text with a coloured rule on the left, across the whole interface: tools panel, Settings and dialogs (web and Android).
- **Antigravity and Codex subagents like Claude's.** Each is a single card from start to end, with its steps and its report or the reason it failed.
- **Windows: a real console.** The Terminal tab opens PowerShell (7 if installed) with tabs, Ctrl+C, colours and a resizable size.
- **Windows: autostart without a flash.** It starts `Loro.exe` with `conhost.exe --headless`.
- **Claude Code 2.1.352.** The turn says again that it waits for its subagents.
- **Checked** Claude Code `2.1.352`, Codex CLI `0.180.0`, OpenCode `v2.6.6` and Antigravity `1.6.4`. Codex 0.180 reports some built-in tools as a new `tool_call` step: Loro shows them, and does not repeat a command it already shows; a long MCP task now shows how it goes in its step, live.
- Texts that were fixed in Spanish on the web are translated.
- A freshly switched-on computer no longer waits ten minutes to read the quota.
- Long Windows paths in «Modified files» show name and folder.
- The suggestion buttons under the last answer («Run the tests», «Review these changes…», «Summarize it in three lines») and their setting are gone, on the web and on Android.
- **Stop a post that is working** (web and Android): its page has **Stop**, and disabling or deleting it also stops what it was doing. A run you stop shows as «Stopped», not as a failure.
- **The Quality guardian runs only the tests of the files that change**, not the whole suite. This applies to new posts; an existing one is changed in **View and edit**.

### Security
- A held engine can no longer swap the whole `.git` folder for one with its own hooks, nor change the Git settings of the project's other working copies or submodules.
- A post cannot push or deploy with Loro's tools. On macOS it also goes through the network filter unless you give it a free network; Linux and Windows have no filter, and the screen says so.
- A held engine cannot change Git hooks or configuration, move or delete its settings folder, or launch applications on macOS.
- Git through Loro ignores filters set by `include`, `ext::` remotes and a remote's own upload or receive programs.
- Each turn reads only the permission of its own tools.
- The auditor takes the goal and the answer as data, not as instructions.
- The approved contract is valid only for its project and chat, and approving it from a device needs the remote terminal.
- A contract's commands run inside the engine's limits when it is held; `curl.exe` (PowerShell) counts as reading from outside and a folder named like a download tool (`ls src/http`) no longer does; a held engine cannot reach `storage.googleapis.com`; the OpenCode model and variant cannot be read as options.
- An unreadable contracts or next-day file is set aside as `.unreadable` instead of being overwritten.
- Known limitation: «Limit the network» leaves `localhost` open to the engine (OpenCode needs it). It stays for later.
- A held engine cannot change the programs or plugins your next turn would run without limits (Claude Code's versions, `~/.bun`, plugins and commands of OpenCode, Codex and Antigravity), nor move whole folders to read a hidden key, nor use Docker or tmux to leave its limits with the network limited.
- «Limit the network» no longer lets the whole of `googleapis.com` through: only the exact names the engines use, none of those that store files. `www.googleapis.com`, which Antigravity needs to check the account, only takes very small requests.
- The logins of Antigravity and of the ACP agents are hidden too.
- Giving a post a free network is written in the security log. Loro's data folder can only be read by your user.
- A good key is no longer refused because another device on the same network fails many times.
- Loro's Git also ignores a repository's `gpg.ssh.defaultKeyCommand`.

### Fixed
- **Reopening the app keeps the sent files and the cards in place.** The copy of the conversation that the phone keeps reduced the files to their name and lost the proof book and the contract until the history arrived. Now it keeps them, the history is downloaded only once even if the connection comes and goes, and it travels compressed (less than a third in a long conversation).
- **Your half-done Git work is respected:** with a merge, rebase, cherry-pick or revert under way, Loro no longer touches the branch when a delegated task ends; it saves a patch and says so.
- **A working copy is never deleted without saving what it holds:** a subproject made with `git init` reaches the project as normal files, and if Git cannot read the copy it is kept whole and Loro says where.
- **Uninstalling with `--purge` only deletes Loro's folder:** from a project with its own `.env` and `state.json` it could delete that project, and installing there could overwrite its `config.json`.
- **Updating requires a complete copy of the databases:** if it cannot be made (a full disk, for example) there is no update. Before, going back could restore half a copy.
- An answer with many memory blocks followed by text could freeze the server.
- Android: editing a task or a post no longer blanks its model when the engine does not give its full list.
- **Posts woken by a commit know what to review:** the notice carries the exact range since the last time (`before..now`, how many commits and how to see them), instead of «the latest commit», which let a cheap model look at one and answer «No news». A post's report no longer shows Loro's title mark (`[[LORO:title …]]`) when the model writes it on one line.
- **Android settings with the keyboard up:** the focused field scrolls above the keyboard on every settings page and in any text field of the app (it used to stay hidden, for example «Sites you allow»).
- **Settings → Storage on Android:** the backups and artifacts card was drawn on top of the size list; now they go one under the other, with a single scroll.

**Turns and conversations**
- The proof book no longer says «the failure was hidden» without knowing: when it cannot confirm a check it says so, and it shows only the command of the tests. It also reads the output, so it recognises tests run from a script and does not accept a command like `pytest | tail` that really failed.
- **Antigravity asks for permission again in «Safe mode»:** with current versions the turn did not even start. It now asks before each action, goes on in the same conversation and shows the whole command before you approve it.
- Stopping a turn of Antigravity or of an ACP agent leaves it as cancelled; it used to show as an error («interrupted») or as finished.
- A running turn no longer shows twice when you open or reload the chat (web and Android).
- With two turns at once in different conversations, a client no longer shows the other's turn as finished.
- A queued message that started while the web reloaded no longer disappears.
- The proof book now sees tests run at the end of a long command (for example after writing a file in the same command): only its first 220 characters were kept, so the claim showed as «not tested».
- A stopped post or task now shows «Disabled» instead of «Paused», with Enable and Disable buttons; templates are created disabled.
- Web: the «Changed files» card no longer runs past the chat's edge with many files or long paths, which hid its «Open», «See changes» and «Diff» buttons; long names and folders end in «…» (this affected every folding card).
- A task or post that already finished kept saying «Started»: its card now says how it ended (reported, failed or stopped at its time limit).
- The form for a task or post shows only the fields that fit what you chose in «When» (time, day, date or hours), on the web and on Android; «Only if the project has changed» is hidden for a single run.
- «Open» on the engine compatibility notice in Activity did nothing; it now takes you to Settings › Automation, where its results are (web and Android).
- «Stop» works while a turn is being prepared and in the `/compact` of Codex and OpenCode.
- A queued message that is already starting cannot be removed or edited.
- OpenCode no longer runs a message twice when resuming a conversation.
- Reopening a Claude conversation no longer shows its API errors as answers.
- A quota error worded in a new way still counts as quota.
- A late status reply no longer ends a new turn.
- «Continue with another agent» works again on the web.
- Conversation tabs no longer vanish when you switch engine.
- Claude: a background command no longer leaves the turn «working» with nothing shown; ACP agents no longer die of silence while you decide a permission.
- Claude: a task that stayed silent longer than the engine's time limit after the agent had already answered turned the answer into an error; now the turn ends with the answer and a note that the background commands were stopped.
- Claude: the end of a background subagent closes its card with its report (`task_notification`).
- Stopping a Claude or OpenCode turn also stops the processes the agent left outside the engine's group (a command with `nohup … &` or Claude Code's own shell).
- Each conversation opens with its own engine, and switching engines does not take you out of the project.
- An answer the engine finished before the turn started is no longer hidden when the new one is identical (web and Android).
- Discarding a copy goes on even when its files cannot be read to learn from it.
- Android: an answer redone after a drop no longer repeats paragraphs.
- Web: the console screen is drawn again («FitAddon is not a constructor»).
- A huge line from an engine (an image, a long file) no longer cuts the turn: that line is skipped and the turn goes on.
- Two permissions asked at once by an ACP agent or Antigravity are both answered, one after the other; answering one closes its card on every screen.
- A failed turn of an ACP agent leaves in the conversation what you asked and what it managed to answer.
- Stopping a turn of Codex, Antigravity or an ACP agent also stops the processes it left loose.
- Antigravity and OpenCode 2 work again as the helper engine for small texts.
- An engine that cannot list its models no longer slows down every page load.
- Web: Enter accepts in every form, and one the server refuses stays open with its error and what you had written.
- Web: a message sent before the page has finished loading waits and goes out later, and a contract or a «Stop» can no longer end up in another conversation when you switch.
- Web: the Git graph no longer shows Loro's internal references.
- The conversation list and the search no longer hold up the rest of the server while they read large histories.
- Deleting a conversation also deletes what Loro kept about its turns.
- A settings file with an impossible value no longer prevents starting, and an unreadable data file is set aside as `.unreadable` instead of being lost.
- An impossible path (too long or with null characters) gives a clear error instead of an internal failure.
- When compacting a conversation fails in the engine, the message says so.
- Changing engine while a new conversation is working and coming back opens that conversation and follows its answer live; it used to show the welcome screen.
- Web on narrow screens: notices no longer cover the tools' tabs, the orchestrator's button does not sit on top of others, and the names in Appearance, the sign-in command and the Repository filters can be read in full.
- Web: the parrot's head stands out on the light theme, the buttons that lacked an icon have one, and Context and Usage show names instead of internal values.
- With a turn running, switching to another engine no longer leaves the previous conversation on screen: a new chat only follows a turn of its own engine, and never the one of a bot, a scheduled task or a comparison. «Stop» in a new chat does not reach them either.

**Posts and comparisons**
- If something fails between reserving a post's turn and launching it, the turn, the stamp and the copy are returned.
- A post's folders count from the project when it is a subfolder.
- A scheduled task that changed nothing no longer leaves its separate copy.
- Comparing models no longer creates a copy every second during an update.
- A post applies only if it still exists, active and with its folders, and only the changes the auditor or the check saw. «Several versions» shows the diff after the check and refuses a version that changed after it was shown.
- Removing or editing a post's permission waits for an apply that is deciding; an automatic apply no longer goes out if the model changed or the auditor was turned on in between; deleting a task while it works no longer breaks its turn; a message forwarded through another socket while the first is still reserving no longer runs twice.
- A post that works in a copy only merges its changes while the project is still on the branch it started from; if you switched branch, it says so and the changes wait.
- Changes of a post that must be reviewed are no longer left in a branch before anyone judges them, so “applied” means they are in the project.
- Each run of a post keeps the mandate it started with, even if you edit the post while it works.
- A post woken while another turn holds the project, or too soon after the last time, stays pending instead of being lost, and several commits in a row are reviewed together, with none skipped.
- One-time tasks are tried again if they could not start, are not launched twice after a restart or when the quota comes back, and those cut halfway are shown as cut.
- Daylight saving changes no longer bring forward or repeat the tasks that run every few hours.
- A model comparison interrupted by a restart is closed and its project copies are deleted.
- Opening a post or a scheduled task while it works no longer shows Loro's internal instructions (`[[LORO:contexto]]`) as your message: only what you ask it.
- A post's report is kept whole on its page (up to 6,000 characters; it was cut at 1,200) and no longer starts by telling the steps it is taking.
- The summary of Bots has its own singular in Spanish.

**Updates**
- `/health` answers without a key to this same computer. Before, a packaged update was never confirmed and was always rolled back.
- If an update fails, the databases it migrated return to how they were.
- A rolled-back update is no longer reinstalled every 6 hours.
- Restart keeps arguments with spaces on Windows and stops only the exact process.
- On Linux, the watcher lives in its own unit and survives the service's exit.
- Updating OpenCode from one major version to another no longer fails.
- If updating the installed application is cut halfway through the swap, the previous version goes back in place.
- Repeating the install command really updates: if an older Loro is running, it restarts with the new version; if it has a task running, it says so and waits for you to restart it.
- Uninstalling also stops the server when Python comes from Homebrew, and `--home` accepts a relative folder.
- Installing no longer needs to compile anything with Python 3.15 (there, without local voices) or on an Intel Mac, and it asks for minimum versions of its dependencies without security flaws fixed later.
- A Loro opened from the terminal of a Linux desktop starts again by itself after updating.
- The packaged app and the APK carry the licences of what they include (those of the Lucide icons and the code editor were missing), and the third-party notices are up to date.
- The pairing QR is described as what it is: a code for one use, not your access key.
- The texts and the guide point to sections that exist in Settings, and the user guide and the architecture document no longer carry internal notes or points to be confirmed. The English guide names the buttons and settings as the app shows them (over 200 were different), and the architecture document covers every module and route.

**Windows**
- The output of git, npm, the engines and `winget` is read in its real encoding.
- `Loro.exe doctor` and `--print-token` print in the Windows package.
- Two copies of a database made in the same clock tick no longer overwrite each other.
- The console opens with PowerShell 7 installed in «Program Files».
- The engine canary's `.cmd` works again.
- Quotes such as ’ in the name of a Windows folder no longer break the update restart.
- The start at login left by an older version is rewritten so that no console shows when you log in, and Windows on an ARM processor finds its update.
- Repeating the install command with an older Loro open restarts it with the new version on Windows too, where it said «Another Loro is already running» and went on with the old one.

**Linux, macOS and others**
- macOS: a turn in the home folder (no project) no longer waits for ever: looking for the documents it writes walked into Music or Photos, where the system stops to ask for a permission. The home folder is not walked, and the time limit counts folders too.
- On Linux with a desktop, the packaged server no longer dies at start because of the «—» in the tray icon's title.
- The installer on a clean Mac no longer prints «Only Python ? found».
- Backups of folders with `?` or `#` in the name work.
- «Close all web sessions» shows its result, and a copy with broken Git no longer brings down «Waiting for you».
- Kiro no longer counts as «another maker»; a JSON line that is not an event no longer breaks an Antigravity turn; the corrections switch is read again after a minute; the canary no longer sees a change every night when an engine uses an identifier as a field name (`toolu_…`).
- The packaged Linux application works from Ubuntu 22.04 and Debian 12 on, and no longer passes its libraries to Git, SSH or the terminal.

**Android**
- Dictating without saying anything tells that no voice was heard; it used to say that the server took too long.
- «Continue with another agent» no longer offers a bare «Default» next to the engine's own default model, on the web either.
- «Compare models» keeps updating its progress.
- The «System limits» card no longer disappears after a network error.
- A message removed or edited while it is handed to the server queue is removed or edited there too.
- A new chat no longer joins another conversation's turn with a 0.8.x server.
- A message sent while the app reconnects is no longer lost nor sent twice, and a queued one keeps the model, mode and effort you wrote it with.
- A message the server refuses for good stays in the queue with its reason instead of being retried without end.
- The task notification follows every running turn and says how it really ended.
- The form of a task or a post stays open when the server refuses it, and asks before throwing away what you wrote.
- A post's page shows what the auditor said, why its changes were discarded and its whole history.
- Android's system backup no longer includes the keys nor the conversations kept on the phone.
- What you send is always shown, even if you were reading further up.
- With text at double size, Options, the run mode and errors no longer split words.
- TalkBack says the system's own words («Close sheet») in Loro's language, a file you export is not lost if Android closes the app while you choose where to save it, and several small buttons are larger.
- The dark band under the chat's top bar is gone: the text fades out there with no background painted over it. And with notices at the top, the chat's search box is no longer hidden behind them.
- «Separate copy» and the review mark show as a label under the chat's top bar: inside it they pushed the computer's name out of line.
- The notice of a task in another conversation, with «Follow», appears as soon as another conversation starts working, whatever its engine, and its «Stop» ends that task and not the one that is open.
- The engine always shows its name in the bot's page, the scheduled tasks and Activity, and the model button shows the engine when it does not say which model it uses.
- With large text, the buttons of the error card are no longer stuck together.
- The buttons that still had no icon («Search», «View diff», «Details», «Show more», «Retry» in the lost connection notice…) have one now, like the rest.

## [0.8.5] - 2026-12-19

The number 0.8.4 was skipped: the fixes of its review grew into a larger release.

### Security
- An engine that runs inside a sandbox (Codex in `workspace-write`) can no longer leave it through `loro_project_action`: the owner
  sees the command first, because it comes from files of the project that the agent can edit.
- The other MCP servers the owner installed are no longer pre-approved when «ask me first» is on, and they are not loaded in
  turns that may only read.
- Opening a project no longer runs commands planted in its `.git/config` or `.git/hooks` (filters, merge drivers, hooks, `gpg`,
  `ssh` and credential helpers).
- A read-only device can no longer read or download a project's `.env` files, keys or certificates (explorer, zip and
  search), and no device gets `.git/config` through the artifact viewer.
- A full-access device can no longer silence the «new device» alert: that is the owner's alone.
- An unknown pairing scope («read-only») no longer turns into full access: it stays read-only, and the web shows the scope
  actually granted.
- Opening a conversation from a read-only device no longer clears the owner's unread marks.

### Fixed
- Android: a reply rebuilt after a connection drop could show a paragraph twice, the second copy cut in the middle: the periodic snapshot of the run replaced the text while the replay was still adding its events on top.
- Android: opening an APK from the chat did nothing again: the permission to install packages had been removed by mistake, so Android refused to launch the installer from the app.
- Claude with subagents left running in the background: the turn now shows a «Waiting for the background subagents» step with the
  count of those still working, the subagents woken with `SendMessage` get their own card with the report they return, and an API
  error message (plan limit, expired login) closes the turn as an error with its quota card instead of leaving it open.
- Limits that Loro did not recognise: OpenCode's «this request would exceed your available credits» now shows as a quota limit, and
  an Antigravity result with an error status and some text is no longer taken for a finished turn.
- «Stop» pressed while a turn was still being prepared now stops it (the engine used to run the whole turn). Same for an
  orchestration before it starts an executor.
- A queued message that the client sent again after losing the answer is no longer run twice.
- A restart no longer throws away the uncommitted work of the executors' copies: it is saved as a patch in `interrupted-tasks`.
- Windows: nested scopes of parallel tasks now overlap; test, lint and build recipes run (`cmd.exe`, `gradlew.bat`, `python`); the
  server and what it starts run in UTF-8 mode (accents and emojis in diffs and pull requests).
- Fewer known test failures on Windows (88 to 40).
- A project opened on a subfolder of its repository: executors working in parallel no longer have every change counted as out of
  scope, or left unintegrated.
- Engines installed with npm (Homebrew, nvm) are now launched with their `node` when Loro starts by itself at login, and nvm
  versions sort by number.
- Linux: turning autostart off from the app no longer stops the server.
- Cutting `POST /chat/stream` while the copy is prepared no longer leaves the project busy until a restart.
- A damaged SQLite database no longer leaves the others without an encrypted backup; an unreadable `copies.json` is no longer
  overwritten with an empty list; abandoned-turn and scheduled-task notices are no longer lost to simultaneous writes.
- Windows: git, gh, npm and the other programs the server starts no longer open a console window each turn.
- Windows: a `.cmd` launcher (Antigravity or OpenCode installed that way) no longer receives, on its command line, text that
  `cmd.exe` would run as commands; Loro refuses with a clear message.
- The installers (`install.sh`, `install.ps1`) install the latest published release, not the development branch.
- Web: «Copy» no longer shows the check without having copied when opened over `http://IP:port` (it has a fallback and says
  so when it fails); texts that always came out in Spanish (engine card, security, welcome wizard, Git) now follow the
  language; code blocks, a turn's diff and Mermaid no longer have a fixed black background in light themes (and diagrams are
  redrawn when the theme changes); 9 colour combinations in the palettes now reach AA contrast.
- Android: the connection notice no longer touches state from the network thread; tapping a notice with the app closed opens
  its conversation once connected; text shared from another app is no longer lost on a cold start; switches without their
  own label have a name for TalkBack.
- The release help texts (`git tag …`) no longer carry old example version numbers.
- Settings and recipe files saved with a byte-order mark (Notepad, PowerShell 5.1) are read instead of discarded.
- "Attach to chat" copies the file with permissions only for you; a drive root on Windows can no longer be opened as a project.
- "Restart engine" also ends the engine's child processes, and a CLI that has not written yet is now stopped after a crash.
- Conflicted merges show their three versions with the same line endings on Windows.
- Web: import from Antigravity reports an error as an error, the update list shows its labels in Spanish, the phone menu
  takes focus and closes with Escape, and the messages area is announced as a log.
- Android: text typed in the notes, new-folder and checkpoint dialogs survives rotating the phone; a memories or skills file
  that is too big says so; the connection loss is reported once; a few texts are translated.
- Web: the tools tabs move with the arrow keys and the command palette announces its options to screen readers.
- Android: the terminal stops polling while the app is in the background and slows down after failures; cancelling a job no
  longer shows an error.
- The licence texts of the typefaces (OFL, Apache-2.0, Ubuntu) ship in `licenses/`; Dependabot also watches the editor
  bundle, and the release build pins PyInstaller.
- A message held by a client no longer stops the rest of the queue: only that message waits.
- A damaged `runs.sqlite3` no longer keeps the server from starting: it is kept as `.unreadable` and a new journal begins.
- Web: a bell in the toolbar (and «Recent notices» in «More») opens the history of notices with their actions.
- Android: the chat shows quotes, `####` headings and nested lists like the web.
- The tray tells you when a restart interrupted delegated tasks and where their unfinished work was saved.
- `SECURITY.md` documents that project commands and the orchestrator's automatic check run the project's own code.
- CI: the GitHub Actions of the workflows are pinned to a commit (Dependabot keeps them up to date); on Windows several tests that failed only because of the test setup now pass and the known-failures list is shorter.
- Android: holding a message to open its actions now takes about twice as long as the system's long press and is cancelled if you move or drag a selection handle, so text can be selected without the menu popping up.
- Web: the notices bell and the phone menu focus work in a real browser; the Mac permissions block no longer shows on Linux and Windows; Android: the «New folder» dialog survives rotating the phone.
- Windows: the whole server test suite now passes with no known failures. Along the way: a delegation scope such as `/etc` is refused on Windows too (it is not «absolute» there, but it leaves the project); the old data folder gets a junction when symbolic links are not allowed; the Eco example connector works on every system.

## [0.8.3] - 2026-12-19

### Added
- The packaged app (`Loro.app`, `Loro.exe`, `loro-api`) can update itself from the release on macOS, Windows and Linux: it downloads
  the build of its system, checks its SHA-256, swaps the program (keeping the old one until the new one starts, and putting it back
  if anything fails) and starts again.
- `scripts/package_release.py` and the `Release builds` workflow build the packaged app on macOS (Apple Silicon and Intel), Windows
  and Linux (x64 and arm64) when a release is published.
- Issue forms, a pull request template and a code of conduct.
- A signed Android APK in each release (`Loro-<version>-foss.apk` with its `.sha256`), and optional release signing from a local
  `keystore.properties` (never in Git).
- The team settings (aptitude and capabilities) can be applied or ignored from Activity, on the web and in Android.
- The installer gives a hint when it fails: no network, no permission or space, a Python that is too old (with its version) or folders
  that cannot be created. On macOS, Linux and Windows.
- Complete documentation in English, with a Spanish version: user guide, technical document, `SECURITY`, third-party notices, getting
  started, troubleshooting and architecture. The README has a fuller architecture diagram and the measured footprint of the server.
- Dependabot and CodeQL.
- README screenshots redone with the current interface.

### Fixed
- The Android release build failed its lint check (`InvalidFragmentVersionForActivityResult`) because another library brought in an old
  `androidx.fragment`.
- Welcome: after applying the connection the server switched to HTTPS and the browser showed «Unauthorized». It now opens normally.
- Installer: a port used by another program is no longer taken for a running Loro, and uninstalling stops the server.
- Windows: the tray icon is pinned next to the clock also on installs with a virtual environment.
- Windows: stopping an agent also kills its child processes, and the sockets are released after a connection restart.
- Windows: atomic file writes retry when another thread changes the same file.
- Windows: rejecting Codex changes in CRLF files no longer duplicates the carriage return.
- Windows: deleting a working copy removes its directory junctions without entering them.
- An upload that passes the limit no longer leaves its temporary file open.
- Activity counts again when it opens, and one-row buttons no longer cross.
- The updater starts again with its arguments and without the PyInstaller environment; `loro doctor` shows no paths or e-mails.
- Android: in the sheet that edits a queued message, tapping the server image selects it, so you can see it large and remove it.
- Android: «Compact» only appears for the engines that support it.

## [0.8.2] - 2026-12-18

### Added
- A natural Spanish voice that works without internet (DaveFX, from Piper) as an extra of the local voice, used by default for Spanish.
  If an extra of the local voice is missing, Loro says so and offers to update.
- The commands to install Claude Code, Codex, OpenCode and Antigravity on Windows are in the README and the user guide.

### Fixed
- Windows: Loro did not start by itself at login (`pythonw.exe` has no console and the server stopped before it could log).
- Windows: `loro` typed in a console stopped when the window was closed. It now goes on in the background (`--foreground` keeps the old
  behaviour).
- Windows: Loro's tools stopped with «Connection closed» when an answer contained characters such as `→` or `≤` (the bridge now speaks
  UTF-8 whatever the system encoding is), and one failing call no longer ends the bridge.
- Windows: restarting from the tray was aborted when connections were still open; hundreds of harmless `ConnectionResetError` lines no
  longer hide the real errors.
- Working copies can share heavy folders such as `node_modules` on Windows without administrator rights (a directory junction is used
  when a symbolic link is not allowed).
- A conversation started in a working copy that no longer exists goes on in the project instead of failing.
- The web on a phone: tools in the light theme, long attachments, the orchestrator's questions, the welcome screen, offline state and
  the login attempt limit.

## [0.8.1] - 2026-12-17

### Fixed
- If Loro closes while you follow the welcome guide, it says so clearly instead of showing «Failed to fetch».
- First version that can be reached from 0.8.0 with the update button.

## [0.8.0] - 2026-12-17

First public pre-release: the bridge server, the web client and the Android app to drive Claude Code, Codex, Antigravity and OpenCode
from a phone or a browser, with an orchestrator that splits work among agents, shared memories and skills, voice, and installers for
macOS, Linux and Windows.

Also in the first days: updating Loro from its own settings, finding agents installed outside the server's `PATH` (with the install
command of each system), Windows installer fixes (a freshly installed Python, the Python version without quotes PowerShell 5.1 breaks,
file types of the web whatever the Windows registry says), and how to uninstall on the three systems.

[Unreleased]: https://github.com/Izanx/Loro/compare/v0.9.0...HEAD
[0.9.0]: https://github.com/Izanx/Loro/compare/v0.8.5...v0.9.0
[0.8.5]: https://github.com/Izanx/Loro/compare/v0.8.3...v0.8.5
[0.8.3]: https://github.com/Izanx/Loro/compare/v0.8.2...v0.8.3
[0.8.2]: https://github.com/Izanx/Loro/compare/v0.8.1...v0.8.2
[0.8.1]: https://github.com/Izanx/Loro/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/Izanx/Loro/releases/tag/v0.8.0
