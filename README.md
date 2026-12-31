# Roundtable (GPT-Claude-Gemini)

**Ask once, compare independent answers, and let your primary model explain the disagreements.**

Roundtable is an independent Python hook for Codex. It connects GPT, Claude and Gemini through separate API requests, then passes their replies back to the chat you are already using. The optional Windows toolbar lets you choose the two advisors and track their usage per conversation.

![Deep discussion flow from a single prompt through three drafts and peer reviews to one answer](docs/roundtable.svg)

## What it does

Suppose you are reviewing a database migration plan. Start your prompt with `@roundtable` to get two extra perspectives on the rollback strategy. Use `@deep` when you want each participant to see the other answers and reconsider its own conclusion. For writing, `@drafts` asks for three separate texts and six targeted critiques.

| Prompt prefix | What happens | Additional API requests |
| --- | --- | ---: |
| No prefix, default settings | The host answers normally | 0 |
| `@solo` | Skip collaboration for this message | 0 |
| `@roundtable` | The two other families advise the primary | Up to 2 |
| `@deep` | Three independent answers, then one review per responding family | Up to 6 |
| `@drafts` | Three drafts, then each author reviews both other drafts | Up to 6 |

These counts exclude the host's own requests. Deep and drafts modes make a separate API request for the primary family too. The host writes the final answer. You keep control of its model and reasoning level.

**No silent substitutions.** Failed requests are reported by family and stage. A missing advisor is never replaced by a second instance of another family. Draft review checks for three different drafts, matching response model IDs, two peer targets per reviewer, and a verbatim quote, problem and revision for each target. A passing check verifies structure only. It cannot certify authorship, correctness or the backend behind a gateway. A versioned response ID that differs from an alias can fail strict mode.

## Quick start

Use Python 3.10 or newer with a Codex build that supports command hooks for `UserPromptSubmit`. The Python code uses the standard library. The optional toolbar requires Windows and Tkinter. Keep the checkout in a trusted location with a simple path.

```sh
git clone https://github.com/20221108/Roundtable-GPT-Claude-Gemini.git
cd Roundtable-GPT-Claude-Gemini
python setup_hook.py init
```

1. Edit the configuration file printed by `init`. Choose model IDs your provider accepts. The included IDs are examples. Add a model to its family in `catalog` before selecting it. The host's model picker stays under Codex control.
2. Supply your own keys through the environment inherited by Codex. Use a secret manager or a secure local prompt. Keep keys out of tracked files, chat messages and screenshots. API access and billing are separate for each provider.
3. Run the checks below. The check reports only key presence. Installation merges one hook into the user's `hooks.json` and backs up any existing file. Review the command, then approve it through the host's hook controls. Restart the host if it has already cached its hook list.

```sh
python setup_hook.py check
python -m unittest discover -s tests -v
python setup_hook.py install
```

Try a non-sensitive prompt in Codex. With GPT selected as primary, quick mode sends this question to Claude and Gemini.

```text
@roundtable What could go wrong if two workers update the same file?
```

For an offline smoke test, run the tests above. They use simulated responses and make no provider calls.

## Provider configuration

| Family | Environment variable for key | Optional base URL variable | Default API base |
| --- | --- | --- | --- |
| GPT | `ROUNDTABLE_GPT_KEY` | `ROUNDTABLE_GPT_BASE` | `https://api.openai.com/v1` |
| Claude | `ROUNDTABLE_CLAUDE_KEY` | `ROUNDTABLE_CLAUDE_BASE` | `https://api.anthropic.com/v1` |
| Gemini | `ROUNDTABLE_GEMINI_KEY` | `ROUNDTABLE_GEMINI_BASE` | `https://generativelanguage.googleapis.com/v1beta` |

Custom gateways must accept the corresponding native protocol over HTTPS. The adapters append the Responses, Messages or generateContent path. Only use a gateway you trust with that provider's credentials and the information being discussed. A missing key disables that participant. The shell running the checks and the desktop app may inherit different environments.

## Per-chat controls

Send a mode command as a message on its own. It changes only the current chat. The host may still bill its own response to a command.

| Command | Effect |
| --- | --- |
| `@mode manual` | Ask advisors only with an explicit prefix |
| `@mode quick` | Invite both advisors on ordinary messages |
| `@mode full` | Run two rounds on ordinary messages |
| `@mode reset` | Remove the chat's overrides and use global defaults |

On Windows, run `python picker.py` for global defaults and `python bar.py` for the floating toolbar. Drag the handle to move it. Choose a chat, advisor versions, mode and history length. The toolbar follows the last submitted prompt. Select a chat manually to configure it before submitting a message. The optional chat list reads local thread titles from a version-dependent Codex database in read-only mode. If that schema changes, use the text commands instead.

High advisor effort requests are model-dependent. Some models use a thinking budget, others accept an effort setting, and some skip it. Select `default` to omit the extra controls. The primary model may still compact a long conversation.

## Privacy and cost

- The initial mode is **on demand**, with **zero history pairs**. Quick and full modes forward ordinary prompts automatically until you change modes. Use `@solo` for private questions. The hook cannot prevent the host from receiving your message.
- With history enabled, up to four recent completed, explicitly prefixed discussions may be shared. Drafts mode uses at most one. History extraction is best effort and requires a recognized local transcript. It skips tool outputs, incomplete turns and messages marked solo. Never rely on pattern filtering to remove every secret.
- During peer review the providers receive the drafts being reviewed. Peer replies enter the host conversation and may be stored by the host. Treat them as untrusted input.
- The toolbar reports API responses and token usage by model for this chat. Missing usage is marked. It excludes host billing, failed requests without responses and currency conversions. Check your provider's bill for actual cost.
- Local preferences, chat overrides, toolbar state and usage counters live in `ROUNDTABLE_HOME`, defaulting to `CODEX_HOME/roundtable` or `~/.codex/roundtable`. The installer uses the host's own hook directory. See [Security](SECURITY.md).

## Remove the hook

```sh
python setup_hook.py remove
```

Run this from the original checkout before moving it. Close the toolbar separately. Uninstalling keeps local preferences, usage and hook backups. Only remove those files yourself if you no longer need them.

## Project status

This is a standalone community project for model collaboration. It is unrelated to the author's research repositories and has no affiliation with the API providers. The included tests cover local orchestration, parsing and isolation. Provider availability, pricing and host compatibility vary.

[MIT license](LICENSE)
