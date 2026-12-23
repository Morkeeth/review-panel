# Review panel

Your coding agent stops to ask a question in a terminal you aren’t watching. Review Panel shows that question as one card, on this computer or on your phone. You tap an answer and the agent carries on.

<p><img src="docs/first-card.png" width="390" alt="A card titled Pick a poster, with two seed swap posters side by side and an answer for each."></p>

## Install

You need Claude Code or Codex, git, and Python 3.9 or newer, on macOS or Linux. Run one of these in a terminal:

```text
claude plugin marketplace add Morkeeth/review-panel && claude plugin install review-panel@review-panel
```

```text
codex plugin marketplace add Morkeeth/review-panel && codex plugin add review-panel@review-panel
```

Then start the agent in any project and say:

```text
show me the lab
```

Eight practice cards open in your browser: a photo, a graph, a failing test, three doors and a goat. The agent may first ask if it can use the panel; say yes. After the last card the page tells you what you did.

<p><img src="docs/lab.png" width="780" alt="Three phone screens. A refused payment with three possible messages, three doors with a goat behind one, and the last page with a count of the answers."></p>

When you want a real one, ask:

```text
Send me a first review card about this project.
```

Tap an answer, and the agent reads it and carries on. You can install it in both agents. They share one panel.

If you already have a copy from GitHub, run `git pull` in its folder and start it again. Older versions did not check which address a request was meant for. This one answers only at your own computer’s address unless you set a password.

## Everyday use

Ask for a card whenever you want one, or say “open the panel”. Your agent also learns to ask this way when it needs a decision from you.

- **Your data.** Cards, answers and recordings stay in `~/.review-panel` on your computer. There is no account.
- **Running.** The page starts with the first card. It stops about ten minutes after your last agent session closes.
- **Update.** Claude Code: `claude plugin marketplace update review-panel && claude plugin update review-panel@review-panel`. Codex: `codex plugin marketplace upgrade review-panel && codex plugin add review-panel@review-panel`. Then start a new session. Your answers are kept.
- **Remove.** `claude plugin uninstall review-panel@review-panel` or `codex plugin remove review-panel@review-panel`. Delete `~/.review-panel` if you also want your cards and answers gone.

## Use it on your phone

Open **Set up › Use it on your phone** on the computer. It turns on a password and shows the one command that connects the phone over Tailscale, a private network between your own devices. Then open the https address on the phone, enter the password and choose **Add to Home Screen**.

The panel itself only listens on your own computer. Without a password it answers no other address. To stop, choose **Turn off phone access** and run `tailscale serve --https=443 off`.

## Try it without an agent

```text
git clone https://github.com/Morkeeth/review-panel.git && cd review-panel && python3 server.py
```

This opens three sample cards: pick a poster, leave a note, check a finished job. After them the page shows how to connect an agent to this copy. A copy keeps its own cards in its `data` folder, apart from the installed panel. If you already use a copy, it keeps working. To change over, remove its `review-panel` entry from your project’s `.mcp.json` or `.codex/config.toml`, then install as above.

The rest is reference, for when you need it.

## Phone access for a copy

The phone needs HTTPS for the microphone and for the installable app. The simplest path is a private network you already trust.

**Tailscale (recommended).** Install Tailscale on the computer and the phone and sign in with the same account. Stop the panel first. Then run this from the `review-panel` folder. **Set up › Use it on your phone** shows a shorter block that does the same, with your folder and port filled in:

```sh
PANEL_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')" &&
[ "${#PANEL_TOKEN}" -ge 24 ] &&
export PANEL_TOKEN &&
printf 'Password: %s\n' "$PANEL_TOKEN" &&
tailscale serve --bg 8080 &&
PANEL_SECURE_COOKIE=1 python3 server.py --port 8080
```

The first line it prints is the password. Send it to the phone through a password manager or another private channel you already use, and never through a public or shared chat. Once the server is running, open the HTTPS address printed by Tailscale on the phone, enter the password, then use **Add to Home Screen**. The server still listens only on 127.0.0.1; Tailscale forwards to it. To use a different port, replace both occurrences of `8080` in the block. When finished, stop the server with Control-C and run `tailscale serve --https=443 off` to remove the forwarding rule.

**Your own reverse proxy.** Start the loopback server with a long random `PANEL_TOKEN` and `PANEL_SECURE_COOKIE=1`, then forward with an HTTPS proxy that preserves the original `Host` header. For example, Caddy can use `reverse_proxy 127.0.0.1:8080`. With nginx, add `proxy_set_header Host $http_host;` to the location block so cross-origin protection can validate requests.

## Publish a card

Your agent does this for you. To do it by hand in a copy, write a JSON file with these fields: `id`, `title`, `project`, `created`, `what`, `why`, `question`, `options`, `media`, `lane`, `evidence` and `recommendation`. The optional `context` field adds supporting detail. `media` may be an empty list when there is nothing to show. See `examples/queue/sample-1-poster.json` and `card.schema.json`.

Copy an example to `proposal.json`. Give it an `id` you have not used before, one question that ends with a question mark, and one to four options of at most three words. Put pictures and clips in `data/media` and write their paths as `media/name.png`. An absolute path works too, if the file is inside a folder listed in `MEDIA_ROOTS`.

The first two commands only check. `--publish` puts the card on the page:

```sh
python3 card_gate.py proposal.json
python3 panel_card_publish.py proposal.json
python3 panel_card_publish.py proposal.json --publish
```

The publisher checks media through the server's validator, refuses used identities and exact repeated results, and creates the queue file without replacing an existing file. The standalone card gate checks wording and structure; the publisher also checks that the attachments exist and can be served. A green check does not establish whether a proposal is useful or true.

## Pictures that the panel draws

A card can carry a picture without anybody designing one. The agent adds `visual`: the name of a template, and words and numbers for it. The panel draws it.

```json
"visual": {"template": "bars", "unit": "%", "series": ["New", "Old"], "groups": [{"label": "Phones", "values": [93, 87]}]}
```

There are eight: `pair`, `words`, `tests`, `motion`, `bars`, `doors`, `numbers` and `line`. `python3 card_templates.py` prints an example of each. The charts are made of dots, and a small line says what one dot stands for. They share one set of type sizes, spaces and colours and one motion curve, all in `review-presentation.css`. The same input always gives the same picture, and the saved answer keeps the picture that was shown.

The gate refuses an unknown template, a field the template does not know, words that are too long for it, and any attempt to bring colours, fonts, CSS or HTML. `pair` takes two files in `media`; the others draw everything themselves. `words` can show its sentences alone, or each in place on a small payment screen. Cards with plain pictures and clips work as before.

### Draw your own object

`words`, `tests`, `bars`, `numbers` and `line` can also show one dotted object. Name one that is already there: `goat`, `bank card`, `broom`, `clock`, `coin` or `page`.

```json
"object": "broom"
```

Or your agent draws a new one as rows of text. 0 is light and 9 is black, a to j are the same shades in blue, and a point is empty. The panel turns the shades into dots.

[examples/own-drawing.json](examples/own-drawing.json) is a whole card with its own teacup. Look at it in the terminal first:

```sh
python3 dots.py examples/own-drawing.json
```

`dots.py` is the whole drawing kit, one file without anything to install.

## Configuration and authentication

`python3 server.py --no-open` does not open a browser. `--port` picks a port.

| Setting | Default | Purpose |
| --- | --- | --- |
| `PANEL_ROOT` | `data` beside the server | Queue, verdicts, snapshots and audio |
| `MEDIA_ROOTS` | `PANEL_ROOT/media` | Allowed media directories, separated by the system path separator |
| `PANEL_TOKEN` | unset | Shared access token for the reviewer and agents. The server refuses to start with one shorter than 24 characters |
| `PANEL_SECURE_COOKIE` | unset | Set to `1` behind HTTPS |

For another local dataset:

```sh
PANEL_ROOT=./another-panel python3 server.py
```

For phone access, keep the server on loopback behind HTTPS and require a long random `PANEL_TOKEN`. Set `PANEL_SECURE_COOKIE=1` so the browser sends the login cookie only over HTTPS. The login page exchanges the token for an HttpOnly, SameSite cookie. Agent requests may use `Authorization: Bearer` with the token. The login page calls this token the password.

Media, queue, history and audio routes all require authentication when a token is configured. Only explicitly attached files inside configured roots are served. The server does not browse arbitrary files. The PWA keeps the offline shell and logo; queue data and media always use the network.

## Notes and voice

A typed note saves after a short pause. It appends a `NOTE` row and leaves the card open. An answer carries the latest note and settles the card. Failed saves stay visible and retain the text. An answer is bound to the displayed version; changes to the card or its media require a reload before saving. Over HTTP, send JSON to `/verdict` with `id`, `verdict`, `note` and `shown_sha256`, which is the `card_sha256` from `/review.json`. Repeated identical answers return the existing row.

**Speak** records only after a tap and microphone permission. Tap again to stop. It also stops by itself after inactivity or when the tab remains hidden. The IndexedDB outbox keeps pending recordings for retry, checks their audio identity, and removes them only after the server confirms durable storage. Original audio is stored locally and plays from History. There is no automatic transcription or external audio service. A microphone requires localhost or HTTPS. Physical phone recording still needs testing in your browser.

Runtime data is ignored by Git. Back up the whole `PANEL_ROOT` folder, including snapshots and audio. Treat the token as a shared secret. This is a single-reviewer app, without separate accounts or a user administration system.

## More about the page and your agent

The interface is one page, light or dark like your device: the title, the pictures or clips, the question, the answers, then a note. To compare two pictures or clips, look for A and B under them: two upright ones sit side by side, wide ones are stacked, and playing one clip pauses the other. Tap a picture to see it full size. The arrows, the count and History sit in one bar at the bottom.

After the last card the page says what you did in that round: how often you took the agent’s suggestion, what you sent back and which words your notes repeat. It counts your saved answers on this computer and leaves a line out when there are fewer than four answers behind it.

Each answer goes into an append-only log beside a retained copy of the card and its media.

**Connect an agent to a copy.** One command adds the panel to your agent's project settings. Your agent's question then reaches your phone, and the agent reads your answer back. Neither of you writes JSON by hand. `panel_mcp.py` is a small MCP server that uses only the Python standard library. The **Set up** page shows this command with your folders filled in. Run it from your own project folder. If you started the server with your own `PANEL_ROOT`, put the same `PANEL_ROOT=/path/to/panel-data` in front:

```text
python3 /path/to/review-panel/panel_mcp.py --install claude --project .
```

Claude Code asks you once to approve a server from a project's `.mcp.json`; start `claude` in the project and accept it. For Codex, use `--install codex`. Codex reads the project's `.codex/config.toml` only after you trust the project; `codex mcp list` shows whether it loaded. Add `--dry-run` to see the change first. Without `--project`, the command only prints the entry. The installer writes one entry, with the full paths of the panel and its data folder, into the project's `.mcp.json` or `.codex/config.toml`. It keeps your other servers, and it refuses to replace a different `review-panel` entry. It never touches your user settings, and it never writes `PANEL_TOKEN`, because the MCP server reads the panel files directly.

The agent gets three tools:

| Tool | What it does |
| --- | --- |
| `publish_card` | Runs the same checks as `panel_card_publish.py`, then puts the card in the queue. Returns the id and `card_sha256`. |
| `wait_for_answer` | Waits up to `timeout_s` seconds (at most 540) for your answer. Typed notes come back as notes and never count as an answer. On timeout it returns `still_waiting`, never approval. An answer to another version of the card returns `version_mismatch`. |
| `list_open` | Lists the cards that are still waiting for an answer. |

The text you paste from **Set up** tells the agent to save the rule in its project instructions. [AGENT-SNIPPET.md](AGENT-SNIPPET.md) has a longer version if you want to write them yourself. It also keeps the manual path without MCP, using `panel_card_publish.py` and `verdicts.jsonl` or HTTP.

The frontend was extracted from an existing working panel. The note writes, microphone guard, retained voice outbox, durable audio archive, append boundary and PWA shell are retained or adapted. The server is a small adapter around those components. Private integrations and content were removed. The type is Geist, under the licence in `fonts/`. [LEARNINGS.md](LEARNINGS.md) explains the decisions behind the flow; [SOURCE-MAP.md](SOURCE-MAP.md) identifies the reused components.

For automated checks, run `python3 -m unittest discover -s tests`. The optional phone browser test needs Playwright: `python3 -m pip install playwright`, `python3 -m playwright install chromium`, then `python3 tests/phone_flow.py`. It starts its own isolated server, answers the three samples at 390 pixels, opens the connect and phone pages, receives an agent’s card with two clips and checks browser errors. `python3 tests/agent_flow.py` runs the agent path from a fresh clone in an empty home folder: it installs the MCP entry, publishes an invented card, answers it at phone width and reads the answer back through `wait_for_answer`. A separate recording check feeds synthetic Web Audio into the native recorder and outbox; it does not test a physical microphone.

## Before you publish a copy

`scripts/public_scan.py` is a leak scan and pre-push gate. It checks the tree, every commit message and patch, and attached binaries for home paths, key shapes and long numbers, plus the private words you list in a JSON file kept outside the repository. It prints counts only. Install it with `cp scripts/public_scan.py .git/hooks/pre-push`, then point it at your file with `git config publicscan.deny ~/somewhere/private.json`. Without that file the push is refused. See the top of the script for the file format.
