"""The finished page, against invented answers."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import card_insights  # noqa: E402

START = datetime(2026, 12, 23, 9, tzinfo=timezone.utc)


def answer(n, pick='Plant it', note='', secs=5, said='Plant it. It is cheap.', minutes=None, **card):
    row = {'id': f'tree-{n}', 'verdict': pick, 'note': note, 'elapsed_ms': secs * 1000, 'ts': (START + timedelta(minutes=n if minutes is None else minutes)).isoformat()}
    return row, dict({'title': f'Tree {n}', 'options': ['Plant it', 'Wait'], 'recommendation': said, 'media': [], 'lane': 'garden'}, **card)


class InsightTest(unittest.TestCase):
    def row(self, result, start):
        return next((r for r in result['rows'] if r['label'].startswith(start)), None)

    def test_says_nothing_with_too_few_answers(self):
        self.assertEqual(card_insights.summary([]), {'answered': 0})
        for n in (1, 2, 3):
            result = card_insights.summary([answer(i, 'UNCLEAR', 'bigger bigger') for i in range(n)])
            self.assertEqual((result['answered'], result['rows'], result['marks'], result['next']), (n, [], [], None))

    def test_only_the_last_row_of_a_card_counts(self):
        final = answer(1, note='pears please')[0]
        rows = [dict(final, verdict='NOTE', note=t) for t in ('p', 'pears', 'pears pl')] + [final]
        self.assertEqual(card_insights.last_round(rows), [final])
        self.assertEqual(card_insights.last_round(rows[:3]), [])  # a note is not an answer

    def test_a_long_pause_starts_a_new_round_and_samples_stay_out(self):
        rows = [answer(1, minutes=0)[0], answer(2, minutes=50)[0], answer(3, minutes=60)[0], answer(4, minutes=61)[0]]
        self.assertEqual([r['id'] for r in card_insights.last_round(rows, {'tree-3'})], ['tree-2', 'tree-4'])

    def test_suggestions_count_only_where_there_was_one(self):
        answers = [answer(1), answer(2), answer(3, 'Wait'), answer(4), answer(5, said='Look at both first.'), answer(6, 'UNCLEAR')]
        row = self.row(card_insights.summary(answers), 'Took')
        self.assertEqual((row['value'], row['detail']), ('3 of 4', ['Tree 3: you chose Wait']))
        self.assertIsNone(self.row(card_insights.summary(answers[:3] + answers[4:]), 'Took'))

    def test_sent_back_leads_and_names_the_silent_ones(self):
        result = card_insights.summary([answer(1), answer(2), answer(3, 'UNCLEAR', 'Too small'), answer(4, 'UNCLEAR')])
        self.assertEqual(result['lead'], 'You sent back 2 of 4 cards')
        self.assertEqual((self.row(result, 'Sent back with')['value'], self.row(result, 'Sent back with')['detail']), ('1 of 2', ['Tree 4']))
        self.assertIn('Rewrite', result['next']['say'])

    def test_kinds_need_enough_cards_and_a_clear_first(self):
        photo = {'media': ['a.png']}
        answers = [answer(i, 'UNCLEAR', **photo) for i in range(3)] + [answer(3, **photo)] + [answer(i) for i in range(4, 8)]
        self.assertEqual(self.row(card_insights.summary(answers), 'Sent back most')['value'], '3 of 4')
        self.assertIsNone(self.row(card_insights.summary(answers[:-1]), 'Sent back most'))

    def test_repeated_words_are_counted_once_for_each_note(self):
        self.assertEqual(card_insights.repeated(['Bigger, bigger bigger', 'bigger']), [])
        self.assertEqual(card_insights.repeated(['Bigger label', 'a bigger font', 'BIGGER with this', 'with this', 'with this']), [('bigger', 3)])

    def test_time_leaves_out_cards_with_a_note(self):
        result = card_insights.summary([answer(1, secs=2), answer(2, secs=4), answer(3, secs=6), answer(4, secs=20), answer(5, secs=300, note='A long note')])
        self.assertEqual(self.row(result, 'Longest')['value'], '20 s')
        self.assertEqual(self.row(result, 'Longest')['detail'][0], 'Tree 4')

    def test_next_step(self):
        agreed = card_insights.summary([answer(i) for i in range(8)])
        self.assertEqual(agreed['lead'], 'You took every suggestion')
        self.assertIn('Decide small things', agreed['next']['say'])
        own = card_insights.summary([answer(1, 'Wait'), answer(2, 'Wait'), answer(3), answer(4)])
        self.assertIn('did not take', own['next']['say'])
        self.assertIsNone(card_insights.summary([answer(i) for i in range(5)])['next'])
        practice = card_insights.summary([answer(i, 'UNCLEAR', lane='lab') for i in range(5)])
        self.assertIn('practice', practice['next']['why'])


if __name__ == '__main__':
    unittest.main()
