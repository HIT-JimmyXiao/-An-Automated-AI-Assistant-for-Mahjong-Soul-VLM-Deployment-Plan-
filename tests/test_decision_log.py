"""Offline log tests. All writes target a single private test journal."""
from copy import deepcopy
from datetime import datetime
import json
import os
from pathlib import Path
import sys
from tempfile import mkdtemp
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
import numpy as np
from decision_log import DecisionLog
from engine import Board, parse


class LogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(mkdtemp(prefix='riichi-log-test-'))
        cls.path = cls.folder / '自动决策.jsonl'

    @classmethod
    def tearDownClass(cls):
        cls.path.unlink(missing_ok=True)
        cls.folder.rmdir()

    def setUp(self):
        self.path.write_bytes(b'')
        self.log = DecisionLog(self.folder)
        self.b = Board(hand=parse('123456m789p45s33z1m'), left=47, seat=2, kyoku=3,
                       indicators=['6z'], rivers=[['9s'], [], [], []])
        self.option = dict(label='切1万', action='切牌', discard='1m', shanten=0, ukeire=8,
                           utility=np.float32(435.25), long_ev=569.75, shape_adjustment=-13,
                           wind_adjustment=-2.5, risk_weight=.85, wind_reason='场风东',
                           gpu_hist=[123456], terminal={'hidden': 'unwanted'})
        self.report = dict(best=self.option, options=[self.option],
                           search=dict(device='GPU', depth=12, trials=np.int64(16384),
                                       samples=1000, ms=57, reserve_mib=1536, extra='unwanted'))

    def rows(self):
        return [json.loads(line) for line in self.path.read_text('utf-8').splitlines()]

    def send(self, action='切1万'):
        return self.log.sent(self.b, self.report, action, (103, 44), 0)

    def updated(self, tile='1m'):
        new = deepcopy(self.b)
        new.hand.remove(tile)
        new.rivers[0].append(tile)
        return new

    def test_default_and_unmatched_receipt_do_not_write(self):
        self.assertEqual(DecisionLog().path, Path(__file__).resolve().parents[1] / 'live' / self.path.name)
        self.assertIsNone(self.log.observed('切1万', None))
        self.assertEqual(self.path.stat().st_size, 0)

    def test_speed_and_points_are_separate_scalars(self):
        scores = dict(projected_win=.31, win2=.08, ready2=.8, ev=300., ura_ev=55.,
                      deal_loss=37., deposit=0., tempo_bonus=310., win_bonus=232.,
                      tenpai_bonus=100., riichi_bonus=0., call_bonus=0.,
                      feed_penalty=2., tempo_limit=20., call_pace=.42, call_exposure=.03)
        self.option.update(scores, call_pressure={'feed': [1.] * 34}, extra='unwanted')
        self.send()
        row = self.rows()[0]['options'][0]
        self.assertEqual(row['action'], '切牌')
        self.assertEqual({k: row[k] for k in scores}, scores)
        self.assertEqual(row['long_ev'], 569.75)
        self.assertNotIn('call_pressure', row)
        self.assertNotIn('extra', row)

    def test_bounded_whitelist_and_snapshot_isolation(self):
        self.report['options'] *= 20
        self.report['timing'] = dict(capture_ms=25.7, read_ms=90.0, cache_hit=True,
                                     analysis_ms=0., source_analysis_ms=125.5, extra='unwanted')
        self.report['image'] = np.zeros((4, 4), np.uint8)
        self.b.account = 'unwanted'
        self.b.avatar = 'unwanted'
        self.b.notes = ['unwanted']
        ident = self.send()
        self.b.hand.remove('1m')
        self.b.rivers[0].append('1m')
        self.assertEqual(self.log.observed('切1万', self.b), ident)
        sent, observed = self.rows()
        self.assertEqual(sent['id'], observed['id'])
        self.assertEqual((sent['event'], observed['event']), ('sent', 'observed'))
        self.assertIsNotNone(datetime.fromisoformat(sent['time']).tzinfo)
        self.assertEqual(sent['point'], [103, 44])
        self.assertEqual(sent['best'], '切1万')
        self.assertEqual(sent['attempt'], 0)
        self.assertEqual(sent['board']['rivers'][0], ['9s'])
        self.assertEqual(len(sent['options']), 14)
        self.assertEqual(sent['options'][0]['wind_reason'], '场风东')
        self.assertEqual(sent['options'][0]['utility'], 435.25)
        self.assertEqual(sent['search']['trials'], 16384)
        self.assertIs(sent['timing']['cache_hit'], True)
        self.assertEqual(sent['timing']['analysis_ms'], 0.)
        self.assertEqual(sent['timing']['source_analysis_ms'], 125.5)
        self.assertNotIn('unwanted', self.path.read_text('utf-8'))
        self.assertNotIn('image', sent)
        self.assertNotIn('gpu_hist', sent['options'][0])
        self.assertEqual(observed['discard'], '1m')
        self.assertEqual(observed['status'], '一致')
        self.assertIs(observed['matches'], True)
        self.assertIsNone(self.log.observed('切1万', self.b))
        self.assertEqual(len(self.rows()), 2)

    def test_riichi_retries_and_visible_declaration_are_distinct(self):
        self.send('立直 → 切1万')
        self.send('立直切1万')
        last = self.log.sent(self.b, self.report, '立直切1万', (101, 46), 1)
        after = self.updated()
        after.riichi[0] = True
        self.assertEqual(self.log.observed('立直切1万', after), last)
        first, cut, retry, seen = self.rows()
        self.assertEqual([first['attempt'], cut['attempt'], retry['attempt']], [0, 0, 1])
        self.assertTrue(seen['matches'])
        self.assertTrue(seen['riichi_visible'])
        self.send('立直切1万')
        self.log.observed('立直切1万', self.updated())
        self.assertIs(self.rows()[-1]['riichi_visible'], False)
        self.send('立直切1万')
        self.log.observed('立直切1万', None)
        self.assertIsNone(self.rows()[-1]['riichi_visible'])

    def test_actual_action_may_differ_from_best_and_from_target(self):
        ident = self.send('切2万')
        self.assertEqual(self.log.observed('切2万', self.updated('3m')), ident)
        sent, observed = self.rows()
        self.assertEqual((sent['best'], sent['label'], sent['target']), ('切1万', '切2万', '2m'))
        self.assertEqual(observed['discard'], '3m')
        self.assertIs(observed['matches'], False)
        self.assertEqual(observed['status'], '不一致')

    def test_slot_zero_bounded_veto_codes_and_larger_history(self):
        log=DecisionLog(self.folder,keep=4096)
        first=log.sent(self.b,self.report,'切1万',(404,1267),0,slot=0)
        for code in ('river','panel','panel','unwanted'):log.blocked(code)
        log.sent(self.b,self.report,'切1万',(404,1206),1,slot=0)
        log.blocked('animation')
        log.observed('切1万',self.updated())
        sent,retry,receipt=self.rows()
        self.assertEqual((sent['slot'],retry['slot']),(0,0))
        self.assertEqual(retry['prior_id'],first)
        self.assertEqual(retry['prior_blocks'],{'river':1,'panel':2})
        self.assertEqual(receipt['blocks'],{'animation':1})
        for _ in range(220):log.sent(None,None,'跳过',(400,50),0)
        self.assertEqual(len(self.rows()),223)
        self.assertNotIn('unwanted',self.path.read_text('utf8'))

    def test_hover_can_only_change_the_prefix_of_a_receipt(self):
        self.b.rivers[0]=['0p']
        self.b.hand[-1]='0m'
        self.send('切赤5万')
        after=self.updated('0m')
        after.rivers[0]=['5p','5m']
        self.log.observed('切赤5万',after)
        result=self.rows()[-1]
        self.assertEqual(result['discard'],'5m')
        self.assertIs(result['matches'],False)

    def test_red_five_compared_as_distinct_tile(self):
        self.b.hand[-1] = '0m'
        self.send('切赤5万')
        self.log.observed('切赤5万', self.updated('5m'))
        self.assertEqual(self.rows()[-1]['target'], '0m')
        self.assertIs(self.rows()[-1]['matches'], False)

    def test_skip_and_call_do_not_claim_a_planned_discard(self):
        for label in ('跳过操作提示', '碰2万 → 切1万'):
            self.send(label)
            self.log.observed(label, self.b)
            observed = self.rows()[-1]
            self.assertIsNone(observed['target'])
            self.assertIsNone(observed['matches'])
            self.assertEqual(observed['status'], '未核对')

    def test_unknown_or_ambiguous_never_infers_a_discard(self):
        for reason in ('no_frame', 'unknown_round', 'round', 'kyoku', 'honba', 'new_wall',
                       'unchanged', 'prefix', 'multiple', 'called', 'warning', 'uncertain', 'indicator'):
            with self.subTest(reason=reason):
                latest = self.updated()
                if reason == 'no_frame': latest = None
                if reason == 'unknown_round': latest.kyoku = 0
                if reason == 'round': latest.round = 1
                if reason == 'kyoku': latest.kyoku += 1
                if reason == 'honba': latest.honba += 1
                if reason == 'new_wall': latest.left = 69
                if reason == 'unchanged': latest.rivers[0].pop()
                if reason == 'prefix': latest.rivers[0][0] = '4m'
                if reason == 'multiple': latest.rivers[0].append('4s')
                if reason == 'called': latest.taken[0].append('5s')
                if reason == 'warning': latest.warnings.append('遮挡')
                if reason == 'uncertain': latest.notes.append('自家第2张 1m 待核')
                if reason == 'indicator': latest.indicators = ['7z']
                ident = self.send()
                self.assertEqual(self.log.observed('切1万', latest), ident)
                observed = self.rows()[-1]
                self.assertIsNone(observed['discard'])
                self.assertIsNone(observed['matches'])
                self.assertEqual(observed['status'], '未核对')

    def test_retry_matches_latest_and_bare_win_is_safe(self):
        first = self.send()
        second = self.log.sent(self.b, self.report, '切1万', (90, 80), 1)
        self.assertNotEqual(first, second)
        self.assertIsNone(self.log.observed('跳过', self.b))
        self.assertEqual(self.log.observed('切1万', self.updated()), second)
        self.assertEqual(self.rows()[1]['attempt'], 1)
        win = self.log.sent(None, None, '荣和', (123, 456), 0)
        self.assertEqual(self.log.observed('荣和', None), win)
        sent, observed = self.rows()[-2:]
        self.assertIsNone(sent['board'])
        self.assertEqual(sent['options'], [])
        self.assertEqual(observed['status'], '未核对')

    def test_atomic_retention_after_restart(self):
        for i in range(219):
            self.log.sent(None, None, '荣和', (i, 1), 0)
        self.assertEqual(len(self.rows()), 219)
        new = DecisionLog(self.folder)
        with patch('decision_log.os.replace', wraps=os.replace) as replace:
            last = new.sent(None, None, '自摸', (219, 1), 0)
        replace.assert_called_once()
        temp, dest = replace.call_args.args
        self.assertEqual(Path(temp).parent, self.folder)
        self.assertEqual(dest, self.path)
        self.assertFalse(Path(temp).exists())
        rows = self.rows()
        self.assertEqual(len(rows), 200)
        self.assertEqual(rows[0]['point'][0], 20)
        self.assertEqual(rows[-1]['id'], last)

    def test_file_failures_do_not_propagate_or_reuse_stale_ids(self):
        self.send()
        with patch('decision_log.Path.open', side_effect=PermissionError('locked')):
            self.assertIsNone(self.send())
        self.assertIsNone(self.log.observed('切1万', self.updated()))
        self.send()
        with patch('decision_log.Path.open', side_effect=OSError('no space')):
            self.assertIsNone(self.log.observed('切1万', self.updated()))
        self.assertEqual(len(self.rows()), 2)

    def test_replace_failure_preserves_appended_event_and_retries(self):
        self.path.write_bytes(b'{}\n' * 219)
        with patch('decision_log.os.replace', side_effect=PermissionError('locked')):
            ident = self.send()
        self.assertEqual(self.rows()[-1]['id'], ident)
        self.assertEqual(len(self.rows()), 220)
        self.assertEqual(list(self.folder.iterdir()), [self.path])
        self.assertEqual(self.log.observed('切1万', self.updated()), ident)
        self.assertEqual(len(self.rows()), 200)


if __name__ == '__main__':
    unittest.main(verbosity=2)
