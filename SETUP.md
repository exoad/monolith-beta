# Setting up Monolith for someone

For an agent. Do these steps, nothing else.

1. `git clone https://github.com/exoad/monolith-beta ~/monolith`
   - macOS opens a window, "command line developer tools": your human clicks
     Install and waits. Then clone again.
   - `~/monolith` is there already: `git -C ~/monolith pull`, and go on with step 2: an
     older `mono` command must be written once more, and `setup` does that.
2. See whether a model runs on this computer: `~/monolith/setup --service local`
   - The last line is JSON. `"ok": true`: go to step 4.
3. Else ask your human for an API key, but never let them write it in the chat:
   they copy it, say "done" and from which service it is, and you run:
   ```sh
   pbpaste | ~/monolith/setup --key-stdin
   ```
   - If that ends with 8, the key does not tell its service: add `--service NAME`.
   - Services: `xai` (also a beta key: it is one of xAI, and the chats go there), `openrouter`, `openai`, `anthropic` (an API key, not a plan).
   - Another OpenAI-compatible server: `--base-url URL` instead of `--service`;
     without `--key-stdin` if it needs no key.
   - A model is chosen. Only if they want another: `--model NAME`, a part is enough.
   - They can also do it alone: `~/monolith/setup` in a terminal asks everything.
4. Check: `cd "$(mktemp -d)" && ~/.local/bin/mono run "say ok"`. It prints a
   short answer and ends with 0.
5. Tell your human the `note` of the JSON, if there is one, and: "Open a new
   terminal, go to the folder to work in, type `mono`. It changes files there
   without asking first."

If `"ok"` is false, `"say"` is the reason, in words for your human.

| exit | `error`       | do                                             |
| ---- | ------------- | ---------------------------------------------- |
| 3    | `python`      | they install it from python.org, then again    |
| 4    | `key`         | wrong or expired: ask them to copy it again    |
| 6    | `model`       | another `--model`                              |
| 7    | `unreachable` | no internet, wrong address, or nothing runs    |
| 8    | `question`    | options are missing: see step 3                |
| 9    | `other`       | tell them `"say"`                              |

No credit left or too many requests is not an error: it is set up, and `note` says it.

Do not: use `sudo`, install anything, edit files yourself, print or read a key or
`~/.monolith/keys.json`, start `mono` without `run` (it is a screen).
To take everything back: `~/monolith/setup --remove`.
