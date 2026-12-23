"""What the finished page can say about a round, counted from the saved answers only.

Every line is a count, a time or a name taken from the log. With fewer than ENOUGH answers to
stand on, a line is left out. Nothing here guesses what a person meant.
"""
from collections import Counter
from datetime import datetime
import re
from statistics import median

import card_templates

ENOUGH = 4            # answers a comparison needs
REPEATED = 3          # different notes that must share a word
ROUND_GAP = 30 * 60   # seconds without an answer that end a round
STOP = set('about also another because been before better both card cards could does dont doing done each even every from have here into just like '
           'look looks make maybe more most much need needs only other over really same should some still such than that thats their them then there '
           'these they thing think this those through very want wants well were what when where which will with would your youre'.split())


def when(row):
    try:
        return datetime.fromisoformat(str(row.get('ts')).replace('Z', '+00:00')).timestamp()
    except ValueError:
        return 0.0


def last_round(rows, skip=()):
    """The newest answers that follow each other without a long pause. A note alone is not an answer."""
    last = {r['id']: r for r in rows if r.get('verdict') != 'NOTE' and r['id'] not in skip}
    found = []
    for row in sorted(last.values(), key=when, reverse=True):
        if found and when(found[-1]) - when(row) > ROUND_GAP:
            break
        found.append(row)
    return found[::-1]


def suggested(card):
    """The answer the agent recommended, read the same way the card shows it."""
    said = str(card.get('recommendation') or '').upper()
    return max((o for o in map(str, card.get('options') or []) if said.startswith(o.upper())), key=len, default=None)


def took(seconds):
    seconds = max(1, round(seconds))
    return f'{seconds // 60} min {seconds % 60} s' if seconds >= 60 else f'{seconds} s'


def named(items):
    return items[:3] + ([f'and {len(items) - 3} more'] if len(items) > 3 else [])


def repeated(notes):
    """Words that stand in several notes, counted once for each note."""
    seen = Counter(w for note in notes for w in set(re.findall(r'[^\W\d_]{4,}', note.replace('’', '').replace("'", '').lower())) - STOP)
    top = sorted((-n, w) for w, n in seen.items() if n >= REPEATED)
    return [(w, -n) for n, w in top[:3]]


def summary(answers):
    """answers: (log row, retained card) pairs, oldest first."""
    n = len(answers)
    if not n:
        return {'answered': 0}
    cards = []
    for row, card in answers:
        pick, said = row['verdict'], suggested(card)
        state = 'unclear' if pick == 'UNCLEAR' else 'chose' if said is None else 'with' if pick == said else 'own'
        cards.append({'title': str(card.get('title') or row['id']), 'pick': pick, 'state': state, 'kind': card_templates.kind(card),
                      'note': str(row.get('note') or '').strip(), 'secs': max(0, float(row.get('elapsed_ms') or 0)) / 1000})
    result = {'answered': n, 'ended': when(answers[-1][0]), 'time': took(sum(c['secs'] for c in cards)),
              'lead': '1 card answered' if n == 1 else f'{n} cards answered', 'marks': [], 'rows': [], 'next': None}
    practice = all(card.get('lane') == 'lab' for _, card in answers)
    if practice:
        result['next'] = {'why': 'That was practice. Now let your agent ask about something real.', 'say': 'Send me a first review card about this project.'}
    if n < ENOUGH:
        return result

    of = lambda state: [c for c in cards if c['state'] == state]
    unclear, own, compared = of('unclear'), of('own'), len(of('own')) + len(of('with'))
    result['marks'] = [{'title': c['title'], 'state': c['state'], 'secs': max(1, round(c['secs']))} for c in cards]
    rows = result['rows']
    if len(unclear) * 3 >= n:
        result['lead'] = f'You sent back {len(unclear)} of {n} cards'
    elif compared >= ENOUGH and not own:
        result['lead'] = 'You took every suggestion'
    elif compared >= ENOUGH and len(own) * 3 >= compared:
        result['lead'] = f'You chose your own way {len(own)} times'
    if compared >= ENOUGH:
        rows.append({'label': 'Took the agent’s suggestion', 'value': f'{compared - len(own)} of {compared}',
                     'detail': named([c['title'] + (' You' if c['title'][-1:] in '?!.' else ': you') + f' chose {c["pick"]}' for c in own])})
    if unclear:
        kinds = Counter(c['kind'] for c in cards)
        shares = sorted(((sum(c['kind'] == k for c in unclear) / size, k) for k, size in kinds.items() if size >= ENOUGH), reverse=True)
        silent = [c for c in unclear if not c['note']]
        if len(shares) > 1 and shares[0][0] > shares[1][0]:
            worst = shares[0][1]
            rows.append({'label': f'Sent back most often: {worst}', 'value': f'{sum(c["kind"] == worst for c in unclear)} of {kinds[worst]}', 'detail': []})
        rows.append({'label': 'Sent back with no note', 'value': f'{len(silent)} of {len(unclear)}', 'detail': named([c['title'] for c in silent])}
                    if silent else {'label': 'Sent back, each with a note', 'value': str(len(unclear)), 'detail': named([c['title'] for c in unclear])})
    notes = [c['note'] for c in cards if c['note']]
    words = repeated(notes)
    if words:
        rows.append({'label': 'Words your notes repeat', 'value': ', '.join(w for w, _ in words), 'detail': [f'Each in {words[0][1]} of {len(notes)} notes'] if len(words) > 1 and len({k for _, k in words}) == 1
                     else [f'{w}, in {k} of {len(notes)} notes' for w, k in words]})
    # Typing a note takes time, so only cards without one say how long a look took.
    looks = [c for c in cards if not c['note'] and c['secs'] > 0]
    chose, back = ([c['secs'] for c in looks if (c['state'] == 'unclear') == flag] for flag in (False, True))
    if len(chose) >= ENOUGH and len(back) >= ENOUGH:
        rows.append({'label': 'Typical time to choose', 'value': took(median(chose)), 'detail': [f'Typical time to send one back: {took(median(back))}']})
    elif len(chose) >= ENOUGH:
        order = sorted((c for c in looks if c['state'] != 'unclear'), key=lambda c: c['secs'])
        rows.append({'label': 'Longest look', 'value': took(order[-1]['secs']), 'detail': [order[-1]['title'], f'Quickest, {took(order[0]["secs"])}: {order[0]["title"]}']})
    if practice:
        return result
    if unclear:
        result['next'] = {'why': 'Your agent can rewrite what was unclear.', 'say': 'Rewrite the cards I marked unclear. Read my notes first. Send each one under a new id.'}
    elif compared >= 2 * ENOUGH and not own:
        result['next'] = {'why': 'You agreed every time, so it can ask you less.', 'say': 'Decide small things yourself. Send me a card when it costs money, goes public or is hard to undo.'}
    elif len(own) > 1:
        result['next'] = {'why': f'You chose differently {len(own)} times. Your agent can learn from that.', 'say': 'Look at the cards where I did not take your recommendation. Tell me in one line what you will do differently.'}
    return result
