# Extraction map

This repository is built from components of a panel in daily use. Code was rewritten or reduced for a general setup; no private history is included.

| Component | Reuse |
| --- | --- |
| `review-next.html` | Page shell and the original microphone guard; the look lives in `review-presentation.css`, in Geist |
| `panel.js` | Card, set up, phone, History and finish screens; note and verdict writes and one-shot recording adapted from the working panel |
| `review-presentation.js/css` | Shared prose helpers and phone presentation rules; content-specific branches removed |
| `card_templates.py` | New here: the eight fixed drawings, their rules and the refusal of card styling |
| `dots.py` | New here: the dot drawing kit for charts and objects |
| `card_insights.py` | New here: the counts on the finished page |
| `mic-outbox.js` | Retained IndexedDB chunks, audio integrity checks and durable acknowledgement; completion adapted for audio-only notes |
| `panel_audio.py` | Durable original audio archive and capture identity checks; storage defaults changed to the configured panel directory |
| `panel_verdict_log.py` | Original descriptor lock, append, fsync, request identity and readback boundary |
| `pwa/` | Original offline shell, logo, icons and network-only service worker; manifest description generalized |
| `server.py` | Reduced HTTP adapter for the working card shape, media, verdict, snapshot, voice and token-auth routes |
| `panel_card_publish.py` / `card_gate.py` | Reduced publishing contract: one question, plain why, exact repeat and identity protection, supported attachments and atomic creation |

The practice cards in `examples/lab` come from `scripts/lab/make_lab.py`, which computes their numbers. The Earthrise photo is by NASA (Bill Anders, Apollo 8, AS08-14-2383); see `examples/MEDIA-CREDITS.md`.

The full edit timeline and domain-specific review workflows are outside this fork. The retained card flow includes pictures, clips, a full size view, choices, notes, audio and history. Demo content is invented. The bundled demo media license is in `examples/MEDIA-LICENSE.txt`.
