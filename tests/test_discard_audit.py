"""Synthetic log rows. Neither a live client nor a model is required."""
import io
import json
from unittest import TestCase
from unittest.mock import patch

from discard_audit import audit, load, main


def cut(n, hand='1m 2m 3m 4m 5m 6m 7m 8m', river='', left=40, target='1m'):
    b = dict(hand=hand.split(), rivers=[river.split(), [], [], []],
             taken=[[], [], [], []], melds=[[], [], [], []], indicators=['5p'],
             round=0, kyoku=2, honba=0, seat=1, left=left)
    return dict(event='sent', id=str(n), time=f'2025-05-04T12:34:{n:02d}+00:00',
                board=b, label='切'+target, point=[404, 1267], target=target, attempt=0)


def receipt(e, discard=None):
    return dict(event='observed', id=e['id'], time='2025-05-04T12:34:09+00:00',
                label=e['label'], target=e['target'], discard=discard,
                matches=(discard == e['target']) if discard else None)


class DiscardAudit(TestCase):
    def test_alternating_targets_and_red_river_flicker_are_one_turn(self):
        events = [cut(i, river='0p' if i % 2 == 0 else '5p',
                      target='1m' if i % 2 == 0 else '2m') for i in range(13)]
        events.append(receipt(events[-1], '1m'))
        row, = audit(events)
        self.assertEqual((row['attempts'], row['target_switches'], row['slot']), (13, 12, 0))
        self.assertEqual((row['status'], row['target'], row['discard']), ('confirmed', '1m', '1m'))
        with patch('discard_audit.load', return_value=events), \
             patch('sys.stdout', new_callable=io.StringIO) as out, \
             patch('sys.argv', ['discard_audit.py', 'sample', '--issues', '--left']):
            main()
        self.assertIn('target_switches', out.getvalue())
        self.assertIn('confirmed', out.getvalue())

    def test_receipt_follows_last_click_but_status_compares_first_target(self):
        a, b = cut(1), cut(2, target='2m')
        for tile, status in [('2m', 'mismatch'), ('1m', 'confirmed'), ('3m', 'mismatch')]:
            row, = audit([a, b, receipt(b, tile)])
            self.assertEqual((row['target'], row['last_target'], row['target_switches']),
                             ('1m', '2m', 1))
            self.assertEqual((row['discard'], row['status']), (tile, status))
        for stale in [receipt(a, '1m'), dict(receipt(b, '2m'), target='1m'),
                      dict(receipt(b, '1m'), matches=True)]:
            row, = audit([a, b, stale])
            self.assertEqual(row['status'], 'unknown')
        self.assertEqual(len(audit([a, receipt(a, '1m'), b])), 2)

    def test_target_switch_requires_same_position_and_exact_hand(self):
        a, b = cut(1, river='0m'), cut(2, river='5m', target='2m')
        for field, value in [('kyoku', 3), ('left', 39), ('hand', '1m 2m 3m 4m 0m 6m 7m 8m'.split()),
                             ('indicators', ['1s']), ('melds', [[], [], [], [['1s']*3]]),
                             ('rivers', [['5s'], [], [], []]), ('rivers', [['5m'], [], ['1s'], []])]:
            other = dict(b, board=dict(b['board'], **{field: value}))
            self.assertEqual(len(audit([a, other])), 2, field)
        self.assertEqual(len(audit([a, dict(b, label='立直切2m')])), 2)
        self.assertEqual(len(audit([a, {}, b])), 2)

    def test_red_flicker_only_allowed_on_existing_river_faces(self):
        a = cut(1, river='0p', target='5m')
        b = cut(3, '1m 2m 3m 4m 6m 7m 8m 2s', '5p 5m', 36, '2s')
        self.assertEqual(audit([a, b])[0]['status'], 'later_match')
        b['board']['rivers'][0][-1] = '0m'
        self.assertEqual(audit([a, b])[0]['status'], 'unknown')
        self.assertEqual(audit([a, receipt(a, '0m')])[0]['status'], 'mismatch')

    def test_merge_attempt_counter_reset_and_use_last_id(self):
        a, b = cut(1), cut(2)
        b['point'][1] -= 60
        b['board']['rivers'][1].append('0p')
        row, = audit([a, b, receipt(a, '2m'), receipt(b, '1m')])
        self.assertEqual((row['start'], row['end'], row['evidence']), (0, 1, 3))
        self.assertEqual((row['status'], row['slot'], row['attempts']), ('confirmed', 0, 2))
        self.assertEqual(row['elapsed_s'], 8)
        self.assertEqual(audit([a, receipt(a, '4m')])[0]['status'], 'mismatch')
        self.assertEqual(audit([a, b, receipt(a, '1m')])[0]['status'], 'unknown')

    def test_slot_is_explicit_or_unique_with_plausible_position(self):
        a = cut(1)
        a['board']['hand'][1] = '1m'
        self.assertIsNone(audit([a])[0]['slot'])
        for index, expected in ((0, 0), (1, 1), (2, None), (-1, None), (False, None)):
            self.assertEqual(audit([dict(a, slot=index)])[0]['slot'], expected)
        a = cut(1)
        a['point'] = [525, 1267]
        self.assertIsNone(audit([a])[0]['slot'])
        self.assertFalse(audit([dict(a, label='立直 → 切1万')]))
        self.assertEqual(audit([dict(a, label='立直切1万', slot=0)])[0]['slot'], 0)

    def test_later_evidence_requires_same_round_and_both_hand_and_river(self):
        a = cut(1)
        b = cut(4, '2m 3m 4m 5m 6m 7m 8m 3p', '1m', 36, '3p')
        self.assertEqual(audit([a, receipt(a), b])[0]['status'], 'later_match')
        for field, value in [('kyoku', 3), ('honba', 1), ('left', 68), ('seat', 2),
                             ('indicators', ['6p']), ('hand', a['board']['hand']),
                             ('taken', [['6s'], [], [], []]), ('rivers', [['7m'], [], [], []])]:
            other = dict(b, board=dict(b['board'], **{field: value}))
            self.assertEqual(audit([a, other])[0]['status'], 'unknown', field)
        self.assertEqual(audit([a, {}, b])[0]['status'], 'unknown')
        self.assertEqual(audit([a, dict(b, board=None), b])[0]['status'], 'unknown')

    def test_delayed_two_cut_river_confirms_missed_target(self):
        a = cut(1)
        b = cut(4, '1m 2m 3m 4m 5m 6m 7m 2s', '', 36, '2s')
        c = cut(6, '1m 2m 3m 4m 5m 6m 7m 3s', '8m 2s', 32, '3s')
        rows = audit([a, receipt(a), b, receipt(b), c])
        self.assertEqual([r['status'] for r in rows], ['later_mismatch', 'later_match', 'unknown'])
        self.assertEqual([r['discard'] for r in rows], ['8m', '2s', None])
        self.assertEqual([r['evidence'] for r in rows], [4, 4, None])
        c['board']['rivers'][0].reverse()
        self.assertTrue(all(r['status'] == 'unknown' for r in audit([a, b, c])))

    def test_red_five_is_not_interchangeable(self):
        a = cut(1, '1m 2m 3m 4m 5m 6m 7m 0m', target='5m')
        b = cut(3, '1m 2m 3m 4m 5m 6m 7m 2s', '0m', 36, '2s')
        self.assertEqual(audit([a, b])[0]['status'], 'later_mismatch')

    def test_call_gap_requires_the_claimed_meld_and_actual_discard(self):
        offer = cut(1, '8p 8p 5s 6s 6s 7s 5z')
        offer.update(label='吃567索 → 切白', target=None,
                     options=[dict(label='吃567索 → 切白', discard='5z')])
        offer['board']['incoming'] = 3
        offer['board']['rivers'][3] = ['6s']
        next_turn = cut(6, '8p 8p 6s 6s 1m', '5z', 36)
        next_turn['board']['melds'][0] = [['7s', '5s', '6s']]
        row = audit([offer, receipt(offer), next_turn])[0]
        self.assertEqual((row['status'], row['attempts'], row['slot']), ('call_gap', 0, None))
        self.assertEqual((row['target'], row['discard']), ('5z', '5z'))
        normal = cut(2, '8p 8p 6s 6s 5z', target='5z')
        normal['board']['melds'][0] = next_turn['board']['melds'][0]
        self.assertEqual([r['status'] for r in audit([offer, normal, next_turn])],
                         ['later_match', 'unknown'])
        next_turn['board']['melds'][0] = [['1z']*3]
        self.assertEqual(len(audit([offer, next_turn])), 1)

    def test_truncated_row_is_a_barrier_and_cli_filters(self):
        data = '\n'.join([json.dumps(cut(1)), '{', json.dumps(cut(2))])
        with patch('pathlib.Path.open', return_value=io.StringIO(data)):
            self.assertEqual(len(audit(load('sample'))), 2)
        with patch('discard_audit.load', return_value=[cut(1)]), \
             patch('sys.stdout', new_callable=io.StringIO) as out, \
             patch('sys.argv', ['discard_audit.py', 'sample', '--issues', '--left']):
            main()
        self.assertIn('unknown', out.getvalue())
