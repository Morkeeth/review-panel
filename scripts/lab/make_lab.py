"""Compute the facts behind the eight practice cards and write the cards.

python3 scripts/lab/make_lab.py          writes the eight cards in examples/lab again
python3 scripts/lab/make_lab.py --check  computes every number again and compares it with the cards
python3 scripts/lab/make_lab.py --photo FILE   crops the two pictures again. Needs Pillow and NASA's photo, see examples/MEDIA-CREDITS.md

Everything drawn on a card comes from card_templates.py. This file only supplies words and numbers.
"""
import ast
import difflib
import hashlib
import json
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
import card_gate  # noqa: E402

LAB = REPO / 'examples/lab'
PHOTO = '3263385f29f5f511a4b9cb081d9fbf73e4dbf708ca2d99c823247b675e223ae9'
CARDS = []


def card(slug, title, what, why, question, options, visual, evidence, recommendation, media=()):
    CARDS.append(dict(id=f'lab-{len(CARDS) + 1}-{slug}', title=title, what=what, why=why, question=question, options=options, visual=visual,
                      media=list(media), evidence=evidence, recommendation=recommendation, project='The lab', created='2026-12-23', lane='lab'))


# A test that makes 100 ids of four hex digits and expects them all to be different. The same code, run 100 times.
def ids_are_unique(seed, digits=4):
    rng = random.Random(seed)
    ids = [f'{rng.randrange(16 ** digits):0{digits}x}' for _ in range(100)]
    return len(set(ids)) == len(ids)


def equal_ids(digits):
    """The exact chance that at least two of 100 ids are equal."""
    apart = 1.0
    for i in range(100):
        apart *= 1 - i / 16 ** digits
    return 1 - apart


# One asked fix, then the tidying nobody asked for: the same file written again from its syntax tree.
def changed(before, after):
    return sum(line.startswith('+ ') for line in difflib.ndiff(before.splitlines(), after.splitlines()))


def pull_request():
    before = (HERE / 'basket_before.py').read_text()
    fixed = before.replace('subtotal(lines)>FREE', 'subtotal(lines)>=FREE')
    tidy = ast.unparse(ast.parse(fixed))
    return changed(before, fixed), changed(fixed, tidy)


def monty(games=10000, seed=1968):
    rng, stay = random.Random(seed), 0
    for _ in range(games):
        car, pick = rng.randrange(3), rng.randrange(3)
        opened = rng.choice([d for d in range(3) if d not in (car, pick)])
        other = next(d for d in range(3) if d not in (pick, opened))
        assert car in (pick, other)
        stay += car == pick
    return stay, games - stay


def collatz(n):
    path = [n]
    while n != 1:
        n = 3 * n + 1 if n % 2 else n // 2
        path.append(n)
    return path


def all_land_on_one(limit):
    for start in range(2, limit + 1):
        n = start
        while n >= start:  # below the start, an earlier number has already landed
            n = 3 * n + 1 if n % 2 else n // 2
    return True


def build():
    card('earthrise', 'Which way is up?',
         'An astronaut took this from Moon orbit in 1968. A is how it was taken, B is how the world knows it. One becomes the cover.',
         'The one you pick goes on the cover. A is the record, B is the picture people recognise.',
         'Which one goes on the cover?', ['A, as taken', 'B, as known'], {'template': 'pair', 'labels': ['As taken', 'As known']},
         ['Photo: NASA, Bill Anders, Apollo 8, AS08-14-2383. images.nasa.gov/details/as08-14-2383',
          'NASA shows the original orientation, with the Moon on the right, at nasa.gov/image-article/december-29-1968. A is B turned a quarter. Both are cropped.'],
         'B, as known. People read it at a glance.', ['media/lab/earthrise-as-taken.jpg', 'media/lab/earthrise-as-known.jpg'])

    card('card-said-no', 'The card was refused',
         'Somebody tries to pay and the bank says no. They are worried, and these are the only words they see.',
         'The words you pick are what everybody with a refused card will read.',
         'Which words do we show?', ['A, plain', 'B, playful', 'C, helpful'],
         {'template': 'words', 'choices': ['Payment failed.', 'Your card said no. It happens to the best of us.', 'Nothing was charged. Try again or use another card.'],
          'screen': {'amount': '€24', 'card': '•• 4242', 'button': 'Pay'}, 'object': 'bank card'},
         ['Three drafts written for this card. The shop, the price and the card number are invented.'], 'C, helpful. It answers the first worry.')

    failed = [seed + 1 for seed in range(100) if not ids_are_unique(seed)]
    assert equal_ids(8) < 2e-6
    card('red-sometimes', 'Red, but only sometimes',
         f'Same test, same code, 100 runs, {len(failed)} red. It makes 100 short ids, and now and then two of them are equal.',
         'Another run would probably turn it green. The equal ids would still be there.',
         'How do I get it green?', ['Longer ids', 'Run it again', 'Skip the test'],
         {'template': 'tests', 'name': 'test_ids_are_unique', 'unit': 'runs', 'total': 100, 'failed': failed},
         [f'Real runs, seeds 0 to 99, in scripts/lab/make_lab.py. With four characters the chance of a red run is {equal_ids(4) * 100:.1f}%.',
          'With eight characters it is about 1 in a million.'], 'Longer ids. The test found a real fault.')

    ms, opens = [180, 600], 50
    card('menu-speed', 'How fast is a menu?',
         f'The same menu at two speeds. Open it {opens} times a day and B makes you wait {opens * (ms[1] - ms[0]) / 1000:.0f} seconds longer.',
         'Everybody who opens the menu gets the speed you pick, every time.',
         'Which speed do we keep?', ['A, quick', 'B, calm'], {'template': 'motion', 'ms': ms},
         [f'{opens} openings × {(ms[1] - ms[0]) / 1000:.2f} s. The page plays both at exactly these speeds.'], 'A, quick. You stop noticing it, and that is good.')

    groups = {'Small stones': ((81, 87), (234, 270)), 'Large stones': ((192, 263), (55, 80))}
    everyone = tuple(tuple(sum(g[i][k] for g in groups.values()) for k in (0, 1)) for i in (0, 1))
    assert everyone == ((273, 350), (289, 350))  # the totals printed in the study
    rate = lambda pair: round(100 * pair[0] / pair[1])
    card('kidney-stones', 'The loser wins twice',
         'Two real treatments for kidney stones, and how often they worked. B wins in total. Split by size, A wins both times.',
         'Doctors gave A the harder cases, and that drags its total down.',
         'Which would you choose?', ['Treatment A', 'Treatment B'],
         {'template': 'bars', 'unit': '%', 'series': ['A', 'B'], 'groups': [{'label': label, 'values': [rate(a), rate(b)]} for label, (a, b) in [('Everyone', everyone), *groups.items()]]},
         ['Charig and others, BMJ 1986, volume 292, page 879. A is open surgery (273 of 350), B is keyhole surgery (289 of 350).',
          'Small stones: A 81 of 87, B 234 of 270. Large stones: A 192 of 263, B 55 of 80. The split by size is quoted from later articles about the study. Both groups add up to its totals.',
          'A lesson in reading totals from 1986. It is not medical advice.'], 'Treatment A. It wins for your stone, whatever its size.')

    stay, switch = monty()
    card('monty-hall', 'Stay or switch?',
         f'One door hides a car. You picked door 1, and the host, who knows where the car is, showed you a goat. I played it {stay + switch:,} times.',
         'You get one try, and your gut probably says it makes no difference.',
         'Which door do you open?', ['Stay with 1', 'Switch to 2'],
         {'template': 'doors', 'caption': f'How often the car was there, in {stay + switch:,} games', 'doors': [
             {'label': 'Door 1', 'note': 'your pick', 'share': round(100 * stay / (stay + switch))}, {'label': 'Door 2', 'note': 'still shut', 'share': round(100 * switch / (stay + switch))},
             {'label': 'Door 3', 'note': 'opened', 'behind': 'goat'}]},
         [f'{stay + switch:,} simulated games in scripts/lab/make_lab.py. Staying won {stay:,}, switching won {switch:,}.',
          'The host always opens a door with a goat that you did not pick.'], 'Switch to 2. It wins twice as often.')

    asked, tidied = pull_request()
    card('one-line', 'I may have tidied up',
         'You asked me to fix free delivery at exactly 50 euros. It’s fixed. I also tidied the rest of the file, and somebody has to read all of it.',
         'The fix alone is one line to read. With the tidying in it, a mistake is easier to miss.',
         'What do I send for review?', ['Only the fix', 'All of it', 'Two pull requests'],
         {'template': 'numbers', 'first': {'value': asked, 'label': 'line you asked for'}, 'second': {'value': tidied, 'label': 'lines you did not'}, 'each': 'one line', 'object': 'broom'},
         ['A real change to scripts/lab/basket_before.py, an invented shop. make_lab.py makes the change and counts the lines.'],
         'Only the fix. The tidying can wait for a quiet day.')

    limit = 100000
    assert all_land_on_one(limit)
    path = collatz(27)
    peak = path.index(max(path)) + 1
    card('always-one', 'It always lands on 1',
         f'Halve an even number. Triple an odd one and add 1. Repeat. Every start up to {limit:,} ends at 1. This is 27 on its way.',
         'If I write “always”, one number that never lands makes us wrong in public.',
         'May I write “always”?', ['Yes, always', 'Only so far'],
         {'template': 'line', 'points': path, 'from': 'start', 'to': f'{len(path) - 1} steps',
          'marks': [{'at': 1, 'label': '27'}, {'at': peak, 'label': f'{max(path):,}'}, {'at': len(path), 'label': '1'}]},
         [f'Every start from 1 to {limit:,} computed in scripts/lab/make_lab.py. 27 needs {len(path) - 1} steps.',
          'Nobody has proved it for every number. It is called the Collatz conjecture.'], 'Only so far. Many examples are not a proof.')
    return CARDS


def pictures(source):
    from PIL import Image
    if hashlib.sha256(source.read_bytes()).hexdigest() != PHOTO:
        raise SystemExit('This is not the file named in examples/MEDIA-CREDITS.md.')
    (LAB / 'media').mkdir(parents=True, exist_ok=True)
    photo = Image.open(source).convert('RGB').crop((240, 240, 1920, 1920)).resize((960, 960), Image.LANCZOS)
    photo.save(LAB / 'media/earthrise-as-known.jpg', quality=88, optimize=True)
    photo.rotate(90).save(LAB / 'media/earthrise-as-taken.jpg', quality=88, optimize=True)


if __name__ == '__main__':
    if '--photo' in sys.argv[1:]:
        raise SystemExit(pictures(Path(sys.argv[-1])))
    cards = build()
    for c in cards:
        card_gate.assert_card(c)
    files = {c['id'] + '.json': json.dumps(c, ensure_ascii=False, indent=2) + '\n' for c in cards}
    if '--check' in sys.argv[1:]:
        found = {p.name: p.read_text() for p in (LAB / 'queue').glob('*.json')}
        raise SystemExit(0 if found == files else 'The cards differ from a fresh computation.')
    (LAB / 'queue').mkdir(parents=True, exist_ok=True)
    for old in (LAB / 'queue').glob('*.json'):
        old.unlink()
    for name, body in files.items():
        (LAB / 'queue' / name).write_text(body)
    for c in cards:
        print(c['id'], '|', c['what'])
