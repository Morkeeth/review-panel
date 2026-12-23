"""The dot drawing kit: every chart and object on a card is made of dots.

  one dot is one thing    count(done, total)   blue is what is counted, pale grey is the rest
  an object               thing('goat')        shaded with a 4 by 4 dot pattern
  a line                  slope(points)        one column for each step, dotted down to zero

The functions return SVG without colours. The colours are in review-presentation.css, for light and dark.
Standard library only. The same input always gives the same dots.

  python3 dots.py             names the objects
  python3 dots.py goat        prints one in the terminal
  python3 dots.py card.json   prints the object of your own card
"""
import json
import math
from pathlib import Path
import sys

# The order in which the 16 cells of a 4 by 4 tile fill up (ordered dither, Bayer).
TILE = [(v + .5) / 16 for v in (0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5)]
MANY = 100  # above this many dots, one dot stands for more than one


def on(dark, x, y):
    return dark > TILE[y % 4 * 4 + x % 4]


def svg(width, height, paths, kind, size=''):
    marks = ''.join(f'<path class="{name}" d="{d}"/>' for name, d in paths if d)
    return f'<svg class="{kind}" viewBox="0 0 {width} {height}"{size} aria-hidden="true">{marks}</svg>'


def worth(values, dots=MANY):
    """What one dot stands for, so that the biggest value needs at most `dots` dots: 1, 2, 5, 10, 20, 50 ...
    It goes below 1 only when the values are not whole."""
    most = max(values)
    size = 1 if not most or all(v == int(v) for v in values) else 10 ** max(-9, math.floor(math.log10(max(most, 1e-9) / dots)))
    while True:
        for step in (1, 2, 5):
            if most <= dots * size * step:
                return size * step
        size *= 10


def count(done, total, across=20, rest='dot-off', down=False):
    """`total` round dots in rows. The first `done` are counted; `done` may also be a set of places, from 1.
    `rest` is dot-off, pale and full, or dot-ring, an open ring for what failed. `down` fills column by
    column, so that a few long rows read as one bar."""
    marked = done if isinstance(done, (set, frozenset)) else range(1, done + 1)
    rows = max(1, -(-total // across))
    full = other = ''
    for i in range(total):
        x, y = (i // rows + .5, i % rows + .5) if down else (i % across + .5, i // across + .5)
        if i + 1 in marked:
            full += f'M{x} {y}h.01'
        else:
            other += f'M{x - .3:g} {y}a.3 .3 0 1 0 .6 0a.3 .3 0 1 0-.6 0' if rest == 'dot-ring' else f'M{x} {y}h.01'
    return svg(across, rows, [(rest, other), ('dot-on', full)], 'dots')


def stack(done, across=10, rows=10):
    """The places to mark when dots fill a box from the bottom up."""
    return {(rows - 1 - i // across) * across + i % across + 1 for i in range(done)}


def cells(width, height, paint, kind='object'):
    """Shade a picture. `paint(x, y)` gives None outside it, or (how dark from 0 to 1, is it blue)."""
    paths = {False: '', True: ''}
    for y in range(height):
        start = None
        for x in range(width + 1):
            got = paint(x, y) if x < width else None
            mark = None if got is None else (got[1] if on(got[0], x, y) else None)
            if start is not None and mark is not start[1]:
                paths[start[1]] += f'M{start[0]} {y}h{x - start[0]}v1h-{x - start[0]}z'
                start = None
            if start is None and mark is not None:
                start = (x, mark)
    return svg(width, height, [('ink', paths[False]), ('blue', paths[True])], kind, ' shape-rendering="crispEdges"')


# Objects. Light falls from the top left, one part is blue.
def ball(x, y, cx, cy, rx, ry):
    """How deep a point is in the shade of an ellipse, or None outside it."""
    u, v = (x + .5 - cx) / rx, (y + .5 - cy) / ry
    return None if u * u + v * v > 1 else min(1, max(.08, .5 + .3 * u + .48 * v))


def bar(x, y, ax, ay, bx, by, wide):
    """The same for a thick line from a to b."""
    dx, dy = bx - ax, by - ay
    t = min(1, max(0, ((x + .5 - ax) * dx + (y + .5 - ay) * dy) / (dx * dx + dy * dy)))
    u, v = x + .5 - ax - t * dx, y + .5 - ay - t * dy
    return None if math.hypot(u, v) > wide else min(1, max(.1, .6 + .3 * (u + v) / wide))


def goat(x, y):
    if math.hypot(x - 10.5, y - 14.5) < 1.2:
        return 1, False
    if 13 <= x <= 16 and 21 <= y <= 24:  # the bell
        return .9, True
    for horn in ((13, 10, 17, 4), (17, 4, 22, 5), (22, 5, 24, 9)):
        if bar(x, y, *horn, 1.5) is not None:
            return .75, False
    for part in (ball(x, y, 9.5, 15.5, 7, 4.8), bar(x, y, 13, 15, 20, 25, 4), ball(x, y, 28, 27, 14.5, 8.2)):
        if part is not None:
            return part * .8, False
    for a, b, dark in ((18, 17, .45), (23, 24, .85), (34, 35, .45), (38, 40, .85)):
        if y >= 29 and bar(x, y, a, 30, b, 44, 1.8) is not None:
            return 1 if y > 42 else dark, False
    for a, b, c, d, wide in ((6, 19, 7, 25, 1.4), (41, 22, 45, 18, 1.6), (16, 12, 21, 14, 1.4)):  # beard, tail, ear
        if bar(x, y, a, b, c, d, wide) is not None:
            return .6, False
    return None


def bank(x, y):
    """A payment card, 44 by 28."""
    u, v = max(3 - x, x - 40, 0), max(3 - y, y - 24, 0)
    if math.hypot(u, v) > 3.3:
        return None
    if 5 <= y <= 9:
        return 1, False
    if 5 <= x <= 12 and 13 <= y <= 18:
        return (.35 if x in (8, 9) or y == 15 else .95), True
    if y in (22, 23) and x > 4 and x < 34 and x % 8 < 6:
        return 1, False
    return .14 + .4 * (x / 44 + y / 28) / 2, False


def broom(x, y):
    if 29 <= y <= 45:
        wide = 6 + (y - 29) * .75
        middle = 17 - (y - 29) * .22
        if abs(x + .5 - middle) <= wide:
            if y <= 32:
                return 1, True
            return min(1, .3 + .3 * (x + .5 - middle) / wide + (.4 if (x * 3 + y // 5) % 5 == 0 else 0) + (y - 33) * .015), False
        return None
    part = bar(x, y, 17.5, 29, 32, 2, 1.7)
    return None if part is None else (part, False)


def clock(x, y):
    r = math.hypot(x + .5 - 24, y + .5 - 24)
    if r > 21:
        return None
    if r > 17.5:
        return ball(x, y, 24, 24, 21, 21) * .6 + .4, False
    if bar(x, y, 24, 24, 24, 12, 1.4) is not None or bar(x, y, 24, 24, 33, 28, 1.4) is not None:
        return 1, True
    return (1 if r > 14 and min(abs(x + .5 - 24), abs(y + .5 - 24)) < 1.1 else .1), False


def coin(x, y):
    face, edge = ball(x, y, 24, 20, 19, 14), ball(x, y, 24, 27, 19, 14)
    if face is None:
        return None if edge is None else ((.95 if x % 3 else .5), False)
    inner = ball(x, y, 24, 20, 14, 10)
    return (.7, False) if inner is None else (.25 + inner * .6, True)


def page(x, y):
    if not (9 <= x <= 38 and 3 <= y <= 44) or x - 28 > y - 3:
        return None
    if x >= 28 and y <= 13:
        return .55, False
    if x in (9, 38) or y in (3, 44) or x - 28 >= y - 4:
        return 1, False
    if y >= 18 and y % 6 < 2 and 14 <= x <= (33 if y < 36 else 25):
        return 1, y < 24
    return .1 + .25 * (x + y) / 90, False


OBJECTS = {'goat': (48, 48, goat), 'bank card': (44, 28, bank), 'broom': (48, 48, broom), 'clock': (48, 48, clock), 'coin': (48, 48, coin), 'page': (48, 48, page)}
SHADES = '0123456789'
BLUES = 'abcdefghij'


def drawn(rows):
    """An object of your own. Every character is a shade: 0 (light) to 9 (black), a to j the same in blue, a point is empty."""
    def paint(x, y):
        c = rows[y // 2][x // 2]
        return None if c == '.' else ((SHADES if c in SHADES else BLUES).index(c) / 9, c in BLUES)
    return len(rows[0]) * 2, len(rows) * 2, paint


def problem(value):
    if isinstance(value, str):
        return None if value in OBJECTS else 'must be ' + ', '.join(OBJECTS) + ', or your own rows'
    if not isinstance(value, list) or not 6 <= len(value) <= 24 or not all(isinstance(r, str) for r in value):
        return 'needs 6 to 24 rows of text'
    if not 6 <= len(value[0]) <= 24 or len({len(r) for r in value}) != 1:
        return 'needs rows of one length, 6 to 24 characters'
    if not set(''.join(value)) <= set(SHADES + BLUES + '.'):
        return 'takes only 0 to 9, a to j and points'
    return None if set(''.join(value)) - set('.0') else 'is empty'


def thing(value):
    return cells(*(OBJECTS[value] if isinstance(value, str) else drawn(value)))


def slope(points, named=()):
    """Columns of dots from zero to every point, darkest at the top. Returns the SVG and where point i ends, in percent.
    With more points than columns, a column shows its named point, the highest or lowest of all,
    or else the one that differs most from those around it."""
    n, top = len(points), max(points) * 1.08 or 1
    each = max(1, 111 // (n - 1))  # columns from one point to the next, so that every point has a column
    wide = min((n - 1) * each + 1, 120)
    tall = wide // 2
    if n <= wide:
        column = [i * each for i in range(n)]
        high = [points[c // each] + (points[min(c // each + 1, n - 1)] - points[c // each]) * (c % each) / each for c in range(wide)]
    else:
        column, high = [i * wide // n for i in range(n)], []
        first = [*named, points.index(max(points)), points.index(min(points))]
        for c in range(wide):
            here = [i for i in range(n) if column[i] == c]
            around = sorted(points[max(0, here[0] - 3):here[-1] + 4])
            usual = around[len(around) // 2]
            high.append(points[next((i for i in first if i in here), max(here, key=lambda i: abs(points[i] - usual)))])
    level = [round(h / top * tall) for h in high]

    def paint(x, y):
        deep = y - (tall - level[x])
        if deep < 0:
            return None
        beside = tall - max(level[max(0, x - 1)], level[min(wide - 1, x + 1)])
        return (1 if deep < 2 or y < beside else max(.16, .8 - 1.1 * deep / tall)), True
    return cells(wide, tall, paint, 'slope'), lambda i: ((column[i] + .5) / wide * 100, 100 - 100 * points[i] / top)


if __name__ == '__main__':
    name = ' '.join(sys.argv[1:])
    if not name:
        raise SystemExit('Objects: ' + ', '.join(OBJECTS) + '.')
    value = json.loads(Path(name).read_text()).get('visual', {}).get('object') if name.endswith('.json') else name
    if value is None:
        raise SystemExit('This card has no object.')
    if problem(value):
        raise SystemExit('object ' + problem(value))
    w, h, paint = OBJECTS[value] if isinstance(value, str) else drawn(value)
    for y in range(h):
        got = [paint(x, y) for x in range(w)]
        print(''.join('  ' if g is None or not on(g[0], x, y) else '\033[34m██\033[0m' if g[1] else '██' for x, g in enumerate(got)).rstrip())
