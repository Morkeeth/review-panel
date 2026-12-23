---
name: review-panel
description: Ask the person for a decision on one review card and wait for the answer. Use when you need them to choose, approve, or check a result before you go on, and when they say "send me a card", "ask me on the panel", "open the panel" "use it on my phone" or "show me the lab".
---

# Ask with one card

1. Prepare one real result and one question. Do not ask the same thing in chat.
2. Call `publish_card` with a new id. `what` says what they will see or get. `why` says what it changes for them. The question ends with a question mark. Give one to four answers of at most three words.
3. Attach real pictures or clips when there is something to look at. The tool says which folder to copy them into. `media` may be an empty list.
   For a comparison, a number or a graph, add `visual` with one of the templates that the tool lists. The panel draws it. Send words and numbers only: a card that brings its own styling is refused. When one thing says what the card is about, add it as `object`: a name from the tool's list, or your own drawing in rows of shades.
4. Tell the person in one line that a card is waiting, with the address the tool returned.
5. Call `wait_for_answer` with the id and `card_sha256`.

- `answered`: act on the verdict and the note. It covers only the version they saw.
- `still_waiting`: do other work that does not depend on it, then call again. Silence is never a yes.
- `unclear` or `version_mismatch`: rewrite the card and send it under a new id.

If they ask to see the panel, their history, or how to use it on a phone, call `open_panel`. Phone access is under Set up.

If they say "show me the lab" or want to try the panel, call `open_lab`. It adds eight practice cards. Never act on their answers.
