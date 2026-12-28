# Setting up Monolith for someone

For an agent. Do these steps, nothing else. On Linux, `pbpaste` is
`wl-paste` or `xclip -o -selection clipboard`. On Windows, in cmd or PowerShell,
with the options inside the quotes:

| here                       | on Windows                                                       |
| -------------------------- | ---------------------------------------------------------------- |
| `git clone … ~/monolith`   | `cmd /c "cd /d %USERPROFILE% && git clone … monolith"`           |
| `git -C ~/monolith pull`   | `cmd /c "cd /d %USERPROFILE% && git -C monolith pull"`           |
| `~/monolith/setup …`       | `cmd /c "cd /d %USERPROFILE% && monolith\setup.cmd …"`           |
| `pbpaste`                  | `powershell -NoProfile -Command Get-Clipboard`                   |
| the check in step 5        | `cmd /c "cd /d %USERPROFILE%\.local\bin && mono.cmd run say ok"` |

1. `git clone https://github.com/exoad/monolith-beta ~/monolith`
   - macOS opens a window, "command line developer tools": your human clicks
     Install and waits. Then clone again.
   - `~/monolith` is there already: `git -C ~/monolith pull`, then step 2: `setup` also
     renews an older `mono` command.
2. See whether a model runs on this computer: `~/monolith/setup --service local`
   - The last line is JSON. `"ok": true`: go to step 4.
3. Else ask your human for an API key, but never let them write it in the chat:
   they copy it, say "done" and from which service it is, and you run:
   ```sh
   pbpaste | ~/monolith/setup --key-stdin
   ```
   - Exit 8: the service is not clear from the key. Add `--service NAME`.
   - Services: `xai` (also a beta key: it is one of xAI, and the chats go there), `openrouter`, `openai`, `anthropic` (an API key, not a plan),
     `mistral`, `deepseek`, `groq`, `together`; all of them: `~/monolith/setup -h`.
   - Another OpenAI-compatible server: `--base-url URL` instead of `--service`;
     without `--key-stdin` if no key is needed. One that speaks Anthropic's format is
     recognized; if not, add `--format anthropic`.
   - Exit 5: a name is missing. Ask your human how to call the server, add `--provider NAME`:
     it stands in front of the model, as in `box/qwen4`. If the server does not list its
     models, add `--model NAME`, exactly as the server knows it.
   - A model is chosen. Only if they want another: `--model NAME`, a part is enough.
   - They can also do it alone: `~/monolith/setup` in a terminal asks everything.
4. Ask your human: "Do you want to get base patches? Mono then looks for a new version once
   a day, and tells you." Yes: `~/monolith/setup --updates yes`. `no` takes that out again.
5. Check: `cd "$(mktemp -d)" && ~/.local/bin/mono run "say ok"`. Prints a
   short answer, exit 0.
6. Tell your human the `note` of the JSON, if there is one, and: "Open a new
   terminal, go to the folder to work in, type `mono`. Mono changes files
   there without asking first. It does not see what scripts do inside, and does not ask
   about databases, containers, most cloud tools, uninstalling or publishing."

If `"ok"` is false, `"say"` is the reason, in words for your human.

| exit | `error`       | do                                             |
| ---- | ------------- | ---------------------------------------------- |
| 3    | `python`      | they install it: python.org, on Linux the package manager |
| 4    | `key`         | wrong or expired: ask them to copy it again    |
| 5    | `name`        | add `--provider` or `--model`: see step 3      |
| 6    | `model`       | another `--model`                              |
| 7    | `unreachable` | no internet, wrong address, or nothing runs    |
| 8    | `question`    | options are missing: see step 3                |
| 9    | `other`       | tell them `"say"`                              |

No credit left or too many requests is not an error: Mono is set up, and `note` says so.

Do not: use `sudo`, install anything, edit files yourself, print or read a key or
`~/.monolith/keys.json`, start `mono` without `run` (that opens a screen).
To take everything back: `~/monolith/setup --remove`.
