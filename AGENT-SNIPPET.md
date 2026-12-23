# Review decisions with the panel

Installed the panel as a plugin? Then your agent already has these rules. This page is for a copy you cloned.

## With the MCP server (recommended)

The panel’s **Set up** page shows this command and a shorter text to paste, with your folders filled in. Add `PANEL_ROOT=/path/to/panel-data` in front only if the running server uses one:

```text
python3 /path/to/review-panel/panel_mcp.py --install claude --project .
python3 /path/to/review-panel/panel_mcp.py --install codex --project .
```

Add `--dry-run` to see the change first. Then paste this into your project instructions for Claude Code or Codex:

> When a human decision is needed, prepare one concrete result and one question. Call the review-panel tool `publish_card` with a card that has a new id. Attach real screenshots or clips inside the panel's media roots, or add `visual` with one of the panel's templates and only words and numbers. Explain what changes for the reviewer. Keep each option to three words or fewer.
>
> Then call `wait_for_answer` with the id and the `card_sha256` that `publish_card` returned. Act only on status `answered`. If the status is `still_waiting`, do independent work and call it again. Silence is never approval. If the status is `unclear` or `version_mismatch`, rewrite the card and publish a new id. Do not ask the same decision in chat. An approval applies only to the version shown.

## Without MCP (fallback)

> When a human decision is needed, prepare one concrete result and one question. Write a JSON card using the panel example. Give it a new identity and attach the real screenshots or clips within the configured media roots. Explain what changes for the reviewer. Keep options at most three words each.
>
> Run `python3 panel_card_publish.py proposal.json` in the panel repository, then run it with `--publish` after validation passes. Use the same PANEL_ROOT and MEDIA_ROOTS as the running server. Leave existing queue files, verdicts, voice notes and snapshots intact.
>
> Wait for a non-NOTE row with this card's id in PANEL_ROOT/verdicts.jsonl. Read the note, chosen option and retained snapshot. Keep NOTE rows and voice recordings as feedback; they do not settle the card. Do independent work while waiting. Do not ask the same decision in chat or infer approval from silence. An approval applies to the version shown. Publish a new card when the result changes.
>
> For HTTP access, fetch /review.json and send JSON to /verdict with id, verdict, note and shown_sha256 from the served card_sha256. Include Authorization: Bearer with the configured access token. Retry a failed save with the same content. If the version changed, reload and ask the reviewer to inspect the new version.
