<p align="center"><img src="docs/pillar.png" width="80" alt=""></p>
<h1 align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg"><img src="docs/logo-light.svg" width="340" alt="Monolith"></picture></h1>
<p align="center"><b>The barebones, recursive agent harness for any domain.</b></p>
<p align="center">We don't make features. We take them away. You add them.</p>
<p align="center"><sub>Starts at about 350 KB · 70 pieces · 0 dependencies</sub></p>
<p align="center"><img src="docs/demo.gif" width="720" alt="One terminal changes itself, then many others, each different"></p>


## Start

### Let your agent do it

```text
Set up https://github.com/exoad/monolith-beta for me. Follow SETUP.md.
```

### Do it yourself

```sh
git clone https://github.com/exoad/monolith-beta ~/monolith && ~/monolith/setup
```

- Changes and deletes files in its folder **without asking**; keeps copies
  for 14 days, not of what a script does unseen.
- **No sandbox.** Asks before installs, administrator rights, passwords,
  files elsewhere.
- Answers can be wrong. Only macOS is tested.

## Build your own

In the chat:

```text
always answer in Dutch
stop after 20 steps
ask me before every git commit
use the Nord colors
turn yourself off
```

## Your agent doesn't need so much shit

<div align="center">

|                            | Monolith | FreeHand | Prime | pi   | opencode | Codex | Claude Code|
|:-------------------------- | :------: | :------: | :---: | :--: | :------: | :---: | :---------:|
|Built-in tools ¹            | 2        | 1–2      | 1     | 8    | 14+      | 10+   | 60+        |
|MCP                         | ✗        | ✓        | ✓     | ✓    | ✓        | ✓     | ✓          |
|Plugins or extensions       | ✗        | ✗        | ✓     | ✓    | ✓        | ✓     | ✓          |
|Event hooks                 | ✗        | ✓        | ✗     | ✓    | ✓        | ✓     | ✓          |
|Skills                      | ✗        | ✓        | ✓     | ✓    | ✓        | ✓     | ✓          |
|Plan mode                   | ✗        | ✗        | ✗     | ✗    | ✓        | ✓     | ✓          |
|Web search tool             | ✗        | ✗        | skill | ✗    | ✓        | ✓     | ✓          |
|Sandbox                     | ✗        | ✗        | ✗     | ✗    | ✗        | ✓     | opt-in     |
|1st-party self-modification | **✓** ²  | part     | part  | part | part     | part  | part       |

<sub>¹ All that ship, not all on at once. Monolith: `python` and `make`.<br>
² Its tools, prompt, loop, screen and loader, while it runs.<br>
Part: add-ons, skills, notes or context, not loop or loader.<br>
Prime: Prime Agent. 26 December 2026</sub>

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

In the chat: `/help`, `/undo`, `/quit`, `<Esc>` to stop the work,
`/yes` for how long a yes counts. `mono run` refuses what needs a yes.

<details><summary>Settings</summary>

`~/monolith/setup` again changes the model or the key; `--remove` takes it back.
By hand, in `~/.monolith/config.json`:

```json
{"models": {"main": {
  "base_url": "http://127.0.0.1:8080/v1",
  "model": "MODEL ID"}}}
```

For a model:

- `"key_env": "MY_KEY"`: the environment variable with the key; else `setup` keeps
  it in `keys.json`, only for you to read
- `"context": 32000`: tokens, if the server does not tell
- anything else, such as `"temperature": 0.2`, goes to the server

Beside `"models"`:

- `"kept": [14, 5]`: copies for 14 days, up to 5 GB; `0` for none, deletes all
- `"patience": 600`: seconds until `mono run` stops code that only computes; `0` for never

`MONOLITH_HOME`: another folder than `~/.monolith`.

</details>

Tests: `python3 tests/test_core.py`. License: [Apache-2.0](LICENSE).
