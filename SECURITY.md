# Security and privacy

Please report security issues privately through GitHub's private vulnerability reporting feature if it is available. If it is unavailable, open a minimal issue asking for a private contact channel. Do not post exploit details, API keys, transcripts or logs containing credentials.

## Before you install

- Review the hook and the checkout location. The hook runs local Python code when a prompt is submitted. Keep the project outside directories where untrusted collaborators can change it.
- Set only the keys needed for your chosen modes. Use provider-level spending limits where available. A custom base URL receives the credential for that family. Use only endpoints you control or explicitly trust.
- Keep the host configuration, backups, generated state and transcripts outside the Git checkout. Check staged changes before committing. Rotate any accidentally disclosed credentials through their issuing provider.
- Treat generated text as untrusted. Verify an action independently before allowing an assistant to act on a peer suggestion.
- Quick and full modes can forward confidential user text automatically. History sharing is optional. The built-in pattern check is incomplete. Do not share secrets or restricted documents.

## What stays on disk

The project maintains local settings, per-chat overrides, model and chat IDs, window placement and SQLite token counters. It does not keep a separate log of prompt bodies. The host application, API providers and any configured gateways can have their own storage policies. The toolbar may display chat titles on screen.
