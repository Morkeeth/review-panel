"""The eight fixed drawings a card can use. The agent sends words and numbers; this file draws.

A card names one template in its optional `visual` field. `errors` refuses anything the template
does not know, and `draw` turns the same input into the same HTML every time. Sizes, spacing,
colours and motion live only in review-presentation.css, so a card can never bring its own.
The dots themselves come from dots.py.
"""
from html import escape
import re
from urllib.parse import quote

import dots

# Names an agent might use to style a card. LOOK is refused at the top of a card, all of them inside the visual.
LOOK = {'style', 'styles', 'css', 'class', 'classname', 'html', 'svg', 'drawing', 'font', 'fontsize', 'color', 'colour', 'colors', 'colours'}
STYLING = LOOK | {'script', 'theme', 'background', 'width', 'height', 'padding', 'margin', 'radius',
           'animation', 'transition', 'easing', 'curve'}
MOVIES = ('.mp4', '.mov', '.m4v', '.webm')
LETTERS = 'ABC'


# Rules. Each takes a value and returns a problem in words, or None.
def text(limit):
    def rule(v):
        if not isinstance(v, str) or not v.strip():
            return 'must be text'
        if len(v) > limit or '\n' in v:
            return f'must be one line of at most {limit} characters'
        return None
    return rule


def number(low, high, whole=False):
    def rule(v):
        if isinstance(v, bool) or not isinstance(v, int if whole else (int, float)) or not low <= v <= high:
            return f'must be a {"whole " if whole else ""}number from {low:,} to {high:,}'
        return None
    return rule


def one_of(*values):
    return lambda v: None if isinstance(v, str) and v in values else 'must be ' + ' or '.join(values)


def many(low, high, rule):
    def check(v):
        if not isinstance(v, list) or not low <= len(v) <= high:
            return f'must be a list of {low}' + (f' to {high}' if high != low else '')
        return next((p for p in map(rule, v) if p), None)
    return check


def shape(need, may=None):
    may = may or {}

    def rule(v):
        if not isinstance(v, dict):
            return 'must be an object'
        extra = sorted(str(k) for k in v if k not in need and k not in may)
        if extra:
            return 'does not take ' + ', '.join(extra)
        for key, check in {**need, **may}.items():
            if key not in v:
                if key in need:
                    return f'needs {key}'
                continue
            problem = check(v[key])
            if problem:
                return f'{key} {problem}'
        return None
    return rule


def e(value):
    return escape(str(value), quote=True)


def num(value):
    return f'{value:,}' if isinstance(value, int) else f'{value:,.10g}'


def dot_is(what, values=(), size=1):
    """The small line that says what one dot stands for, with "about" when a value was rounded to whole dots."""
    about = 'about ' if any(abs(x / size - round(x / size)) > 1e-6 for x in values) else ''
    return f'<p class="v-dot-is">One dot is {about}{e(what)}.</p>'


def dotted(value, size):
    """How many dots a value gets. Something above zero always gets one."""
    return max(1, int(value / size + .5)) if value else 0


# Two pictures or clips
def pair(v, media):
    out = ''
    for i, (path, label) in enumerate(zip(media, v['labels'])):
        src = e('/media?p=' + quote(path, safe=''))
        name = f'{LETTERS[i]}, {e(label)}'
        shot = (f'<video controls playsinline muted loop preload="metadata" src="{src}" aria-label="{name}"></video>' if path.lower().endswith(MOVIES)
                else f'<button type="button" class="shot" data-zoom="{src}" aria-label="Open {name} full size"><img src="{src}" alt="{name}"></button>')
        out += f'<figure>{shot}<figcaption><b>{LETTERS[i]}</b> {e(label)}</figcaption></figure>'
    return out


# Two or three wordings, alone or each in place on the same payment screen
def words(v, media):
    if 'screen' in v:
        s = {k: e(x) for k, x in v['screen'].items()}
        return ''.join(f'<figure><div class="v-pay"><b>{s["amount"]}</b><span class="v-field">{s["card"]}</span><p>{e(c)}</p><i>{s["button"]}</i></div>'
                       f'<figcaption><b>{LETTERS[i]}</b></figcaption></figure>' for i, c in enumerate(v['choices']))
    return ''.join(f'<p><b>{LETTERS[i]}</b><span>{e(c)}</span></p>' for i, c in enumerate(v['choices']))


def words_fit(v, media):
    if 'screen' in v and any(len(c) > 60 for c in v['choices']):
        return 'choices must be at most 60 characters to fit on the screen'
    return None


# Every run of a test, or every test in a run
def tests(v, media):
    failed = set(v['failed'])
    runs = dots.count(set(range(1, v['total'] + 1)) - failed, v['total'], rest='dot-ring')
    head = f'{len(failed)} of {num(v["total"])} {e(v["unit"])} failed' if failed else f'All {num(v["total"])} {e(v["unit"])} passed'
    return f'<p class="v-name">{e(v["name"])}</p>{runs}<p class="v-say"><b>{head}</b></p>'


def tests_fit(v, media):
    if len(set(v['failed'])) != len(v['failed']) or any(n > v['total'] for n in v['failed']):
        return 'failed must name different runs inside total'
    return None


# The same small menu opening at two speeds
def motion(v, media):
    slow, size = max(v['ms']), dots.worth(v['ms'], 30)
    out = ''
    for i, ms in enumerate(v['ms']):
        out += (f'<figure style="--ms:{ms}ms"><div class="v-menu" aria-hidden="true"><i class="v-key"></i><div><i></i><i></i><i></i></div></div>'
                f'<figcaption><b>{LETTERS[i]}</b> {ms / 1000:g} s{dots.count(dotted(ms, size), dotted(slow, size), 15, down=True)}</figcaption></figure>')
    return out + dot_is(f'{size / 1000:g} s', v['ms'], size) + '<button type="button" class="small" data-play>Play both</button>'


# Bars in groups, always from zero
def bars(v, media):
    values = [x for g in v['groups'] for x in g['values']]
    top = 100 if v['unit'] == '%' else max(values) or 1
    size = dots.worth([top] if v['unit'] == '%' else values)
    whole = dotted(top, size)
    out = ''
    for g in v['groups']:
        best = max(g['values'])
        rows = ''.join(f'<li{" class=best" if x == best else ""}><span>{e(name)}</span><span class="s{i}">{dots.count(dotted(x, size), whole, 50, down=True)}</span><b>{num(x)}{e(v["unit"])}</b></li>'
                       for i, (name, x) in enumerate(zip(v['series'], g['values'])))
        out += f'<section><p>{e(g["label"])}</p><ul>{rows}</ul></section>'
    long = any(len(num(x) + v['unit']) > 7 for x in values)
    return f'<div class="v-table{" v-long" if long else ""}">{out}</div>' + dot_is(num(size) + v['unit'], values, size)


def bars_fit(v, media):
    if any(len(g['values']) != len(v['series']) for g in v['groups']):
        return 'every group needs one value for each series'
    if v['unit'] == '%' and any(x > 100 for g in v['groups'] for x in g['values']):
        return 'a percentage cannot be over 100'
    return None


# Two or three doors, filled to how often each one wins
def doors(v, media):
    out = ''
    for i, d in enumerate(v['doors']):
        inside = (f'<div class="v-door open">{dots.thing("goat") if d.get("behind") == "goat" else ""}</div>' if 'share' not in d else
                  f'<div class="v-door"><b>{num(d["share"])}%</b>{dots.count(dots.stack(dotted(d["share"], 1)), 100, 10)}</div>')
        out += f'<figure>{inside}<figcaption><b>{e(d["label"])}</b><span>{e(d["note"])}</span></figcaption></figure>'
    return f'<div class="v-row">{out}</div><div><p class="v-say">{e(v["caption"])}</p>{dot_is("1%", [d.get("share", 0) for d in v["doors"]])}</div>'


def doors_fit(v, media):
    if any(('share' in d) == ('behind' in d) for d in v['doors']):
        return 'each door needs either share or behind'
    if sum(d.get('share', 0) for d in v['doors']) > 100:
        return 'shares cannot add up to more than 100'
    return None


# One number that matters beside the one it is compared with
def numbers(v, media):
    values = [v['first']['value'], v['second']['value']]
    size = dots.worth(values)
    long = any(len(num(x)) > (5 if 'object' in v else 8) for x in values)
    big = 'v-big v-long' if long else 'v-big'
    below = ' class="v-below"' if long or dotted(values[0], size) > 12 else ''  # no room beside an object
    return ''.join(f'<div{"" if i else below}><p><b class="{big}">{num(d["value"])}</b><span>{e(d["label"])}</span></p><span class="s{i}">{dots.count(dotted(d["value"], size), dotted(d["value"], size))}</span></div>'
                   for i, d in enumerate((v['first'], v['second']))) + dot_is(v.get('each', '1') if size == 1 else num(size), values, size)


# One line from zero, with up to three points named
def line(v, media):
    drawing, place = dots.slope(v['points'], [m['at'] - 1 for m in v['marks']])
    marks = ''
    for m in v['marks']:
        x, y = place(m['at'] - 1)
        side = 'left' if x < 25 else 'right' if x > 75 else 'mid'
        marks += f'<span class="v-dot {side}" style="left:{x:.2f}%;top:{y:.2f}%"><b>{e(m["label"])}</b></span>'
    return (f'<div class="v-plot">{drawing}{marks}</div><p class="v-ends"><span>{e(v["from"])}</span><span>{e(v["to"])}</span></p>')


def line_fit(v, media):
    return 'marks must point at a place in points' if any(m['at'] > len(v['points']) for m in v['marks']) else None


SHARE = number(0, 100)
COUNT = number(0, 10 ** 9)
DRAWN = {'object': dots.problem}  # one dotted object above the numbers or words
# name: (what it is for, rules, check across fields, draw, pictures it needs, kind in words, example)
TEMPLATES = {
    'pair': ('two pictures or clips side by side; put the two files in media', shape({'labels': many(2, 2, text(28))}), None, pair, 2, 'pictures',
             {'labels': ['Moon at the side', 'Moon below']}),
    'words': ('two or three wordings to choose from; for words on a payment screen add screen with amount, card and button, for example {"amount": "€24", "card": "•• 4242", "button": "Pay"}',
              shape({'choices': many(2, 3, text(110))}, {'screen': shape({'amount': text(5), 'card': text(9), 'button': text(9)}), **DRAWN}), words_fit, words, 0, 'wording',
              {'choices': ['Payment failed.', 'Your card said no.']}),
    'tests': ('every run of one test, or every test in one run; failed lists the numbers that failed',
              shape({'name': text(48), 'unit': text(12), 'total': number(1, 200, True), 'failed': many(0, 200, number(1, 200, True))}, DRAWN), tests_fit, tests, 0, 'test results',
              {'name': 'test_ids_are_unique', 'unit': 'runs', 'total': 100, 'failed': [8, 41]}),
    'motion': ('the same menu opening at two speeds, in milliseconds', shape({'ms': many(2, 2, number(80, 2000, True))}), None, motion, 0, 'motion', {'ms': [180, 600]}),
    'bars': ('bars in groups, from zero; one value for each series', shape({
        'unit': text(6), 'series': many(1, 3, text(14)), 'groups': many(1, 4, shape({'label': text(28), 'values': many(1, 3, COUNT)}))}, DRAWN), bars_fit, bars, 0, 'graphs',
        {'unit': '%', 'series': ['New', 'Old'], 'groups': [{'label': 'Phones', 'values': [93, 87]}]}),
    'doors': ('two or three doors, filled to how often each wins in percent; an open door has behind (goat or nothing) and no share', shape({
        'caption': text(48), 'doors': many(2, 3, shape({'label': text(12), 'note': text(14)}, {'share': SHARE, 'behind': one_of('goat', 'nothing')}))}), doors_fit, doors, 0, 'odds',
        {'caption': 'Wins in 100 games', 'doors': [{'label': 'Door 1', 'note': 'your pick', 'share': 33}, {'label': 'Door 2', 'note': 'still shut', 'share': 67}]}),
    'numbers': ('two counts of the same thing, one dot for each; each says what one dot is, for example "one line"', shape({
        'first': shape({'value': COUNT, 'label': text(40)}), 'second': shape({'value': COUNT, 'label': text(40)})}, {'each': text(20), **DRAWN}), None, numbers, 0, 'numbers',
        {'first': {'value': 1, 'label': 'line you asked for'}, 'second': {'value': 61, 'label': 'lines I tidied as well'}}),
    'line': ('one line from zero; marks name up to three points by position, counted from 1', shape({
        'points': many(2, 400, COUNT), 'from': text(20), 'to': text(20), 'marks': many(0, 3, shape({'at': number(1, 400, True), 'label': text(16)}))}, DRAWN), line_fit, line, 0, 'graphs',
        {'points': [27, 82, 41], 'from': 'step 0', 'to': 'step 2', 'marks': [{'at': 2, 'label': '82'}]}),
}


def styled(value):
    """The first styling name inside a value, at any depth."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if re.sub('[^a-z]', '', str(key).lower()) in STYLING:
                return str(key)
            found = styled(inner)
            if found:
                return found
    if isinstance(value, list):
        return next(filter(None, map(styled, value)), None)
    return None


def errors(card):
    own = next((str(k) for k in card if re.sub('[^a-z]', '', str(k).lower()) in LOOK), None) or styled(card.get('visual'))
    if own:
        return [f'A card cannot bring its own styling ({own}). Pick a template and send only words and numbers.']
    if 'visual' not in card:
        return []
    visual = card['visual']
    name = visual.get('template') if isinstance(visual, dict) else None
    if not isinstance(name, str) or name not in TEMPLATES:
        return ['Unknown template. Use ' + ', '.join(TEMPLATES) + ', or leave visual out.']
    _, rule, fit, _, files, _, _ = TEMPLATES[name]
    data = {k: v for k, v in visual.items() if k != 'template'}
    media = card.get('media') if isinstance(card.get('media'), list) else []
    problem = rule(data) or (fit(data, media) if fit else None)
    if not problem and len(media) != files:
        problem = f'needs {files} files in media' if files else 'draws its own picture, so media must be empty'
    return [f'Template {name}: {problem}.'] if problem else []


def draw(card):
    """The card's picture as HTML. The card must have passed `errors`."""
    visual = card['visual']
    name = visual['template']
    look = f'v v-{name}' + (' v-screens' if 'screen' in visual else '')
    thing = dots.thing(visual['object']) if 'object' in visual else ''
    return f'<div class="{look}">{thing}{TEMPLATES[name][3](visual, card["media"])}</div>'


def kind(card):
    """What sort of card this is, in the words the finished page uses."""
    visual = card.get('visual')
    if isinstance(visual, dict) and visual.get('template') in TEMPLATES:
        return TEMPLATES[visual['template']][5]
    media = card.get('media') or []
    return 'words only' if not media else 'clips' if all(str(m).lower().endswith(MOVIES) for m in media) else 'pictures'


def guide():
    """One line for each template, for the agent that writes cards."""
    import json
    return '\n'.join(f'- {json.dumps(dict(template=name, **t[6]), ensure_ascii=False)}: {t[0]}.' for name, t in TEMPLATES.items()) + (
        '\nwords, tests, bars, numbers and line also take one dotted object, only when it shows what the card is about: "object": '
        + ', '.join(f'"{o}"' for o in dots.OBJECTS) + '. Or draw your own: 6 to 24 rows of 6 to 24 characters, 0 (light) to 9 (black), a to j the same in blue, a point for empty.')


if __name__ == '__main__':
    print(guide())
