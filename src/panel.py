"""Vector-drawn second-screen panel. The table window itself remains untouched."""
from PyQt5.QtCore import Qt,QRectF,QSize,QPointF
from PyQt5.QtGui import QFont,QPainter,QColor,QPen,QFontMetricsF
from PyQt5.QtWidgets import QWidget,QToolTip
from engine import *
from reference import caution,waits_text,defense,ev_text,win_text,detail,ranked_text,forecast
from actions import label,kind
from i18n import is_en,choose
from game_text import translate as tr,tile_name,player_name,wind_name
_COPY={
    '出牌建议':'Suggested play','读牌状态':'Table reader','两摸内和牌':'Win in 2 draws',
    '两摸听牌':'Tenpai in 2','期末平均向听':'Mean shanten','攻守估值':'Net score',
    '余局和率':'Win chance','和牌均值':'Average win','等待牌桌':'Waiting for table',
    '待确认':'Checking table','暂不提供建议':'No advice available',
    '点「校对」可手动录入或修正':'Use the editor to enter or correct tiles.',
    '请以游戏内显示的役种与点数为准':'Check the yaku and score in the game.',
    '候选比较':'Options','按攻守估值排序    /    悬停查看役种、收益和放铳损失':
        'Ranked by net score    /    Hover for yaku, EV and deal-in losses',
    '按两摸期望排序    /    悬停看明细':'Ranked by two-draw EV    /    Hover for details',
    '操作与后续弃牌':'Move and discard','向听':'Shanten','有效 / 未见':'Live / unseen',
    '和牌率':'Win rate','估值 ↓':'Score ↓','期望点 ↓':'EV ↓','危险':'Risk',
    '摸牌后可比较最多四种选择':'Up to four moves appear after your draw.',
    '和牌形已成立，请确认自摸':'Complete hand. Check for tsumo.',
    '有效牌':'Ukeire','四家牌河':'Discards','未见牌表':'Unseen tiles',
    '从左到右按出牌顺序排列    /    框内为副露':'Discards run left to right. Boxes show melds.',
    '每格为牌名和未见张数    ·    绿色底为有效牌    ·    悬停查看去向':
        'Green marks improving tiles. Hover for a breakdown of visible copies.',
    '风牌  ·  三元牌':'Winds  ·  Dragons',
}
BG='#0e151e';CARD='#182330';RULE='#2b3a49';TEXT='#f1f5f9';SOFT='#a7b8c9';QUIET='#7f97ad'
MINT='#6ce0bc';AMBER='#f4c579';CORAL='#ff9587';BLUE='#85bdfa'
SUIT={'m':'#b44038','p':'#215a9d','s':'#087459','z':'#283448'}
TONE={'m':CORAL,'p':BLUE,'s':MINT,'z':'#ccbcfb'}
def risk_color(v):return MINT if v<=28 else AMBER if v<=55 else CORAL
class Panel(QWidget):
    W,H=932,792
    def __init__(self):
        super().__init__();self.setMinimumSize(630,535);self.setMouseTracking(True)
        self.b=None;self.report=None;self.note='等待牌局';self.tips=[];self.s=1;self.ox=0;self.oy=0
        self.style='期望得点'
    def sizeHint(self):return QSize(self.W,self.H)
    def show_board(self,b,r,note,style):
        self.b=b;self.report=r;self.note=note;self.style=style;self.update()
    def rect_fill(self,x,y,w,h,c,r=8,border=None):
        self.p.setBrush(QColor(c));self.p.setPen(QPen(QColor(border),1) if border else Qt.NoPen)
        self.p.drawRoundedRect(QRectF(x,y,w,h),r,r)
    def tx(self,x,y,w,h,s,size=14,c=TEXT,bold=False,align='l',elide=True):
        f=QFont(choose('Microsoft YaHei UI','Segoe UI'));f.setPixelSize(size);f.setWeight(QFont.DemiBold if bold else QFont.Normal)
        self.p.setFont(f);self.p.setPen(QColor(c))
        s=str(s)
        if is_en():
            s=_COPY[s] if s in _COPY else tr(s)
            if elide and size>11:
                advance=QFontMetricsF(f).horizontalAdvance(s)
                if advance>w:
                    f.setPixelSize(max(11 if size<20 else 16,int(size*w/advance)))
                    self.p.setFont(f)
        if elide:
            fm=QFontMetricsF(f)
            if fm.horizontalAdvance(s)>w:
                self.tips.append((QRectF(x,y,w,h),s))
                s=fm.elidedText(s,Qt.ElideRight,int(w))
        self.p.drawText(QRectF(x,y,w,h),Qt.AlignVCenter|{'l':Qt.AlignLeft,'c':Qt.AlignHCenter,'r':Qt.AlignRight}[align]|Qt.TextSingleLine,s)
    def tile(self,x,y,t,w=24,h=32,selected=False):
        bg='#ffdb93' if selected else '#eff1ec'
        self.rect_fill(x,y+2,w,h,'#bd9149' if selected else '#8d9fa7',3)
        self.rect_fill(x,y,w,h,bg,3)
        if t not in INDEX:return
        s=t[1];col=SUIT[s]
        if s=='z':
            col={'6z':'#087459','7z':'#b44038'}.get(t,col)
            face=choose(title(t),('E','S','W','N','Wh','G','R')[int(t[0])-1])
            self.tx(x,y,w,h,face,round(min(h*.52,w*(.52 if len(face)>1 else .77))),col,True,'c',False)
        else:
            self.tx(x,y-1,w,h*.6,'5' if t[0]=='0' else t[0],round(h*.50),col if t[0]!='0' else '#ee2122',True,'c',False)
            self.tx(x,y+h*.50,w,h*.48,choose(dict(m='万',s='索',p='筒')[s],s),round(h*.37),col,True,'c',False)
            if t[0]=='0':self.rect_fill(x+w-6,y+2,4,4,'#f03127',2)
        self.tips.append((QRectF(x,y,w,h+2),tile_name(t,True)+'   '+t))
    def paintEvent(self,ev):
        self.p=QPainter(self);self.p.setRenderHint(QPainter.Antialiasing)
        self.p.setRenderHint(QPainter.TextAntialiasing);self.tips=[]
        self.s=min(self.width()/self.W,self.height()/self.H)
        self.ox=(self.width()-self.s*self.W)/2;self.oy=(self.height()-self.s*self.H)/2
        self.p.translate(self.ox,self.oy);self.p.scale(self.s,self.s)
        try:self.draw()
        finally:self.p.end()
    def draw(self):
        b=self.b or Board();r=self.report or {};c=r.get('best')
        ok=bool(self.report and not r.get('error'))
        smart=bool(c and 'utility' in c)
        self.rect_fill(0,0,351,184,'#153436' if ok else CARD,13,'#285956' if ok else RULE)
        banner=(PLAYERS[b.incoming]+'打出'+title(r['offer'])) if r.get('offer') else ('出牌建议' if ok else '读牌状态')
        if r.get('opening_choice'):banner='九种九牌'
        self.tx(19,10,choose(208,182),24,banner,14,MINT,True)
        self.tx(204,10,127,24,self.style,13,SOFT,False,'r')
        if c:
            action=r.get('opening_choice') or c['label']
            if is_en():
                action=tr(action).replace(' → Discard ',' → ')
                self.tx(16,32,218,55,action,31,TEXT,True)
                self.tx(236,40,97,35,shan_name(c['shanten']),17,MINT,True,'r')
            else:
                self.tx(16,32,231,55,action,22 if len(action)>8 else 28 if len(action)>5 else 33,TEXT,True)
                self.tx(246,40,87,35,shan_name(c['shanten']),19,MINT,True,'r')
            self.rect_fill(19,91,312,1,'#345254',0)
            metrics=[('期望得点',ev_text(c)),('两摸内和牌',win_text(c)),('两摸听牌',f"{c['ready2']:.1%}")]
            if not c['ev']:metrics[2]=('期末平均向听',f"{c['expected_shanten']:.2f}")
            if smart:metrics=[('攻守估值',ranked_text(c)),('余局和率',forecast(c)),('和牌均值',f"{c['projected_value']:,.0f}")]
            for j,(name,value) in enumerate(metrics):
                self.tx(16+j*108,98,100,22,name,12,SOFT)
                self.tx(16+j*108,119,99,30,value,19,TEXT,True)
            msg=caution(c) or (r.get('status') if not c['ev'] else '') or f"自摸 {c['tsumo2']:.1%}   ·   荣和 {c['ron2']:.1%}   ·   进张 {c['chance']:.1%}"
            if is_en() and not caution(c) and c['ev']:
                msg=f"Tsumo {c['tsumo2']:.1%}  ·  Ron {c['ron2']:.1%}  ·  Improve {c['chance']:.1%}"
            if smart:msg=caution(c) or r['status']
            if r.get('opening_choice'):msg='若继续对局，'+c['label']+' · 上方数值按继续打牌估计'
            if is_en() and r.get('opening_choice'):msg='If continuing, '+tr(c['label'])+' · estimates above'
            self.tx(17,152,316,23,msg,13,AMBER if caution(c) or r.get('endgame') else SOFT)
            self.tips.append((QRectF(0,0,351,184),detail(c)))
        else:
            lbl='可自摸' if r.get('win') else '等待牌桌' if not self.b else '待确认'
            self.tx(18,37,308,44,lbl,27,TEXT,True)
            self.tx(18,86,315,28,r.get('status') or self.note or '暂不提供建议',15,AMBER if not ok else MINT)
            self.tx(18,130,315,26,'点「校对」可手动录入或修正' if not ok else '请以游戏内显示的役种与点数为准',13,SOFT)
        self.rect_fill(363,0,569,184,CARD,13,RULE)
        self.tx(381,9,177,25,'候选比较',15,TEXT,True)
        self.tx(510,9,404,25,'按攻守估值排序    /    悬停查看役种、收益和放铳损失' if smart else '按两摸期望排序    /    悬停看明细',12,SOFT,False,'r')
        widths=choose([176,66,77,75,86,52],[156,76,85,78,81,56])
        x=381
        for w,name in zip(widths,['操作与后续弃牌','向听','有效 / 未见','余局和率' if smart else '和牌率','估值 ↓' if smart else '期望点 ↓','危险']):
            self.tx(x,36,w,22,name,12,SOFT,False,'l' if x==381 else 'c');x+=w
        opts=r.get('options',[]) if ok else []
        if not opts:self.tx(381,78,530,50,'摸牌后可比较最多四种选择' if not r.get('win') else '和牌形已成立，请确认自摸',15,QUIET,False,'c')
        for j,q in enumerate(opts[:4]):
            y=61+29*j;x=381
            if j==0:self.rect_fill(375,y,545,28,'#213c41',6)
            vals=[q['label'],shan_name(q['shanten']),f"{q['ukeire']} / {r['unseen']}",forecast(q),ranked_text(q),str(q['risk']) if q['discard'] else '—']
            if is_en():vals[0]=tr(vals[0]).replace(' → Discard ',' → ')
            for k,(w,v) in enumerate(zip(widths,vals)):
                col=risk_color(q['risk']) if k==5 else MINT if j==0 else TEXT
                self.tx(x,y,w,27,v,14,col,j==0,'l' if k==0 else 'c');x+=w
            self.tips.append((QRectF(370,y,554,28),detail(q)))
        self.rect_fill(0,196,932,119,CARD,12,RULE)
        self.tx(18,207,71,29,'手牌',15,TEXT,True)
        self.tx(18,235,71,22,(str(len(b.hand))+choose(' 张',' tiles')) if b.hand else '—',13,SOFT)
        marked=False
        for j,t in reversed(list(enumerate(b.hand))):
            sel=bool(c and c['discard']==t and not marked)
            if sel:marked=True
            gap=10 if j==len(b.hand)-1 and len(b.hand)%3==2 else 0
            self.tile(85+j*39+gap,208,t,35,47,sel)
        round_text=HONORS[b.round]+(str(b.kyoku)+'局' if b.kyoku else '场')
        summary=f'{round_text}    自风 {HONORS[b.seat]}    余牌 {b.left if b.left>=0 else "—"}' if self.b else '场风    自风    余牌'
        counters=(f'{b.honba} 本场  {b.sticks} 供托   ' if self.b else '')
        bonus=[dora(t) for t in b.indicators if t in INDEX]
        if is_en():
            summary=(f'{wind_name(b.round)} {b.kyoku or "round"}   ·   Seat {wind_name(b.seat)}   ·   Wall {b.left if b.left>=0 else "—"}'
                     if self.b else 'Round   ·   Seat   ·   Wall')
            counters=(f'Honba {b.honba}   Sticks {b.sticks}   ' if self.b else '')
        self.tx(666,205,248,26,summary,15,TEXT,True,'r')
        self.tx(645,234,269,24,counters+choose('宝牌  ','Dora  ')+(' '.join(map(tile_name,bonus)) or '—'),13,AMBER,False,'r')
        self.tx(18,270,66,31,'有效牌',14,SOFT)
        if c:
            waits_line=waits_text(c)
            self.tx(85,270,829,31,waits_line,14 if len(waits_line)<79 else 12,MINT,True)
        else:self.tx(85,270,829,31,'—',14,QUIET)
        self.rect_fill(0,327,932,229,CARD,12,RULE)
        self.tx(18,336,163,28,'四家牌河',15,TEXT,True)
        risk=choose('切'+title(c['discard'])+'的危险指数','Risk on '+tile_name(c['discard'])) if c and c['by_player'] else ''
        self.tx(164,336,745,28,(risk+'    '+defense(c)) if risk else '从左到右按出牌顺序排列    /    框内为副露',13,SOFT,False,'r')
        for i in range(4):
            y=370+i*45
            if i:self.rect_fill(16,y-6,899,1,RULE,0)
            seat=wind_name((b.seat+i)%4)
            self.tx(18,y,choose(80,60),18 if b.scores else 32,player_name(i)+('  '+seat[:1] if self.b else ''),14,TEXT,True)
            if b.scores:self.tx(18,y+17,65,18,f'{b.scores[i]:,}',12,SOFT)
            if b.riichi[i]:
                self.rect_fill(80,y+5,39,22,'#663b3d',5)
                self.tx(80,y+5,39,22,'立直',12,'#ffc3b3',True,'c')
            elif self.b:self.tx(79,y,40,32,str(len(b.rivers[i]))+choose(' 张',''),12,QUIET,False,'c')
            calls=b.melds[i]
            n=len(b.rivers[i])+sum(map(len,calls))
            step=min(28, (775-32*len(calls))/max(1,n))
            x=132
            if not b.rivers[i]:self.tx(x,y,54,32,'—',14,QUIET)
            for j,t in enumerate(b.rivers[i]):
                self.tile(x,y,t,step-3,32)
                tip=choose(PLAYERS[i]+f'第 {j+1} 张留河牌  '+title(t),f'{player_name(i)} · River tile {j+1} · {tile_name(t,True)}')
                self.tips[-1]=(self.tips[-1][0],tip)
                x+=step
            x=915
            for group in reversed(calls):
                x-=len(group)*step+32
                self.rect_fill(x,y-3,len(group)*step+28,40,'#314657',5,'#66879b')
                op=kind(group,b.ankans[i])
                if is_en():
                    self.tips.append((QRectF(x,y,27,32),tr(op+label(group))))
                    self.tx(x+1,y,25,32,'CK' if op=='暗杠' else tr(op),11,AMBER,True,'c')
                else:self.tx(x+1,y,25,32,op,11 if len(op)>1 else 14,AMBER,True,'c')
                for j,t in enumerate(group):self.tile(x+27+step*j,y,t,step-3,32)
            if b.taken[i]:self.tips.append((QRectF(12,y,115,33),choose('已被鸣走  ','Called away  ')+' '.join(map(tile_name,b.taken[i]))))
        self.rect_fill(0,568,932,224,CARD,12,RULE)
        self.tx(18,578,213,26,'未见牌表',15,TEXT,True)
        self.tx(236,578,676,26,'每格为牌名和未见张数    ·    绿色底为有效牌    ·    悬停查看去向',13,SOFT,False,'r')
        stock=b.stock() if ok else []
        useful={item['tile'] for item in c['waits'] if item['n']} if c else set()
        for i,t in enumerate(TILES):
            row=i//9;col=i%9;x=17+100*col;y=615+43*row
            v=stock[i]['left'] if stock else None
            self.rect_fill(x,y,94,36,'#214941' if t in useful else '#1f2f3f',6,'#367363' if t in useful else None)
            self.tx(x+10,y,43,35,tile_name(t),15,TONE[t[1]] if v!=0 else QUIET,True)
            self.tx(x+55,y,28,35,'—' if v is None else v,18,MINT if t in useful else TEXT if v else QUIET,True,'r')
            if stock:
                d=stock[i]
                tip=choose(f"{title(t)}　未见 {v} / 4\n手牌 {d['hand']}　牌河 {d['river']}　副露 {d['meld']}　指示牌 {d['indicator']}",
                           f"{tile_name(t,True)} · {v} / 4 unseen\nHand {d['hand']}  ·  Rivers {d['river']}  ·  Melds {d['meld']}  ·  Indicators {d['indicator']}")
                self.tips.append((QRectF(x,y,94,36),tip))
        self.tx(719,745,191,32,'风牌  ·  三元牌',13,SOFT,False,'c')
    def mouseMoveEvent(self,e):
        pos=QPointF((e.x()-self.ox)/self.s,(e.y()-self.oy)/self.s)
        for rect,msg in self.tips:
            if rect.contains(pos):
                QToolTip.showText(e.globalPos(),msg,self);return
        QToolTip.hideText()
