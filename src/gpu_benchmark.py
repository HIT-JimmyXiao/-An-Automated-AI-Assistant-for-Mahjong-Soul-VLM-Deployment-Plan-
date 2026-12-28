"""Read-only decision benchmark. Run python src/gpu_benchmark.py base, then new or report.

Only the requested measurements are written. Never imports the reader, captures
frames, touches a running client or changes GPU settings.
"""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
import sys
from time import perf_counter

import numpy as np

from paths import SRC, MODEL, LIVE
OUT = LIVE / 'verify'
import engine
import expectation
import gpu_tree
import offense
from engine import Board, analyze, parse

def baseline():
    path=OUT/'gpu_base.json'
    if not path.is_file():
        raise FileNotFoundError('Run python src/gpu_benchmark.py base first')
    raw=path.read_bytes()
    return json.loads(raw),hashlib.sha256(raw).hexdigest()


def cases():
    result = []
    def add(label, source, b):
        assert not b.check(), (label, b.check())
        result.append(dict(name=label, source=source, board=b.public()))
    for label, hand, offer, seat in [
        ('连风东与客风','258m246p3568s1234z','',0),
        ('客风北暗刻','13578m36p247s444z1z','',2),
        ('客风南暗刻','1267789p348s222z4m','',3),
        ('门清混一色万','123456889m113z6p8s','',1),
        ('门清清一色筒','11344566789p2m7s5z','',1),
        ('门清混一色索','1244889s1177z6m5p3s','',1),
        ('万子三种吃法','123456789m1234z','4m',2),
        ('索子碰东','1135567799s11z5p','1z',2),
        ('筒子两种吃法','123456788p11z4m5s','7p',1),
    ]:
        b=Board(hand=parse(hand), indicators=['8m'], seat=seat, kyoku=1, left=52)
        if offer:
            b.incoming=3
            b.rivers[3]=[offer]
        add(label,'构造',b)
    return result


def stats(values):
    return dict(n=len(values), median=round(float(np.median(values)),3),
                p95=round(float(np.percentile(values,95)),3),
                max=round(float(np.max(values)),3))


def decision(case):
    b=Board(**case['board'])
    start=perf_counter()
    r=analyze(b, '攻守期望')
    elapsed=(perf_counter()-start)*1000
    assert r['best'] and not r['error'], (case['name'],r.get('error'),r['status'])
    search=r['search']
    if search.get('reason'):
        raise RuntimeError('GPU fallback: '+str(search['reason']))
    rows = list(r['options'])
    for branch in r['branches']:
        rows.extend(branch['choices'][1:])
    fields=('action','label','group','discard','shanten','ukeire','ev','utility','projected_win',
            'projected_value','long_ev','attack','shape_adjustment','win_preference',
            'deal_loss','risk_weight','deposit','draw_bonus','gpu_ready','gpu_depth','routes',
            'terminal','wind_reason','wind_adjustment')
    scores=[{key:c[key] for key in fields if key in c} for c in rows]
    trials=int(search.get('trials',0))
    branches=int(search.get('branches',0))
    policies=int(search.get('policies',branches))
    samples=int(search.get('samples',0))
    flush=int(search.get('flush_policies',0))
    chosen_paths=sum(sum(c.get('gpu_hist',[])) for c in rows)
    if chosen_paths != trials*branches or policies!=branches+flush:
        raise ValueError((case['name'],chosen_paths,trials,branches,policies,flush))
    if samples:
        terms=[c['terminal'] for c in rows if 'terminal' in c]
        assert len(terms)==branches and all(t['samples']==samples for t in terms)
        assert sum('paired_delta' in t for t in terms)==flush
        assert all(0<=t['live']<=t['ready']<=samples for t in terms)
        assert all(t['prob']<=1 and t['mixed']+t['pure']<=t['prob']+1e-5 for t in terms)
    return dict(ms=round(elapsed,4), gpu_ms=search.get('ms',0), gpu_mib=search.get('mib',0),
                trials=trials, branches=branches, policies=policies, flush_policies=flush,
                paths=trials*policies, samples=samples, terminal_paths=samples*policies,
                reserve_mib=search.get('reserve_mib'), candidates=len(rows),
                top=r['best']['label'], search=search, scores=scores)


def summarize(samples):
    return dict(ms=stats([r['ms'] for r in samples]), gpu_ms=stats([r['gpu_ms'] for r in samples]),
                gpu_mib_max=max(r['gpu_mib'] for r in samples),
                total_paths=sum(r['paths'] for r in samples),
                total_branches=sum(r['branches'] for r in samples),
                total_policies=sum(r['policies'] for r in samples),
                total_flush_policies=sum(r['flush_policies'] for r in samples),
                total_terminal_paths=sum(r['terminal_paths'] for r in samples),
                reserve_mib=max((r['reserve_mib'] or 0 for r in samples),default=0),
                free_mib_min=min((r['search']['free_mib'] for r in samples if 'free_mib' in r['search']),default=None),
                gpu_calls=sum(r['paths']>0 for r in samples))


def benchmark(configs,repeat):
    # A single fresh process and CUDA context. Distinguish warm tree
    # initialization, previously unseen positions and steady-state repeats.
    start=perf_counter()
    if gpu_tree._gpu is None:
        gpu_tree._gpu=gpu_tree.Tree()
    setup=(perf_counter()-start)*1000
    warm=decision(dict(name='warm',board=Board(hand=parse('2345p345s246m1345z'),left=65).public()))
    first=[decision(c) for c in configs]
    for c,v in zip(configs,first):
        print(c['name'],v['top'],v['ms'],v['branches'],v['paths'],flush=True)
    all_runs=[[] for c in configs]
    rng=np.random.default_rng(20261228)
    for _ in range(repeat):
        for j in rng.permutation(len(configs)):
            run=decision(configs[j])
            run.pop('scores')
            all_runs[j].append(run)
    hot=[s for runs in all_runs for s in runs]
    data=[]
    for c,one,runs in zip(configs,first,all_runs):
        data.append(dict(**c, first=one, **summarize(runs), runs=runs,
                         choices=dict(Counter(s['top'] for s in runs))))
    cache={key:int(pair[1]) for key,pair in gpu_tree._gpu.buffers.items()}
    return dict(device=gpu_tree._gpu.name, init_ms=round(setup,3), warmup_ms=warm['ms'],cache_bytes=cache,
                first=summarize(first), repeats=repeat, hot=summarize(hot),cases=data)


def report():
    base,base_hash=baseline()
    versions=[('基线',base)]
    if (OUT/'gpu_new.json').exists():
        versions.append(('新版',json.loads((OUT/'gpu_new.json').read_text('utf-8'))))
    a=versions[0][1]
    total=len(a['cases'])
    lines=['# 显卡策略对照','',
           f"在 {a['device']} 上，每版先预热一次，然后依次计算 {total} 个局面。"
           f"随后按固定随机顺序交错复测 {a['repeats']} 轮，每个局面每轮只测一次。"
           "计时从进入攻守策略到拿到全部候选方案，不包含读屏、动画、窗口消息或客户端响应。",'']
    if len(versions)>1:
        z=versions[1][1]
        if z['base_sha256']!=base_hash:raise ValueError('基线版本不一致，停止比较')
        assert z['repeats']==a['repeats'] and z['config_order_seed']==a['config_order_seed']
        assert [x['board'] for x in a['cases']]==[x['board'] for x in z['cases']]
        diffs=[(p['name'],p['first']['top'],q['first']['top']) for p,q in zip(a['cases'],z['cases'])
               if p['first']['top']!=q['first']['top']]
        lines += [f"新版在 {total} 个局面中有 **{len(diffs)} 个首选变化**。"
                  f"单轮模拟量达到基线的 {z['first']['total_paths']/a['first']['total_paths']:.2f} 倍，"
                  f"新局面首算中位耗时增加 {z['first']['ms']['median']-a['first']['ms']['median']:.2f} ms，"
                  f"P95 增加 {z['first']['ms']['p95']-a['first']['ms']['p95']:.2f} ms。"
                  "缺少替代打法的真实终局，不能据此推断胜率变化。",'',
                  '| 局面 | 基线 | 新版 |','|---|---|---|']
        lines.extend(f'| {name} | {old} | {new} |' for name,old,new in diffs)
        lines.append('')
    lines += ['## 一次决策耗时','',
              '| 版本 | 测量范围 | 次数 | 中位 ms | P95 ms | 最大 ms | GPU 阶段中位 ms | GPU 阶段 P95 ms | 设备缓冲峰值 MiB |',
              '|---|---|---:|---:|---:|---:|---:|---:|---:|']
    for label,data in versions:
        for key,kind in [('first','新局面首算'),('hot','交错复测')]:
            v=data[key];t=v['ms'];g=v['gpu_ms']
            lines.append(f"| {label} | {kind} | {t['n']} | {t['median']:.2f} | {t['p95']:.2f} | {t['max']:.2f} | "
                         f"{g['median']:.2f} | {g['p95']:.2f} | {v['gpu_mib_max']:.1f} |")
    lines.extend(['','新局面首算更接近实战中的一次换牌。交错复测可命中 CPU 牌型与计分缓存。'
                  'GPU 阶段取自引擎自报，含牌山生成、数据传输、同步和统计，纯精算局面记为零。'
                  '设备缓冲只统计策略显式分配的空间，未计驱动、识牌模型、桌面与其他程序。'
                  '不同时间的后台负载可能影响延迟。',''])
    lines.extend(['## 每轮模拟量与缓存','',
                  '| 版本 | GPU 局面 | 普通分支 | 附加染手策略 | 总策略 | 每策略路径范围 | 总路径 | 其中终局子样本 |',
                  '|---|---:|---:|---:|---:|---:|---:|---:|'])
    for label,d in versions:
        first=d['first']
        trials=[c['first']['trials'] for c in d['cases'] if c['first']['trials']]
        trial_range=f"{min(trials):,}" + (f"–{max(trials):,}" if min(trials)!=max(trials) else '')
        lines.append(f"| {label} | {first['gpu_calls']}/{total} | {first['total_branches']:,} | "
                     f"{first.get('total_flush_policies',0)} | {first.get('total_policies',first['total_branches'])} | "
                     f"{trial_range} | {first['total_paths']:,} | {first.get('total_terminal_paths',0):,} |")
    lines.extend(['','初始化和预热单列，未纳入上面的单次决策统计。',''])
    for label,d in versions:
        lines.append(f"- {label}初始化 {d['init_ms']:.1f} ms，预热 {d['warmup_ms']:.1f} ms。")
    if len(versions)>1:
        gpu=z['hot']
        terms=[s['terminal'] for q in z['cases'] for s in q['first']['scores'] if 'terminal' in s]
        selected=sum(t['route']=='染手' for t in terms)
        buffers=z['cache_bytes']
        tables=sum(buffers[p] for p in ('norm','honors','full_s','full_z'))
        assert round(sum(buffers.values())/2**20,1)==gpu['gpu_mib_max']
        assert sum(q['first']['policies']*q['first']['trials'] for q in z['cases'])==z['first']['total_paths']
        assert sum(q['first']['policies']*q['first']['samples'] for q in z['cases'])==z['first']['total_terminal_paths']
        lines.extend([
            f"- 新版设备缓存中，向听和完成形查表占 {tables/2**20:.2f} MiB，"
            f"其他工作缓冲占 {(sum(buffers.values())-tables)/2**20:.2f} MiB。"
            f"分配时设置 {gpu['reserve_mib']:,} MiB 可用显存下限，"
            f"热测调用前读到的最低余量为 {gpu['free_mib_min']:,} MiB。预留量没有实际分配。",
            f"- 新版每策略取 {min(t['samples'] for t in terms):,}–{max(t['samples'] for t in terms):,} 条路径进一步估算终局，"
            "根据分支数与可用显存调整。总路径是各局面策略数乘每策略路径数后求和。"
            "终局子样本已包含在总路径内。普通分支数通过保留的首听直方图逐项核对。",'',
            '## 染手与终局估值','',
            '新版在首次听牌后比较合法和张、赤五、振听和立直选择，并用对手出牌倾向与中断率估计余局收益。'
            '终局估值与原有预测按听牌子样本数加权，保留了原模型的一部分。'
            '对手行为参数仍属启发估计。','',
            f"新版对 {z['first']['total_flush_policies']} 个候选额外试算染手，其中 {selected} 个候选采用染手路线。"
            '下表只列首选动作包含配对比较的局面。同一动作下，两条路线共用摸牌序列。'
            '差值为染手减常规的终局毛得点扣立直支出后的均值，采用染手要求差值大于 3 点且超过两倍配对标准误。'
            '该阈值是策略选择规则。','',
            '| 局面 | 首选动作 | 采用路线 | 配对差值 / 标准误（点） | 混一色和牌估计 | 清一色和牌估计 |',
            '|---|---|---|---:|---:|---:|'])
        for q in z['cases']:
            r=q['first']
            t=r['scores'][0].get('terminal',{})
            if 'paired_delta' not in t:continue
            lines.append(f"| {q['name']} | {r['top']} | {t['route']} | {t['paired_delta']:+.2f} / {t['paired_se']:.2f} | "
                         f"{t['mixed']:.2%} | {t['pure']:.2%} |")
        lines.extend(['','混一色和清一色两栏按采用路线的全部终局子样本计算，含未和牌的路径。'
                      '它们只反映终局模型的结果，未与原模型加权。','',
                      '## 风牌与暗刻',''])
        winds=[c for q in z['cases'] for c in q['first']['scores'] if c.get('wind_reason')]
        delta_count=sum(abs(c['wind_adjustment'])>1e-8 for c in winds)
        lines += [f"有 {len(winds)} 个候选记录了单张风牌比较理由，实际触发末步改分的有 {delta_count} 个。"
                  '此项仅计排序时的修正，摸牌模拟内部的风牌取舍另行处理。','',
                  '| 局面 | 动作 | 向听 | 有效张 | 毛得点期望 | 排序分 |',
                  '|---|---|---:|---:|---:|---:|']
        for name,discards in [('连风东与客风',('1z','2z','3z','4z')),
                              ('客风北暗刻',('4z',)),('客风南暗刻',('2z',))]:
            r=next(q['first'] for q in z['cases'] if q['name']==name)
            for c in r['scores']:
                if c['discard'] not in discards and c['label']!=r['top']:continue
                lines.append(f"| {name} | {c['label']} | {c['shanten']} | {c['ukeire']} | {c['long_ev']:.2f} | {c['utility']:.2f} |")
        lines.extend(['','东场东家手中的东同时是场风、自风。两种客风暗刻用于核对拆刻的代价。'])
    lines.extend(['','## 逐手结果','',
                  '门清混一色和清一色表示构造样例的候选方向。各版在同一批手牌上独立打分。'
                  '排序分包括和牌偏好等修正，毛得点期望使用余局模型估值。','',
                  '| 局面 | 版本 | 首选 | 选项总数 | 普通分支 / 总策略 | 路径总数 | 复测中位 / P95 ms | 排序分 | 毛得点期望 | 和牌率估计 |',
                  '|---|---|---|---:|---:|---:|---:|---:|---:|---:|'])
    for i in range(total):
        for label,d in versions:
            q=d['cases'][i];r=q['first'];c=r['scores'][0]
            lines.append(f"| {q['name']} | {label} | {r['top']} | {r['candidates']} | {r['branches']} / {r.get('policies',r['branches'])} | {r['paths']:,} | "
                         f"{q['ms']['median']:.2f} / {q['ms']['p95']:.2f} | {c['utility']:.2f} | {c['long_ev']:.2f} | "
                         f"{c['projected_win']:.2%} |")
    lines.extend(['','## 样本和复测口径','',
                  '- 测试使用构造局面，涵盖连风、客风暗刻、门清染手方向、可吃和可碰。'
                  '各版内部不同方案共用摸牌样本。跨版时路径数会变，摸牌序列未逐条配对。'
                  '固定种子重复测试用于评估速度，不提供额外独立对局证据。',
                  '- [基线数据和全部候选](verify/gpu_base.json)保留原始局面、模块校验值、逐次计时与候选分解。'
                  '在项目根目录运行 `python src/gpu_benchmark.py new` 会按基线局面和轮次测试当前版本。'])
    if len(versions)>1:
        lines.append('- [新版数据和全部候选](verify/gpu_new.json)')
    (LIVE/'显卡策略对照.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


def main():
    p=argparse.ArgumentParser()
    p.add_argument('label',choices=['base','new','report'])
    p.add_argument('--repeat',type=int,default=20)
    args=p.parse_args()
    if args.repeat<1:p.error('--repeat must be positive')
    OUT.mkdir(parents=True,exist_ok=True)
    if args.label=='report':
        return report()
    dest=OUT/('gpu_base.json' if args.label=='base' else 'gpu_new.json')
    if args.label=='base':
        if dest.exists():
            raise FileExistsError('保留已有基线 '+str(dest))
        configs=cases()
        base_hash=None
    else:
        base,base_hash=baseline()
        configs=[{key:c[key] for key in ('name','source','board')} for c in base['cases']]
        args.repeat=base['repeats']
    def digest(name):
        folder=MODEL if name.endswith('.npz') else SRC
        return hashlib.sha256((folder/name).read_bytes()).hexdigest()
    hashes={k:digest(k) for k in
        ('engine.py','expectation.py','gpu_tree.py','rollout.cu','payout.cuh','finish.cuh','offense.py',
         'rival_model.py','vram.py','defense.py','actions.py','suit_table.py','suit_distance.npz','suit_finish.npz')}
    result=benchmark(configs,args.repeat)
    assert all(digest(k)==v for k,v in hashes.items()),'策略测量期间改变'
    result['base_sha256']=base_hash
    result.update(source_hashes=hashes, timestamp=datetime.now().astimezone().isoformat(),
                  python=sys.version, np_version=np.__version__, config_order_seed=20261228)
    dest.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(result['first'],result['hot'],flush=True)
    report()


if __name__=='__main__':
    main()
