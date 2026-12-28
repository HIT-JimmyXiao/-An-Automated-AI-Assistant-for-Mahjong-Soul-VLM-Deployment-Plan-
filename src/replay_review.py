"""Re-score a local decision log. No capture or game interaction."""
import argparse
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
import csv
import json
from paths import LIVE
from engine import Board, HONORS, PLAYERS, analyze, compact, title


@dataclass
class Frame:
    number: int
    stamp: datetime
    b: Board
    prior: str
    mode: str

    @property
    def clock(self):
        return self.stamp.strftime('%H:%M:%S')

    @property
    def game(self):
        return self.b.round, self.b.kyoku, self.b.honba, self.b.seat

    @property
    def name(self):
        return HONORS[self.b.round] + '〇一二三四'[self.b.kyoku] + '局'

    @property
    def offer(self):
        p = self.b.incoming
        return self.b.rivers[p][-1] if p > 0 and self.b.rivers[p] else ''

    @property
    def event(self):
        return PLAYERS[self.b.incoming] + '打' + title(self.offer) if self.offer else '弃牌'

    def key(self):
        # The same prompt can reappear after public tiles or buttons flicker.
        return self.game, self.b.left, tuple(self.b.hand), self.b.incoming, self.offer

    def invalid(self):
        if self.b.missing:
            return '自家副露不完整'
        if self.b.left < 0 or not self.b.kyoku:
            return '局号或余牌不明'
        return self.b.check() or '、'.join(self.b.warnings + self.b.notes)


def load(path):
    frames = []
    for n, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        if line.strip():
            obj = json.loads(line)
            if not obj.get('board'):continue  # Receipts and unreadable prompts.
            frames.append(Frame(n, datetime.fromisoformat(obj['time']), Board(**obj['board']),
                                obj.get('prior', obj.get('best', '')), obj.get('style', '')))
    return frames


def action(c):
    return c['action'], tuple(c['group']), c['discard']


@dataclass
class Comparison:
    frame: Frame
    old: dict
    new: dict
    candidates: list
    search: dict

    @property
    def changed(self):
        return action(self.old) != action(self.new)

    def record(self):
        f, a, b = self.frame, self.old, self.new
        r = {'原记录行': f.number, '记录时间': f.stamp.isoformat(), '局': f.name, '本场': f.b.honba,
             '自风': HONORS[f.b.seat], '余牌': f.b.left, '手牌': compact(f.b.hand),
             '自家副露': ' '.join(compact(g) for g in f.b.melds[0]),
             '操作时机': f.event, '可选按钮': '、'.join(f.b.prompts),
             '立直者': '、'.join(PLAYERS[i] for i, v in enumerate(f.b.riichi) if v),
             '原记录模式': f.mode, '原记录建议': f.prior, '两摸建议': a['label'],
             '攻守建议': b['label'], '建议变化': '是' if self.changed else '否'}
        for name, c in [('两摸方案', a), ('攻守方案', b)]:
            r[name + '向听'] = c['shanten']
            r[name + '有效张'] = c['ukeire']
            for field, label in [('ev', '两摸期望'), ('long_ev', '长线毛得点'), ('deal_loss', '即刻放铳损失'),
                                 ('deposit', '立直棒成本'), ('win_preference','和牌偏好'), ('shape_adjustment','牌效修正'), ('utility', '攻守分')]:
                r[name + label] = round(c[field], 2)
            r[name + '路线'] = '、'.join(c['routes'])
            r[name + '风险线索'] = ' / '.join(PLAYERS[e['player']] + e['why'] for e in c['by_player'])
        r['鸣牌和跳过各自最佳攻守分'] = ' / '.join(
            f"{c['label']} {c['utility']:.1f}" for c in self.candidates) if f.offer else ''
        r['计算设备'] = self.search.get('device', '')
        r['每分支模拟数'] = self.search.get('trials', 0)
        return r


def compare(frames):
    groups = defaultdict(list)
    for f in frames:
        if f.b.incoming > 0 or len(f.b.hand) % 3 == 2:
            groups[f.key()].append(f)
    out, rejected = [], []
    for samples in groups.values():
        f = next((v for v in samples if not v.invalid()), None)
        if f is None:
            rejected.append((samples[0], samples[0].invalid()))
            continue
        before = f.b.signature()
        old, new = analyze(f.b, '期望得点'), analyze(f.b)
        if old['error'] or new['error'] or not old['best'] or not new['best']:
            rejected.append((f, old['error'] or new['error'] or '无弃牌或鸣牌选择'))
            continue
        assert new['style'] == '攻守期望' and f.b.signature() == before
        # A different discard after the same call is a distinct action.
        # Recover the original choice even when it no longer wins its branch.
        choices = new['options'] + [c for branch in new['branches'] for c in branch['choices']]
        original = next(c for c in choices if action(c) == action(old['best']))
        assert abs(original['ev'] - old['best']['ev']) < 1e-5
        out.append(Comparison(f, original, new['best'], new['options'], new['search']))
    return out, rejected, sum(map(len, groups.values())), len(groups)


def report(frames, results, rejected, raw, unique):
    changed = sum(r.changed for r in results)
    calls = [r for r in results if r.frame.offer]
    mode_changes = sum(r.old['action'] != r.new['action'] for r in calls)
    chi_pass, pon_pass = (sum(r.old['action'] == act and r.new['action'] == '跳过' for r in calls)
                          for act in ('吃', '碰'))
    post_call = sum(r.changed and r.old['action'] == r.new['action'] for r in calls)
    cut_changes = sum(r.changed for r in results if not r.frame.offer)
    gpu = [r for r in results if r.search.get('trials')]
    lines = [
        '# 雀魂读牌台复盘对照',
        '',
        f"在 {len(results)} 个可比较的决策中，有 **{changed} 个建议不同**。"
        f"其中 {cut_changes} 次为普通弃牌变化，{mode_changes} 次改变了鸣牌动作，{post_call} 次只改变了鸣牌后的弃牌。"
        '记录没有完整牌山、对手手牌或不同操作后的结算，不能据此判断胜率或实得点数是否提升。',
        '',
        f"在 {len(calls)} 次鸣牌机会中，{chi_pass} 次从吃改为跳过，{pon_pass} 次从碰改为跳过。"
        '保留门清能否抵消错过的进张机会还需更多牌谱验证。',
        '',
        '| 局次 | 弃牌时机 | 鸣牌时机 | 建议不同 |',
        '| --- | ---: | ---: | ---: |'
    ]
    for game in dict.fromkeys(r.frame.game for r in results):
        subset = [r for r in results if r.frame.game == game]
        n_call = sum(bool(r.frame.offer) for r in subset)
        lines.append(f'| {subset[0].frame.name} · 自风{HONORS[game[3]]} | {len(subset)-n_call} | {n_call} | '
                     f'{sum(r.changed for r in subset)} |')
    lines += ['', '## 风牌', '']
    east = [r for r in results if r.frame.b.round == 0 and '1z' in r.frame.b.hand]
    if not any(r.frame.b.seat == 0 for r in east):
        lines.append('本次东场东家的可读决策里没有手持东的例子，无法直接检验连风东。')
    # Compare two cuts on the same observed frame, then change only seat.
    def wind_cuts(options):
        return {c['discard']:c for c in options if c['action']=='切牌' and c['discard'] in ('1z','4z')}
    wind = next((r for r in east if not r.frame.offer and len(wind_cuts(r.candidates))==2), None)
    if wind:
        f = wind.frame
        rows = []
        for tag, opts in [('实录自风' + HONORS[f.b.seat], wind.candidates),
                          ('假设自风东', analyze(replace(f.b, seat=0))['options'])]:
            cuts = wind_cuts(opts)
            if len(cuts) != 2:continue
            a, b = cuts['1z'], cuts['4z']
            rows.append(f"| {tag} | {a['shanten']} / {a['ukeire']} | {b['shanten']} / {b['ukeire']} | "
                        f"{a['utility']:.1f} | {b['utility']:.1f} |")
        lines += [
            f"选用{f.name} {f.clock}（第 {f.number} 行）的手牌 `{compact(f.b.hand)}`。"
            f"按实录重算，两摸建议{wind.old['label']}，攻守建议{wind.new['label']}。以下只比较东、北两种弃牌。",
            '',
            '| 情景 | 切东向听 / 有效张 | 切北向听 / 有效张 | 切东攻守分 | 切北攻守分 |',
            '| --- | ---: | ---: | ---: | ---: |', *rows, '',
            '同一行里，切北会保留东成刻的机会。第二行只把自风改成东，东刻可计场风、自风各一番。'
            '换位也会改变庄家计分和对手座位，跨行差值不能全部归于连风。假设局面不计入汇总。'
        ]
    lines += ['', '## 同一手牌的两次鸣牌机会', '']
    for a, b in zip(calls, calls[1:]):
        if (a.frame.game == b.frame.game and a.frame.b.hand == b.frame.b.hand
                and a.old['action'] == '碰' and b.old['action'] == '吃'):
            lines += [f"{a.frame.name}，手牌 `{compact(a.frame.b.hand)}`。两次来牌之间牌河和余牌数也有变化。", '']
            for r in (a, b):
                f = r.frame
                scores = '，'.join(f"{q['label']} {q['utility']:.1f}" for q in r.candidates)
                lines.append(f"- {f.clock}（第 {f.number} 行），{f.event}。两摸建议{r.old['label']}，"
                             f"攻守建议{r.new['label']}。各方案的攻守分为{scores}。")
            if a.frame.offer == '9m' and b.frame.offer == '5p' and b.new['action'] == '吃':
                lines += ['', '碰九万会固定幺九刻子，失去断幺和门清立直。吃四五六筒后仍有机会走食断。']
            break
    lines += ['', '## 对手立直与染手风险', '']
    for hint in ('立直', '疑混一色'):
        cases = [r for r in results if not r.frame.offer and r.changed and
                 any(hint in p['why'] for p in r.old['by_player']) and r.old['deal_loss'] > r.new['deal_loss']]
        if not cases:
            continue
        r = max(cases, key=lambda x: x.old['deal_loss'] - x.new['deal_loss'])
        f = r.frame
        p = next(e['player'] for e in r.old['by_player'] if hint in e['why'])
        reason = next(e['why'] for e in r.old['by_player'] if e['player'] == p)
        after = next(e['why'] for e in r.new['by_player'] if e['player'] == p)
        melds = '、'.join(compact(m) for m in f.b.melds[p])
        evidence = f'{PLAYERS[p]}已立直' if hint == '立直' else f'{PLAYERS[p]}副露 {melds}，模型推测可能在做混一色'
        lines.append(f"- {f.name} {f.clock}（第 {f.number} 行），{evidence}。两摸建议{r.old['label']}（{reason}），"
                     f"攻守建议{r.new['label']}（{after}）。三家合计的即刻放铳损失估计分别为 "
                     f"{r.old['deal_loss']:.0f} 和 {r.new['deal_loss']:.0f} 点，"
                     f"弃牌后分别为 {r.old['shanten']} 和 {r.new['shanten']} 向听。")
    lines += ['', '这里选出两类风险中估计损失下降最多的例子。对手牌型和损失都是推测，现物也只对相应玩家安全。', '',
              '## 覆盖范围和断点', '',
              f"文件记录于 {frames[0].stamp.date()} {frames[0].clock} 至 {frames[-1].clock}，共 {len(frames)} 帧。"
              f"首帧为{frames[0].name}余 {frames[0].b.left} 张，末帧为{frames[-1].name}余 {frames[-1].b.left} 张。"
              '这些快照只能还原记录下来的公开局面。', '']
    for prev, cur in zip(frames, frames[1:]):
        gap = int((cur.stamp - prev.stamp).total_seconds())
        if gap >= 15 and prev.game == cur.game:
            lines.append(f'- {prev.name} {prev.clock} 至 {cur.clock} 相隔 {gap} 秒，余牌从 {prev.b.left} 变到 {cur.b.left}，中间未记录。')
    unknown = [str(f.number) for f in frames if f.b.left < 0 or not f.b.kyoku]
    if unknown:
        lines.append('- 原记录第 ' + '、'.join(unknown) + ' 行未读清局号或余牌。')
    lines += [f'- 跳过 {len(frames)-raw} 帧待摸记录。其余 {raw} 帧按场次、本场、自风、余牌、手牌顺序和来牌来源与牌面合并为 '
              f'{unique} 组。每组取首张通过牌数检查、无待核备注且自家副露完整的快照。单次记录无法独立验证画面。',
              '- 没有合格快照的组为 ' + '，'.join(f'{f.clock}（第 {f.number} 行，{reason}）' for f, reason in rejected) + '。',
              '', '## 计算口径', '',
              '同一份局面分别用当前代码的「期望得点」和默认「攻守期望」重算。原记录可能来自开发中的不同版本，'
              '只在 CSV 保留作核对。比较包括鸣牌组合与后续弃牌。两种方案均在同一攻守模型下重新计分，'
              '两摸得点与攻守分不能直接相减。攻守分包含长线和两摸毛得点、和牌偏好、牌效修正、流局听牌项、加权放铳损失与立直棒成本。'
              '未立刻切牌的分支没有当下弃牌损失，后续仍可能放铳。']
    if gpu:
        lines += ['', f"本次有 {len(gpu)} 个决策使用 {gpu[0].search['device']}，每条策略最多采样 "
                  f"{max(r.search['trials'] for r in gpu):,} 条摸牌路径，最多抽取 "
                  f"{max(r.search['samples'] for r in gpu):,} 条估算听牌后的收益。其余局面采用 CPU 计算。"]
    lines += ['', '[逐项对照](复盘对照.csv)', '']
    return '\n'.join(lines)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='Path to a local JSONL decision log')
    args=parser.parse_args()
    if not args.input.is_file():parser.error('No such decision log')
    frames = load(args.input)
    results, rejected, raw, unique = compare(frames)
    if not results:parser.error('No complete decisions to compare')
    records = [r.record() for r in results]
    summary = report(frames, results, rejected, raw, unique)
    LIVE.mkdir(parents=True,exist_ok=True)
    with (LIVE / '复盘对照.csv').open('w', encoding='utf-8-sig', newline='') as dest:
        writer = csv.DictWriter(dest, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    (LIVE / '复盘简报.md').write_text(summary, encoding='utf-8')
    print(summary)


if __name__ == '__main__':
    main()
