"""The fixed drawings: same input gives the same picture, and a card cannot bring its own look."""
import copy
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
import card_gate  # noqa: E402
import card_templates  # noqa: E402
import dots  # noqa: E402
import panel_card_publish  # noqa: E402
import server  # noqa: E402

BASE = {'id': 'pear-card', 'title': 'Pears', 'project': 'Garden', 'created': '2026-12-23', 'lane': 'signs', 'what': 'Two rows of pears were counted this week in the garden.',
        'why': 'The answer decides which row gets water.', 'question': 'Which row gets water?', 'options': ['Row one', 'Row two'], 'media': [],
        'evidence': ['Invented for this test.'], 'recommendation': 'Row one'}


def card(name, **change):
    files = card_templates.TEMPLATES[name][4]
    data = copy.deepcopy(card_templates.TEMPLATES[name][6])
    return dict(BASE, media=['media/a b.png', 'media/c.mp4'][:files], visual=dict(data, template=name, **change))


class TemplateTest(unittest.TestCase):
    def test_every_example_passes_and_draws_the_same_twice(self):
        for name in card_templates.TEMPLATES:
            one = card(name)
            self.assertEqual(card_gate.errors(one), [], name)
            reordered = json.loads(json.dumps(one, sort_keys=True))
            self.assertEqual(card_templates.draw(one), card_templates.draw(reordered), name)

    def test_the_same_picture_in_another_process(self):
        code = 'import json,sys,hashlib,card_templates as t;print(hashlib.sha256("".join(t.draw(c) for c in json.load(sys.stdin)).encode()).hexdigest())'
        cards = [json.loads(p.read_text()) for p in sorted((APP / 'examples/lab/queue').glob('*.json'))]
        here = hashlib.sha256(''.join(map(card_templates.draw, cards)).encode()).hexdigest()
        for seed in ('1', '2'):
            out = subprocess.run([sys.executable, '-c', code], cwd=APP, input=json.dumps(cards), env={'PYTHONHASHSEED': seed}, capture_output=True, text=True, check=True)
            self.assertEqual(out.stdout.strip(), here)

    def test_there_is_one_dot_for_each_thing(self):
        marks = lambda html, kind: sum(d.count('M') for d in re.findall(rf'class="{kind}" d="([^"]*)"', html))
        drawn = card_templates.draw(card('numbers', first={'value': 3, 'label': 'a'}, second={'value': 100, 'label': 'b'}, each='one line'))
        self.assertEqual(marks(drawn, 'dot-on'), 103)
        self.assertIn('One dot is one line.', drawn)
        many = card_templates.draw(card('numbers', first={'value': 1, 'label': 'a'}, second={'value': 4100, 'label': 'b'}, each='one line'))
        self.assertEqual(marks(many, 'dot-on'), 1 + 82)
        self.assertIn('One dot is about 50.', many)
        runs = card_templates.draw(card('tests'))
        self.assertEqual((marks(runs, 'dot-on'), marks(runs, 'dot-ring')), (98, 2))
        shares = card_templates.draw(card('bars'))
        self.assertEqual((marks(shares, 'dot-on'), marks(shares, 'dot-off')), (93 + 87, 7 + 13))
        nothing = card_templates.draw(card('bars', unit='x', groups=[{'label': 'a', 'values': [0, 0]}]))
        self.assertEqual(marks(nothing, 'dot-on'), 0)

    def test_small_and_uneven_values_stay_honest(self):
        marks = lambda html: [d.count('M') for d in re.findall(r'class="dot-on" d="([^"]*)"', html)]
        parts = card_templates.draw(card('bars', unit=' s', groups=[{'label': 'a', 'values': [.12, .34]}]))
        self.assertEqual(marks(parts), [24, 68])
        self.assertIn('One dot is 0.005 s.', parts)
        self.assertIn('One dot is about 1%.', card_templates.draw(card('bars', groups=[{'label': 'a', 'values': [99.6, 100]}])))
        self.assertIn('12,345.678', card_templates.draw(card('numbers', first={'value': 12345.678, 'label': 'a'})))
        below = lambda n: 'v-below' in card_templates.draw(card('numbers', first={'value': n, 'label': 'a'}, object='broom'))
        self.assertEqual((below(12), below(13), below(45000)), (False, True, True))
        self.assertIn('One dot is', card_templates.draw(card('numbers', first={'value': 5e-324, 'label': 'a'}, second={'value': 0, 'label': 'b'})))

    def test_a_line_keeps_every_peak_and_dip(self):
        flat = [100] * 400
        dip = flat[:200] + [0] + flat[201:]
        self.assertNotEqual(dots.slope(flat)[0], dots.slope(dip)[0])
        rough = dip[:]
        rough[201] = 150
        top = lambda svg: min(int(y) for y in re.findall(r'M\d+ (\d+)h', svg))
        self.assertEqual(top(dots.slope(rough)[0]), top(dots.slope([150] * 400)[0]))
        for n in (2, 3, 40, 55, 56, 57, 112, 120, 121, 250, 400):
            for i in {0, 1, n // 2, n - 1}:
                points = [0] * n
                points[i] = 100
                drawing, place = dots.slope(points)
                wide, tall = map(int, re.search(r'viewBox="0 0 (\d+) (\d+)"', drawing).groups())
                top = min(int(y) for y in re.findall(r'M\d+ (\d+)h', drawing))
                self.assertLess(abs(100 * top / tall - place(i)[1]), 2, (n, i))

    def test_a_line_ends_where_its_numbers_say(self):
        for points in ([0, 0], [27, 82, 41], list(range(400))):
            drawing, place = dots.slope(points)
            ends = [place(i) for i in range(len(points))]
            self.assertEqual(max(ends, key=lambda p: -p[1])[1], min(p[1] for p in ends))
            self.assertTrue(all(0 <= x <= 100 and 0 <= y <= 100 for x, y in ends), points[:3])

    def test_objects_come_by_name_or_as_rows(self):
        own = json.loads((APP / 'examples/own-drawing.json').read_text())
        self.assertEqual(card_gate.errors(own), [])
        self.assertIn('class="object"', card_templates.draw(own))
        for name in dots.OBJECTS:
            self.assertEqual(card_gate.errors(card('numbers', object=name)), [], name)
            self.assertRegex(card_templates.draw(card('numbers', object=name)), 'class="ink" d="M.*class="blue" d="M', name)
        for wrong in ('dragon', [], ['0' * 8] * 5, ['0' * 8] * 5 + ['0' * 7], ['.' * 8] * 8, ['<b>00000'] * 8, [1] * 8, {'svg': 'x'}, None):
            self.assertTrue(card_gate.errors(card('numbers', object=wrong)), wrong)
        self.assertTrue(card_gate.errors(card('motion', object='clock')))

    def test_own_styling_is_refused_everywhere(self):
        for key in ('style', 'css', 'colour', 'color', 'font-size', 'class', 'html', 'svg', 'drawing', 'Font'):
            self.assertTrue(card_gate.errors(dict(BASE, **{key: 'red'})), key)
            self.assertTrue(card_gate.errors(card('bars', **{key: 'red'})), key)
        self.assertEqual(card_gate.errors(dict(BASE, background='The garden is new.')), [])  # words, not a look
        self.assertTrue(card_gate.errors(card('bars', background='red')))
        deep = card('bars')
        deep['visual']['groups'][0]['color'] = '#f00'
        self.assertIn('styling', card_gate.errors(deep)[0])

    def test_unknown_templates_and_fields_are_refused(self):
        for visual in ({'template': 'pie'}, {}, None, 'bars', {'template': ['bars']}, {'template': 'words', 'choices': ['a', 'b'], 'size': 3}):
            self.assertTrue(card_gate.errors(dict(BASE, visual=visual)), visual)

    def test_values_that_break_or_mislead_are_refused(self):
        bad = [('words', {'choices': ['one']}), ('words', {'choices': ['x' * 111, 'b']}), ('motion', {'ms': [10, 600]}), ('motion', {'ms': [180, True]}),
               ('tests', {'failed': [101]}), ('tests', {'failed': [3, 3]}), ('line', {'points': [1, float('nan')]}), ('line', {'points': [1, -4]}),
               ('line', {'marks': [{'at': 9, 'label': 'far'}]}), ('doors', {'doors': [{'label': 'a', 'note': 'b', 'share': 80}, {'label': 'c', 'note': 'd', 'share': 30}]}),
               ('bars', {'groups': [{'label': 'Phones', 'values': [101, 3]}]}), ('bars', {'groups': [{'label': 'Phones', 'values': [3]}]}),
               ('numbers', {'first': {'value': '1', 'label': 'a'}})]
        for name, change in bad:
            self.assertTrue(card_gate.errors(card(name) | {'visual': {**card(name)['visual'], **change}}), (name, change))
        self.assertTrue(card_gate.errors(dict(card('bars'), media=['media/a.png'])))
        self.assertTrue(card_gate.errors(dict(card('pair'), media=[])))

    def test_words_are_escaped(self):
        one = card('words')
        one['visual']['choices'] = ['<img src=x onerror=alert(1)>', '"><script>']
        self.assertEqual(card_gate.errors(one), [])
        self.assertNotRegex(card_templates.draw(one), r'<(img|script)')

    def test_drawings_carry_positions_and_times_but_no_look(self):
        for name in card_templates.TEMPLATES:
            for style in re.findall(r'style="([^"]*)"', card_templates.draw(card(name))):
                self.assertRegex(style, r'^(width:[\d.]+%|height:[\d.]+%|left:[\d.]+%;top:[\d.]+%|--ms:\d+ms)$')

    def test_one_scale_in_the_stylesheet(self):
        css = (APP / 'review-presentation.css').read_text().split('/* The card templates.')[1]
        self.assertEqual(re.findall(r'#[0-9a-f]{3,8}\b', css.replace('#0000', '').replace('#000;', '')), [])
        self.assertEqual({s for s in re.findall(r'font-size:([^;}]+)', css)}, {'var(--meta)', 'var(--title)', 'var(--number)'})
        self.assertEqual(set(re.findall(r'cubic-bezier|ease-in|linear(?!-)', css)), set())
        spaces = {n for v in re.findall(r'(?:gap|padding|margin(?:-\w+)?):([^;}]+)', css) for n in re.findall(r'(\d+)px', v)}
        self.assertLessEqual(spaces, {'4', '8', '16', '24', '32'})

    def test_words_can_sit_on_a_payment_screen(self):
        screen = {'amount': '€24', 'card': '•• 4242', 'button': 'Pay'}
        one = card('words', choices=['Payment <failed>.', 'No.'], screen=screen)
        self.assertEqual(card_templates.errors(one), [])
        self.assertEqual(card_templates.draw(one).count('€24'), 2)
        self.assertIn('Payment &lt;failed&gt;.', card_templates.draw(one))
        for change in ({'choices': ['x' * 61, 'b'], 'screen': screen}, {'screen': {'amount': '€24'}}, {'screen': dict(screen, logo='x')}, {'screen': dict(screen, amount='x' * 8)}):
            self.assertTrue(card_templates.errors(card('words', **change)), change)

    def test_schema_and_gate_know_the_same_templates(self):
        kinds = json.loads((APP / 'card.schema.json').read_text())['properties']['visual']['oneOf']
        self.assertEqual({k['properties']['template']['const']: set(k['required']) - {'template'} for k in kinds},
                         {n: set(t[6]) for n, t in card_templates.TEMPLATES.items()})
        for kind in kinds:
            name = kind['properties']['template']['const']
            takes = 'object' in kind['properties']
            self.assertEqual(card_templates.errors(card(name, object='coin')) == [], takes, name)
            if takes:
                self.assertEqual(kind['properties']['object']['oneOf'][0]['enum'], list(dots.OBJECTS))


class ServedTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.saved = server.ROOT, server.MEDIA_ROOTS
        server.ROOT = Path(self.temp.name).resolve()
        server.MEDIA_ROOTS = [server.ROOT / 'media']
        (server.ROOT / 'queue').mkdir(); (server.ROOT / 'media').mkdir()

    def tearDown(self):
        server.ROOT, server.MEDIA_ROOTS = self.saved
        self.temp.cleanup()

    def test_publisher_and_queue_refuse_styling(self):
        source = server.ROOT / 'proposal.json'
        source.write_text(json.dumps(card('bars', color='red')))
        with self.assertRaises(ValueError):
            panel_card_publish.publish(source, write=True)
        (server.ROOT / 'queue/pear-card.json').write_text(source.read_text())
        skipped = []
        self.assertEqual((server.cards(skipped), len(skipped)), ([], 1))

    def test_the_answer_is_bound_to_the_drawing(self):
        shown, identities = server.shown(card('bars'))
        self.assertEqual(shown['drawing'], card_templates.draw(card('bars')))
        folder = server.ROOT / server.snapshot(shown, identities)
        self.assertEqual(json.loads((folder / 'card.json').read_text())['drawing'], shown['drawing'])
        other = card('bars')
        other['visual']['groups'][0]['values'] = [93, 88]
        self.assertNotEqual(server.shown(other)[0]['card_sha256'], shown['card_sha256'])

    def test_a_plain_card_keeps_its_old_identity(self):
        self.assertEqual(server.shown(BASE)[0], dict(BASE, card_sha256=hashlib.sha256(server.encoded([BASE, {}])).hexdigest()))


if __name__ == '__main__':
    unittest.main()
