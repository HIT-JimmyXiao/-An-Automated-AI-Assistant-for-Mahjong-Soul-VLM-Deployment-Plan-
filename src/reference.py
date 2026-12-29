"""Local-only snapshots for a second-screen reader or manual sharing."""
import json, csv, os, io
from pathlib import Path
from datetime import datetime
from engine import *
from actions import kind,label
from paths import ROOT
from i18n import is_en,choose
from game_text import translate as tr,tile_name,player_name,wind_name

def demo():
    return Board(hand=parse('2789m446p123567s2m'),rivers=[parse(v) for v in
        ['756z9p9s9m','53z9p2s6p','8m9p4z4p1z12s','73z8p1z9m389s']],
        melds=[[],[],[parse('789s')],[parse('222z')]],riichi=[False,True,False,False],
        indicators=['6m'],left=43,seat=2,kyoku=1,scores=[25000,24000,25000,25000],sticks=1)

def waits_text(c):
    return '  '.join(tile_name(x['tile'])+'×'+str(x['n']) for x in c['waits'] if x['n']) or choose('无有效进张','No improving tiles')
def caution(c):
    if is_en():
        if c.get('ev') is None:return 'Incomplete melds. Comparing shape only.'
        if c.get('action')=='荣和':return 'Check the in-game Ron button first.'
        if c.get('rinshan'):return 'Draw from the dead wall. Kan dora averaged.'
        if c['furiten']:return 'Discard furiten. Tsumo only.'
        if c['shanten']==0 and not c['ukeire']:return 'No live tsumo. Check yaku and tiles left.'
        if c['shanten']==0 and not c['ron']:return 'No ron waits. Consider riichi if closed.'
        if c['shanten']==0 and c['ron']<c['ukeire']:return 'Some waits lack a yaku for ron.'
        return ''
    if c.get('ev') is None:return '副露未齐 · 只比较牌形'
    if c.get('action')=='荣和':return '先确认游戏内的和牌按钮'
    if c.get('rinshan'):return '先补岭上牌 · 已平均未知杠宝'
    if c['furiten']:return '舍牌振听 · 只能自摸'
    if c['shanten']==0 and not c['ukeire']:return '未见有役自摸机会，核对役种与余牌'
    if c['shanten']==0 and not c['ron']:return '当前无可荣和张 · 门清可考虑立直'
    if c['shanten']==0 and c['ron']<c['ukeire']:return '部分听张无役 · 注意荣和条件'
    return ''
def defense(c):
    return '    '.join(player_name(v['player'])+' '+str(v['index'])+' '+tr(v['why']) for v in c['by_player'])
def ranked_text(c):
    return f"{c['utility']:,.0f}" if 'utility' in c else ev_text(c)
def forecast(c):
    return f"{c['projected_win']:.1%}" if 'utility' in c else win_text(c)
def ev_text(c):
    return '—' if c['ev'] is None else f"{c['ev']:,.1f}"
def win_text(c):
    return '—' if c['ev'] is None else f"{c['win2']:.1%}"
def _preference_lines(c):
    lines=[]
    if c.get('ura_ev'):
        lines.append(choose(f"余局毛期望已含本次立直的预计里宝收益 +{c['ura_ev']:.0f} 点",
                            f"Gross EV includes {c['ura_ev']:.0f} pts from estimated ura dora for declaring riichi now."))
    if 'tempo_bonus' not in c:return lines
    parts=[]
    for key,zh,en in (('win_bonus','和牌','Win'),('tenpai_bonus','听牌','Tenpai'),
                      ('riichi_bonus','立直','Riichi'),('call_bonus','鸣牌提速','Call'),
                      ('feed_penalty','助对手鸣牌','Feeding calls'),('tempo_limit','上限扣减','Cap')):
        value=c.get(key,0.)
        if value:
            if key in ('feed_penalty','tempo_limit'):value=-value
            parts.append(f"{choose(zh,en)} {value:+.0f}")
    if parts:
        lines.append(choose(f"已计入速度偏好 {c['tempo_bonus']:+.0f}（仅排序）",
                            f"Speed preference {c['tempo_bonus']:+.0f} (included in ranking only)"))
        lines.append(' · '.join(parts))
    if c.get('call_pace'):
        lines.append(choose(f"对手副露相对强度 {100*c['call_pace']:.0f}/100",
                            f"Relative opponent call pressure {100*c['call_pace']:.0f}/100"))
    return lines
def detail(c):
    if is_en():return _detail_en(c)
    text=c['label']+'　'+shan_name(c['shanten'])
    if 'utility' in c:
        text+=f"　攻守估值 {ranked_text(c)}\n"+' · '.join(c['routes'])
        text+=f"\n余局和率 {forecast(c)}　和牌均值 {c['projected_value']:,.0f} 点　余局毛期望 {c['long_ev']:.0f} 点"
        text+=f"\n进攻分中含和牌偏好 {c['win_preference']:+.0f}，牌效修正 {c['shape_adjustment']:+.0f}"
        for line in _preference_lines(c):text+='\n'+line
        if c.get('wind_reason'):
            text+=f"\n{c['wind_reason']}，风牌排序修正 {c['wind_adjustment']:+.1f}（已计入牌效）"
        text+=f"\n进攻 {c['attack']:.0f} − 放铳损失 {c['deal_loss']:.0f} × {c['risk_weight']:.0%}"
        if c['deposit']:text+=f" − 立直棒净支出 {c['deposit']:.0f}"
        if c['draw_bonus']:text+=f" ＋ 终盘听牌 {c['draw_bonus']:.0f}"
        if 'gpu_hist' in c:text+=f"\nGPU {sum(c['gpu_hist']):,} 条路径 · {c['gpu_depth']} 摸内牌形听牌 {c['gpu_ready']:.1%}"
        if c.get('terminal'):
            t=c['terminal']
            text+=f"\n{t['route']}策略 · 抽样 {t['samples']:,}，有和牌机会 {t['live']:,} · 计分估计权重 {t['weight']:.0%}"
            text+=f"\n抽样和率 {t['prob']:.2%}，其中荣和 {t['ron']:.2%} · 混一色 {t['mixed']:.2%}，清一色 {t['pure']:.2%}"
            if 'paired_delta' in t:
                text+=f"\n染手相对常规净收益 {t['paired_delta']:+.1f} 点 · 配对标准误 {t['paired_se']:.1f} 点"
            if 'paired_win_delta' in t:
                text+=f"\n染手和率变化 {100*t['paired_win_delta']:+.1f} 个百分点 · 收益门槛上调 {t['paired_win_cost']:.1f} 点"
        for p in c['by_player']:
            text+=f"\n{PLAYERS[p['player']]}　估计放铳 {p['deal_in']:.1%} × {p['cost']:,} 点　{p['why']}"
    text+='\n两摸期望 '+ev_text(c)+' 点'
    if c['ev'] is not None:
        text+=f"\n自摸 {c['tsumo2']:.2%}，贡献 {c['ev_tsumo']:.2f} 点\n荣和 {c['ron2']:.2%}，贡献 {c['ev_ron']:.2f} 点"
    text+=f"\n两摸听牌 {c['ready2']:.2%}　期末平均向听 {c['expected_shanten']:.3f}"
    return '\n'.join(z for z in [text,waits_text(c),defense(c) if 'utility' not in c else '',caution(c)] if z)
def _detail_en(c):
    lines=[tr(c['label'])+'  ·  '+tr(shan_name(c['shanten']))]
    if 'utility' in c:
        lines.append(f"Net score {ranked_text(c)}  ·  "+' · '.join(map(tr,c['routes'])))
        lines.append(f"Win chance {forecast(c)}  ·  Average win {c['projected_value']:,.0f} pts  ·  Gross EV {c['long_ev']:.0f} pts")
        lines.append(f"Attack includes win preference {c['win_preference']:+.0f} and shape adjustment {c['shape_adjustment']:+.0f}")
        lines.extend(_preference_lines(c))
        if c.get('wind_reason'):
            lines.append(tr(c['wind_reason'])+f" Wind adjustment {c['wind_adjustment']:+.1f} included in shape.")
        calc=f"Attack {c['attack']:.0f} − deal-in loss {c['deal_loss']:.0f} × {c['risk_weight']:.0%}"
        if c['deposit']:calc+=f" − net riichi cost {c['deposit']:.0f}"
        if c['draw_bonus']:calc+=f" + late tenpai bonus {c['draw_bonus']:.0f}"
        lines.append(calc)
        if 'gpu_hist' in c:
            lines.append(f"GPU {sum(c['gpu_hist']):,} paths  ·  Tenpai within {c['gpu_depth']} draws {c['gpu_ready']:.1%}")
        t=c.get('terminal')
        if t:
            lines.append(f"{tr(t['route'])} strategy  ·  {t['samples']:,} samples  ·  {t['live']:,} live  ·  Scoring weight {t['weight']:.0%}")
            lines.append(f"Sample win rate {t['prob']:.2%}  ·  Ron {t['ron']:.2%}  ·  Half flush {t['mixed']:.2%}  ·  Full flush {t['pure']:.2%}")
            if 'paired_delta' in t:
                lines.append(f"Flush vs. standard {t['paired_delta']:+.1f} pts  ·  Paired standard error {t['paired_se']:.1f} pts")
            if 'paired_win_delta' in t:
                lines.append(f"Flush win chance {100*t['paired_win_delta']:+.1f} percentage points vs. standard  ·  Extra gain required {t['paired_win_cost']:.1f} pts")
        for p in c['by_player']:
            lines.append(f"{player_name(p['player'])}  ·  Deal-in {p['deal_in']:.1%} × {p['cost']:,} pts  ·  {tr(p['why'])}")
    lines.append(f"Two-draw EV {ev_text(c)} pts")
    if c['ev'] is not None:
        lines.append(f"Tsumo {c['tsumo2']:.2%} ({c['ev_tsumo']:.2f} pts)  ·  Ron {c['ron2']:.2%} ({c['ev_ron']:.2f} pts)")
    lines.append(f"Tenpai in two draws {c['ready2']:.2%}  ·  Mean final shanten {c['expected_shanten']:.3f}")
    lines.append(waits_text(c))
    if 'utility' not in c:lines.append(defense(c))
    lines.append(caution(c))
    return '\n'.join(filter(None,lines))


def _info_en(b,r,style,src,stamp):
    def tiles(seq):return ' '.join(map(tile_name,seq)) or '—'
    lines=['# Mahjong Soul · Four-player riichi',f'{tr(src)} · {stamp} · {tr(style)}',
           'Ignore this snapshot after five seconds or if the table changes.' if src=='实时'
           else 'This is a static snapshot of the table.', '',
           f"{wind_name(b.round)} {b.kyoku or 'round'} · Seat {wind_name(b.seat)} · Wall {b.left if b.left>=0 else 'unknown'} · Honba {b.honba} · Riichi sticks {b.sticks}",
           'Hand  '+tiles(b.hand),'Indicators  '+tiles(b.indicators)+'  ·  Dora  '+tiles(map(dora,b.indicators)),'']
    for p in range(4):
        tag=f'{player_name(p)} ({wind_name((b.seat+p)%4)})'
        if b.riichi[p]:tag+=' · Riichi'
        if b.scores:tag+=f' · {b.scores[p]:,} pts'
        melds=' / '.join(tr(kind(g,b.ankans[p])+label(g)) for g in b.melds[p]) or '—'
        line=f'- {tag} · River {tiles(b.rivers[p])} · Melds {melds}'
        if b.taken[p]:line+=' · Called away '+tiles(b.taken[p])
        lines.append(line)
    lines+=['','## Decision',tr(r['status']) or 'Ranked by expected points']
    if 'search' in r:
        s=r['search']
        lines.append('Evaluation  '+tr(s['device'])+(f" · {s['policies']} policies × {s['trials']:,} paths, {s['samples']:,} scoring samples per policy · {s['ms']} ms" if s.get('trials') else ''))
    if b.incoming>0:lines.append(f'Offer  {player_name(b.incoming)} discarded {tile_name(b.rivers[b.incoming][-1])}')
    lines.extend(tr(x['text']) for x in b.events)
    lines.extend('Note  '+tr(v) for v in r.get('notes',[]))
    if r.get('endgame'):lines.append('Fewer than eight tiles remain. You may have fewer draws than estimated.')
    if r.get('best'):
        for j,c in enumerate(r['options'] if b.incoming>0 else r['options'][:5]):
            lines.append(f"- {tr(c['label'])} · {tr(shan_name(c['shanten']))} · Two-draw EV {ev_text(c)} pts · Ukeire {c['ukeire']}/{r['unseen']} · Win in two draws {win_text(c)} · Risk {c['risk'] if c['discard'] else '—'}")
            if 'utility' in c:
                lines.append(f"  - Net score {ranked_text(c)} · Win chance {forecast(c)} · Average win {c['projected_value']:,.0f} pts · Expected deal-in loss {c['deal_loss']:.0f} pts · "+', '.join(map(tr,c['routes'])))
                if j==0:lines.extend('  - '+line for line in _preference_lines(c))
            if c['ev'] is not None:lines.append(f"  - Tsumo {c['tsumo2']:.2%} ({c['ev_tsumo']:.2f} pts) · Ron {c['ron2']:.2%} ({c['ev_ron']:.2f} pts)")
            if j==0:
                lines+=['  - Improving tiles  '+waits_text(c)]
                if defense(c):lines+=['  - '+defense(c)]
                if caution(c):lines+=['  - '+caution(c)]
                if c['value'] and not c['rinshan']:lines.append(f"  - Mean valid tsumo {c['value']} pts, excluding ura dora")
    lines+=['','## Unseen tiles']
    for l,u in [(0,9),(9,18),(18,27),(27,34)]:
        lines.append('- '+'  '.join(f"{tile_name(x['tile'])} × {x['left']}" for x in r['stock'][l:u]))
    lines+=['','Unseen tiles include concealed hands, the live wall and the dead wall. The two-draw baseline assumes opponents discard each draw. Tsumo mode ignores future ron. The balanced score combines gross hand EV and two-draw EV, subtracts weighted deal-in losses and net riichi costs, and includes late tenpai. Risk and win estimates have not been calibrated against match records.']
    return '\n'.join(lines)+'\n'


def info_text(b,r,style,src,stamp):
    if is_en():return _info_en(b,r,style,src,stamp)
    lines=['# 雀魂四人日麻参考',f'{src} · {stamp} · {style}']
    if src=='实时':lines.append('超过 5 秒或画面不一致时，请忽略这份快照。')
    else:lines.append('这是静态快照，不代表当前实局。')
    current=HONORS[b.round]+(str(b.kyoku)+'局' if b.kyoku else '场')
    lines+=['',f'{current} · 自风{HONORS[b.seat]} · 余牌 {b.left if b.left>=0 else "未知"} · {b.honba} 本场 · {b.sticks} 根供托',
        '手牌　'+pretty(b.hand),'指示牌　'+pretty(b.indicators)+'　宝牌　'+pretty(map(dora,b.indicators)),'']
    for p in range(4):
        tag=PLAYERS[p]+'（'+HONORS[(b.seat+p)%4]+'）'+(' 已立直' if b.riichi[p] else '')
        if b.scores:tag+=' '+str(b.scores[p])+' 点'
        line='- '+tag+'　牌河 '+pretty(b.rivers[p])+'　副露 '+(' / '.join(kind(g,b.ankans[p])+label(g) for g in b.melds[p]) or '—')
        if b.taken[p]:line+='　已被鸣走 '+pretty(b.taken[p])
        lines.append(line)
    lines+=['','## 选择依据',r['status'] or '按期望得点从高到低排序']
    if 'search' in r:
        s=r['search']
        lines.append('决策计算　'+s['device']+(f" · {s['policies']} 条策略，每条 {s['trials']:,} 条路径，计分抽样 {s['samples']:,} · {s['ms']} ms" if s.get('trials') else ''))
    if b.incoming>0:lines.append('当前来牌　'+PLAYERS[b.incoming]+'打出'+title(b.rivers[b.incoming][-1]))
    lines.extend(x['text'] for x in b.events)
    lines.extend('请留意　'+v for v in r.get('notes',[]))
    if r.get('endgame'):lines.append('牌墙不足八张，可能没有足够的自摸轮次。')
    if r.get('best'):
        for j,c in enumerate(r['options'] if b.incoming>0 else r['options'][:5]):
            lines.append(f"- {c['label']} · {shan_name(c['shanten'])} · 两摸期望 {ev_text(c)} 点 · 有效 {c['ukeire']}/{r['unseen']} · 两摸内和牌 {win_text(c)} · 危险指数 {c['risk'] if c['discard'] else '—'}")
            if 'utility' in c:
                lines.append(f"  - 攻守估值 {ranked_text(c)} · 余局和率 {forecast(c)} · 和牌均值 {c['projected_value']:,.0f} · 单次放铳损失期望 {c['deal_loss']:.0f} · "+'、'.join(c['routes']))
                if j==0:lines.extend('  - '+line for line in _preference_lines(c))
            if c['ev'] is not None:lines.append(f"  - 自摸 {c['tsumo2']:.2%}（{c['ev_tsumo']:.2f} 点） · 荣和 {c['ron2']:.2%}（{c['ev_ron']:.2f} 点）")
            if j==0:
                lines+=['  - 有效牌　'+waits_text(c)]
                if defense(c):lines+=['  - '+defense(c)]
                if caution(c):lines+=['  - '+caution(c)]
                if c['value'] and not c['rinshan']:lines+=['  - 有效自摸平均约 '+str(c['value'])+' 点，未计里宝牌']
    lines+=['','## 各牌未见张数']
    for l,u in [(0,9),(9,18),(18,27),(27,34)]:
        lines.append('- '+'　'.join(title(x['tile'])+str(x['left']) for x in r['stock'][l:u]))
    lines+=['','未见包括他家暗手、活牌墙、王牌。两摸基线假设三家摸切，自摸模式忽略未来荣和。攻守估值融合余局收益与两摸基线，扣除加权放铳损失及立直棒净支出，并考虑终盘听牌。风险和余局概率均为模型估计，尚未用实战牌谱校准。']
    return '\n'.join(lines)+'\n'

class Writer:
    def __init__(self,folder=None):
        self.folder=Path(folder or ROOT/'live')
        self.folder.mkdir(exist_ok=True,parents=True)
        self.last='';self.csv_last='';self.error=''
    def put(self,name,data,encoding='utf-8'):
        target=self.folder/name
        temp=target.with_suffix(target.suffix+'.tmp')
        temp.write_text(data,encoding=encoding)
        os.replace(temp,target)
    def publish(self,src,b=None,r=None,style='期望得点'):
        stamp=datetime.now().astimezone().isoformat(timespec='seconds')
        self.error=''
        ok=bool(b and r and not r.get('error'))
        state=dict(source=src,time=stamp,live=bool(ok and src=='实时'),ttl_seconds=5 if src=='实时' else 0,style=style)
        self.last=info_text(b,r,style,src,stamp) if ok else choose(f'# 雀魂四人日麻参考\n\n{stamp}　{src}。没有当前可用建议。\n',
            f'# Mahjong Soul · Four-player riichi\n\n{stamp} · {tr(src)}. No advice available.\n')
        if ok:state.update(board=b.public(),analysis=r,lowest_tile_score=b.confidence)
        try:
            self.put('state.json',json.dumps(state,ensure_ascii=False,indent=2))
            self.put('snapshot.md',self.last)
            if ok and self.csv_last!=(b.signature(),src,is_en()):
                s=io.StringIO(newline='')
                w=csv.writer(s,lineterminator='\n')
                w.writerow(choose(['牌','牌码','手牌','自家河','下家河','对家河','上家河','副露合计','指示牌','未见','来源','快照时间'],
                    ['Tile','Code','Hand','Your river','Right river','Across river','Left river','Melds','Indicators','Unseen','Source','Timestamp']))
                river=[counts(v) for v in b.rivers]
                for i,x in enumerate(r['stock']):
                    w.writerow([tile_name(x['tile'],True),x['tile'],x['hand'],*[p[i] for p in river],x['meld'],x['indicator'],x['left'],tr(src),stamp])
                self.put(choose('牌表.csv','tiles.csv'),s.getvalue(),'utf-8-sig')
                s=io.StringIO(newline='');w=csv.writer(s,lineterminator='\n')
                w.writerow(choose(['座位','座风','本家已知顺序','牌','牌码','去向','来源','快照时间'],
                    ['Player','Seat wind','Known order','Tile','Code','Status','Source','Timestamp']))
                for i in range(4):
                    seen=b.history[i] or [(t,False) for t in b.rivers[i]]
                    for seq,(t,called) in enumerate(seen,1):
                        w.writerow([player_name(i),wind_name((b.seat+i)%4),seq,tile_name(t,True),t,choose('被鸣走','Called away') if called else choose('在河','In river'),tr(src),stamp])
                    if not b.history[i]:
                        for t in b.taken[i]:
                            w.writerow([player_name(i),wind_name((b.seat+i)%4),tr('未知'),tile_name(t,True),t,choose('被鸣走','Called away'),tr(src),stamp])
                self.put(choose('牌河记录.csv','discards.csv'),s.getvalue(),'utf-8-sig')
                self.csv_last=(b.signature(),src,is_en())
        except OSError as e:self.error=choose('快照写入失败，检查文件是否被占用 · ','Snapshot write failed. Check whether the file is open · ')+str(e.filename or '')
