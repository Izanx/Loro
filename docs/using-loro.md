# Using Loro: the essentials

The full manual is [user-guide.md](user-guide.md) (also in [Spanish](user-guide.es.md)). This page explains the ideas you need as a quick summary. If you have not installed Loro yet, start with [Getting started](getting-started.md).

## Chats, engines and projects

A **conversation** belongs to an **engine** (Claude Code, Codex, Antigravity, OpenCode, one of the thirteen agents under **More engines (ACP)**, or a [connector](conectores/README.md) of yours) and to a **project folder**. For several engines the list also shows the sessions you started in a terminal, so you can continue them from the phone. You can switch engine in a conversation, or hand a task over to another agent: Loro shows the **handoff** text, with secrets redacted, before sending it.

Type `/` in the box to see local commands that spend no agent turn (for example `/estado`, `/tests`, `/lint`, `/run`) and the ones each engine adds. Tap the microphone to dictate; replies can be read aloud, and **Live** mode lets you talk back and forth.

## What the agent may do

Each chat has a mode:

- **Plan:** read-only. The agent analyzes and proposes, but changes nothing.
- **Accept edits:** the agent may edit files; commands not approved beforehand are refused.
- **Auto:** the agent decides which actions are safe. In **Settings → Engines** you choose how much freedom that means; the most permissive setting runs with no permission checks at all, so use it only for work you fully trust.

**Safe mode** (a general switch) makes Claude Code, Codex and Antigravity ask before every action (OpenCode only reads), and makes Loro's own tools that publish or change things ask you too. Questions and permission requests appear on the screen and in **Activity**.

Always on, whatever the mode: credentials and keys of your user are never handed to the chat; project secrets are hidden in what you see; actions that publish ask for confirmation; the remote terminal is off until you turn it on. [SECURITY.md](../SECURITY.md) has the full picture.

## Activity

The inbox icon opens **Activity**: what waits for you (a permission, a question, changes to approve, an orchestration working in the background, a suggestion to adjust the team) and what has happened. Things that wait can be decided right there: approve a team adjustment, answer a question, deliver a report. The same item shown in Settings is marked done when you decide it in either place.

## Working as a team (the orchestrator)

Switch a chat to the orchestrator and one **principal** agent splits your request into **tasks** for **executors**. You choose the team (who is principal, who executes, their strengths, their quota ceilings) in the orchestrator's settings; the simple screen offers ready-made teams. While it works you see each task, its real step and its report, and you can stop one task with a reason (its work is kept as a patch).

Good to know:

- **Scope.** Every task declares the files or folders it may touch. Two tasks run at the same time only if their scopes do not overlap; Loro warns when a task changes files outside its scope.
- **Working copies.** Tasks that run in parallel each get their own Git worktree, starting from your current state (including uncommitted changes). When they finish, Loro merges them into your project one at a time, with a three-way merge for files that clash. What cannot be merged is never forced: it stays as a **pending patch** that you can review and apply.
- **Loro never pushes** to a remote.
- **Verification.** A task can carry a command to run; the executor must paste its real output, and the principal does not accept a report without it.
- **Quotas.** When an engine runs out of quota, Loro tells you and moves the task to another engine when it can.
- **Suggestions.** From real results Loro proposes adjusting an executor's strengths or marking a capability «Yes»; nothing changes until you accept.

## A team that works while you are away (Bots)

**Bots** holds your scheduled tasks and your **posts**: robots with a name, something to take care of and a mandate that Loro enforces (read only, or change files in a copy; how many runs, minutes and files). A post wakes at its time or when something happens: a new commit, a check that fails, the start of your day. It leaves you a report, and its changes wait for your approval. Start from a template: a secretary, a quality guardian, translations, security or publishing. Posts spend your quota, so keep their limits small.

## Trusting what the agent says

- The **proof book** appears under an answer that says «the tests pass» and shows the command of that same turn that proves it, or says that nothing does.
- A **task contract** (in the **+** menu) turns your request into criteria, each with a command that must end well.
- The **loop detective** tells you when the agent repeats the same failure. You decide whether it goes on, tries something else or stops.
- After reading a web page or somebody else's tool, Loro's Git and the project commands ask you first.
- **System limits** (macOS and Linux) let the operating system itself hold the engines in their folder, away from your keys.

## Your project, from the phone

Browse and edit files, review the changes an agent made (and discard them), use the Git panel (status, diff, branches, commits, stash, pull requests), run the project actions you defined (lint, test, build, deploy), preview the app you are building, and see the artifacts the agents write. **Checkpoints** let you go back to before a turn.

## Memories, skills and MCP

Agents share what they learn: project and global **memories** and **skills** are delivered to every engine, and agents can *propose* new ones; you approve or discard them. Loro also gives each agent 25 `loro_*` MCP tools to use what Loro knows and does (search memory, safe Git, project actions, send you a file). You can switch any tool off in **Settings → MCP**.

## Settings worth knowing

Colour themes and fonts; what is sent to the agent with each message (memories, tools, proposals); notifications on the phone when a turn ends or an agent needs you; encrypted scheduled **backups**; automatic updates (off by default); and the **remote terminal** (off by default).
