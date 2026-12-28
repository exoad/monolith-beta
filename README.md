<p align="center"><img src="docs/pillar.png" width="80" alt=""></p>
<h1 align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg"><img src="docs/logo-light.svg" width="340" alt="Monolith"></picture></h1>
<p align="center"><b>A small base to build your own agent on.</b></p>
<p align="center">What the model outputs IS the harness.</p>
<p align="center">We don't make features. We take them away. Your agent adds them.</p>
<p align="center"><sub>Starts at about 370 KB · 73 pieces · 0 dependencies</sub></p>
<p align="center"><img src="docs/demo.gif" width="800" alt="Asked in the chat, Mono puts an outline of the code beside it, turns to the Nord colors and shows the errors from rust-analyzer"></p>
<p align="center"><sub>Demo. The model's replies are scripted, the rest is Mono running.</sub></p>


## Start

### Let your agent do it

```text
Set up https://github.com/exoad/monolith-beta for me. Follow SETUP.md.
```

### Do it yourself

```sh
git clone https://github.com/exoad/monolith-beta ~/monolith && ~/monolith/setup
```

On Windows, in cmd or PowerShell:

```bat
cmd /c "cd /d %USERPROFILE% && git clone https://github.com/exoad/monolith-beta monolith && monolith\setup.cmd"
```

- Changes and deletes files in the current folder **without asking**; keeps
  copies for 14 days, not of what a script does unseen.
- **No sandbox.** Goes by the words of a command: asks before installs,
  administrator rights, passwords, erasing disks, throwing away unsaved work
  in git, and deleting or overwriting files elsewhere. What a script does inside is not seen;
  databases, containers, most cloud tools, uninstalling and publishing are not asked about.
- For a first try use a spare folder. To be safe, use a VM.
- Answers can be wrong. Linux desktops are hardly tried.

## Build your own

Type `mono`, then this first:

```text
Read your own pieces. Then ask me, one at a time:
what I'll use you for, how you should talk, and how you should look.
Then rewrite yourself while I watch: your prompt, your colors,
and one tool I'll actually need, that I can call with / too.
Tell me what you changed and how to undo it.
```

Then whatever is missing:

```text
build yourself a memory
always answer in Dutch
ask me before every git commit
use the Nord colors
turn yourself off
```

`/` makes the box Python, your own. You are the first call: `/quit` is `quit()`.

```python
/x = 5
/files = read(".")
/for f in files: agent(f"check {f}")
```

In a message, `{files}` is your variable: `which of {files} are too big?`

## Your agent doesn't need so much shit

<div align="center">

|                          | Monolith | FreeHand | Prime | pi   | opencode | Codex  | Claude Code |
|:------------------------ | :------: | :------: | :---: | :--: | :------: | :----: | :---------: |
|Built-in tools ¹          | 2        | 1–2      | 1     | 10   | 14+      | 10+    | 55+         |
|Dependencies ²            | 0        | 23       | 260+  | 110+ | 400+     | 900+   | ?           |
|MCP                       | ✗        | ✓        | ✓     | ✓    | ✓        | ✓      | ✓           |
|Plugins or extensions     | ✗        | ✗        | part  | ✓    | ✓        | ✓      | ✓           |
|Event hooks               | ✗        | ✓        | ✗     | ✓    | ✓        | ✓      | ✓           |
|Skills                    | ✗        | ✓        | ✓     | ✓    | ✓        | ✓      | ✓           |
|Memory                    | ✗        | ✗        | ✓     | ✗    | opt-in   | opt-in | ✓           |
|Plan mode                 | ✗        | ✗        | ✗     | ✗    | ✓        | ✓      | ✓           |
|Web search tool           | ✗        | ✗        | skill | ✗    | ✓        | ✓      | ✓           |
|Sandbox                   | ✗        | ✗        | ✗     | ✗    | ✗        | ✓      | opt-in      |
|Subagent roles            | ✗        | ✗        | part  | ✗    | ✓        | ✓      | ✓           |
|Permission modes          | ✗        | ✗        | ✗     | ✗    | ✓        | ✓      | ✓           |
|Voice                     | ✗        | ✗        | ✗     | ✗    | ✓        | ✓      | ✓           |
|Cloud or remote           | ✗        | ✗        | ✗     | opt-in | ✓        | ✓      | ✓           |
|Telemetry ³               | ✗        | ✗        | opt-out | opt-in | ✗        | opt-out | opt-out     |
|Rewrites its own tools    | ✓        | part     | part  | ✓    | ✓        | part   | ✓           |
|Rewrites its own prompt   | ✓        | ✗        | part  | ✓    | ✓        | part   | ✓           |
|Rewrites its own interface| ✓        | ✗        | part  | part | part     | part   | part        |
|Rewrites its own loop     | **✓** ⁴  | ✗        | ✗     | part | part     | part   | part        |

<sub>¹ All that ship, not all on at once. Monolith: `python` and `make`.<br>
² Other people's packages in it, on a Mac. Claude Code: closed source, not counted.<br>
³ Usage data to the maker. Opt-out: on until switched off.<br>
⁴ While running, loader included.<br>
✓ any of it, by a documented way; some need a reload. Part: only what the maker opened, such as hooks or themes.<br>
Memory: facts the agent keeps for later chats. Monolith keeps only tools and edits.<br>
Subagent roles: ready ones, such as an explorer. Monolith has `agent()`, without roles.<br>
Permission modes: a switch between asking and not asking. Monolith has one way: ask before what looks risky.<br>
Prime: Prime Agent. pi, remote: with Pi Roam. 27 December 2026</sub>

<sub>⚠︎ <b>CAUTION:</b> Agent may self-improve, but may also self-lobotomize.</sub>

</div>

## Commands

```text
mono run "PROMPT"  one task, no screen
mono --resume      the last chat
mono --safe        as shipped, this once
mono pieces        all parts and tools
mono undo NAME     the version before
mono remove NAME   drop a tool or changes
mono restore       list the kept copies
mono restore TEXT  bring back by name
```

In the chat: `/help`, `/undo`, `/quit`, and every tool your Mono made, such as
`/tool_name(...)`. `<Esc>` stops the work, `/yes` changes how long a yes counts.
`mono run` refuses what needs a yes.

<details><summary>Settings</summary>

`~/monolith/setup` (Windows: `setup.cmd`) again changes the model, the key or the base patches;
`--remove` undoes the setup.
By hand, in `~/.monolith/config.json`:

```json
{"models": {"llama.cpp/qwen4": {
  "base_url": "http://127.0.0.1:8080/v1",
  "model": "qwen4"}}}
```

A name is `<provider>/<model>`; an older one, such as `main`, still works.

For a model:

- `"key_env": "MY_KEY"`: the environment variable with the key; else `setup` keeps
  the key in `keys.json`, only for you to read
- `"context": 32000`: tokens, if the server does not tell; else 128000
- `"format": "anthropic"`: a server that speaks Anthropic's Messages, not chat completions
- anything else, such as `"temperature": 0.2`, goes to the server

Beside `"models"`:

- `"kept": [14, 5]`: copies for 14 days, up to 5 GB; `0` for none, deletes all
- `"patience": 60`: seconds until `mono run` stops code that only computes; `0` for never

`MONOLITH_HOME`: another folder than `~/.monolith`.

</details>

Tests: `python3 tests/test_core.py`. License: [Apache-2.0](LICENSE).
