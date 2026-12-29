"""Presentation only. Never feed localized strings back to the game engine."""
import re
from i18n import is_en

_PLAYERS = ('自家', '下家', '对家', '上家')
_HONORS = '东南西北白发中'
_NAMES = ('East', 'South', 'West', 'North', 'White', 'Green', 'Red')
_SUITS = {'m': 'Characters', 'p': 'Circles', 's': 'Bamboo'}
_CODES = {'万': 'm', '筒': 'p', '索': 's'}


def player_name(index):
    return ('You', 'Right', 'Across', 'Left')[index] if is_en() else _PLAYERS[index]


def wind_name(index):
    return _NAMES[index] if is_en() else _HONORS[index]


def tile_name(code, full=False):
    """Use standard m/p/s notation in narrow cells and suit names in tooltips."""
    if not is_en():
        from engine import title
        return title(code)
    if not code or not re.fullmatch(r'[0-9][mps]|[1-7]z', code):
        return '?'
    n, suit = code
    if suit == 'z':
        i = int(n) - 1
        suffix = ' wind' if i < 4 else ' dragon'
        return _NAMES[i] + (suffix if full else '')
    rank = 'Red 5' if n == '0' else n
    return rank + (' of ' + _SUITS[suit] if full else suit)


_TEXT = {
    **dict(zip(_HONORS, _NAMES)),
    **dict(zip(_PLAYERS, ('You', 'Right', 'Across', 'Left'))),
    '？': '?', '未知': 'Unknown', '实时': 'Live', '手动': 'Manual', '截图': 'Screenshot',
    '示例': 'Example', '离线': 'Offline', '暂停': 'Paused', '已暂停': 'Paused',
    '正在确认': 'Checking', '已确认': 'Verified', '已关闭': 'Closed', '暂无建议': 'No advice',
    '静态快照': 'Snapshot', '正在读取…': 'Reading…', '等待牌局': 'Waiting for a game',
    '攻守期望': 'Balanced', '期望得点': 'Points EV', '自摸期望': 'Tsumo EV',
    '听牌': 'Tenpai', '和牌形': 'Complete', '待摸': 'Wait', '待摸牌': 'Wait for draw',
    '切牌': 'Discard', '切': 'Discard', '吃': 'Chi', '碰': 'Pon', '杠': 'Kan',
    '大明杠': 'Open kan', '暗杠': 'Closed kan', '加杠': 'Added kan',
    '立直': 'Riichi', '立直选牌': 'Riichi discard', '立直切': 'Riichi discard',
    '跳过': 'Pass', '自摸': 'Tsumo', '荣和': 'Ron', '九种九牌': 'Nine terminals',
    '流局': 'Abortive draw', '跳过流局': 'Continue play', '建议流局': 'Take the draw',
    '已立直': 'Riichi declared', '只考虑合法操作': 'Legal moves only',
    '保留当前手牌': 'Keep this hand', '可自摸': 'Tsumo available',
    '比较鸣牌与跳过': 'Compare calling and passing',
    '计入役种、余巡与放铳风险': 'Yaku, draws left and deal-in risk included',
    '两摸内均为 0 点': 'All two-draw EVs are zero',
    '按期末平均向听排序': 'Ranked by expected shanten',
    '跳过流局，保留国士或快速进张机会': 'Continue for Thirteen Orphans or a fast hand',
    '自家有未补全的副露，仅比较牌形与进张，点数暂缺':
        'Your melds are incomplete. Only shape and improving tiles can be compared.',
    '未找到合法鸣牌，请核对来牌和座位': 'No legal call. Check the discard and seat.',
    '没有合法弃牌，请校对鸣牌': 'No legal discard. Check the call.',
    '可见牌过多，暂不能计算': 'Too many visible tiles to evaluate this hand',
    '七对': 'Seven Pairs', '七对子': 'Seven Pairs', '国士无双': 'Thirteen Orphans',
    '门清': 'Closed hand', '门清立直潜力': 'Riichi potential',
    '门清默听': 'Closed tenpai without riichi', '副露听牌': 'Open tenpai',
    '国士无双缺张已尽': 'No live tiles for Thirteen Orphans',
    '当前无有效和张': 'No live winning tiles', '暂缺可见役种': 'No clear yaku yet',
    '按有役待牌计分': 'Only waits with a yaku count',
    '清一色': 'Full Flush', '混一色': 'Half Flush', '食断': 'Open All Simples',
    '断幺': 'All Simples', '对对和': 'All Triplets', '一气通贯': 'Pure Straight',
    '三色同顺': 'Mixed Triple Sequence', '混全带幺九': 'Half Outside Hand',
    '纯全带幺九': 'Fully Outside Hand', '染手': 'Flush', '常规': 'Standard',
    '现物': 'Genbutsu', '绝张': 'Exhausted', '单骑': 'Pair wait',
    '场风': 'Round wind', '自风': 'Seat wind', '连风': 'Double wind',
    '向听': 'Shanten', '三元': 'Dragons', '明宝': 'Visible dora',
    '万': 'Characters', '筒': 'Circles', '索': 'Bamboo', '赤5': 'Red 5',
    '大厅': 'Lobby', '菜单': 'Menu', '提示': 'Prompt', '段位场': 'Ranked',
    '匹配中': 'Matchmaking', '取消匹配': 'Cancel matchmaking', '等待匹配': 'Waiting for a match',
    '匹配成功': 'Match found', '待核': 'Check', '待校对': 'Check', '雀魂麻将': 'Mahjong Soul',
    '半筋': 'Partial suji', '无筋': 'No suji', '筋': 'Suji', '壁': 'Wall',
    '薄壁': 'Partial wall', '宝牌': 'Dora', '役牌': 'Value honor', '字牌': 'Honor',
    '手牌': 'Hand', '副露': 'Meld', '指示牌': 'Indicator',
    '牌码格式错误，请使用 123m456p789s11z 这样的写法。': 'Use tile notation such as 123m456p789s11z.',
    '必须有四家': 'Four players required', '有未确认的牌，请校对': 'Check unrecognized tiles',
    '等待手牌': 'Waiting for your hand', '风位或余牌无效': 'Invalid wind or wall count',
    '每家最多四组副露': 'At most four melds per player',
    '被鸣牌记录无效': 'Invalid called discard history',
    '立直与明副露冲突，请校对': 'Riichi conflicts with an open hand. Check the melds.',
    '请选择来牌玩家，并把来牌放在该家牌河末尾':
        'Select the discarder and add the offered tile to the end of their river.',
    '暗杠需要完整的四张牌': 'A closed kan requires four matching tiles',
    '副露不完整，请按组校对': 'Check each incomplete meld',
    '手牌与副露数量不符，请校对': 'The hand size does not match the melds',
    '指示牌超过五张': 'More than five dora indicators',
    '赤五重复，请校对': 'Check duplicate red fives',
    '自风待校对': 'Check seat wind', '场风待校对': 'Check round wind',
    '本场未确认，未计加点': 'Honba unknown and excluded',
    '供托未确认，未计加点': 'Riichi sticks unknown and excluded',
    '未读到宝牌指示牌': 'Dora indicator not detected',
    '手牌有遮挡，等待动画结束': 'Hand obscured. Waiting for animation.',
    '可见牌河与余牌不符，按可见张估算': 'Wall count conflicts with rivers. Using visible tiles.',
    '自家牌河按余牌与连续画面校正': 'Own river corrected using the wall count and consecutive frames',
    '自家牌河': 'Own discard row',
    '杠与指示牌数待核': 'Check kan and indicator counts',
    '识别到多余副露，按实际手牌数过滤': 'Extra melds removed based on hand size',
    '重复赤五待核，按普通五计': 'Duplicate red five counted as a regular five',
    '吃牌按钮推断来牌，核对上家最后一张': 'Chi prompt detected. Check the last discard on the left.',
    '操作提示被遮挡，可在校对中指定来牌': 'Prompt obscured. Set the offered tile in the editor.',
    '由手牌变化和来牌还原自家副露': 'Your meld was inferred from the hand change and discard',
    '等待居中的游戏画面': 'Waiting for the game view to center',
    '窗口留边尚未稳定': 'Window margins are changing',
    '牌桌已最小化': 'Table minimized', '点「转到后台」可在屏幕外继续': 'Use background mode to keep playing',
    '等待独立牌桌': 'Waiting for the table window',
    '请将牌桌放大至至少 930 × 500': 'Enlarge the table to at least 930 × 500',
    '请点「打开独立牌桌」': 'Open the table window',
    '等待雀魂窗口': 'Waiting for Mahjong Soul', '请让左屏牌桌保持可见': 'Keep the table visible on the left screen',
    '独立牌桌画面空白，等待渲染': 'Table is blank. Waiting for the view to render.',
    '牌桌被遮住': 'Table obscured', '请移开正中或手牌上的窗口': 'Move windows covering the center or your hand',
    '未看到手牌': 'No hand visible', '手牌未稳定': 'Hand is changing',
    '等待发牌或动画结束': 'Waiting for the deal or animation to finish',
    '等待牌桌动画结束': 'Waiting for the table animation to finish',
    '读取图片失败': 'Cannot read the image', '请选择完整的游戏截图': 'Select a full game screenshot',
    '正在加载本地识别模型…': 'Loading the local recognition model…',
    '牌面变化': 'Hand changed', '等待第二帧确认': 'Checking a second frame',
    '推理耗时较长': 'Analysis took too long', '重新确认画面': 'Checking the screen again',
    '等待复核': 'Waiting for verification', '正在重试': 'Retrying', '分析失败': 'Analysis failed',
    '画面已超时，等待重新确认': 'Frame expired. Waiting for a fresh reading.',
    '已暂停 · 点击开始读屏或打开示例': 'Paused. Start reading or open the example.',
    '精算': 'Exact evaluation', '牌形': 'Hand shape', '仅 CPU 模式': 'CPU only',
    '可用显存变化，暂用 CPU': 'Available GPU memory changed. Using CPU.',
    '显存余量不足': 'Insufficient free GPU memory',
    '决策树留出显存，暂用 CPU': 'Using CPU to preserve GPU memory',
    '预留 1.5 GiB 显存': 'Reserving 1.5 GiB of GPU memory', 'CPU 估算': 'CPU estimate',
    'GPU 终局概率待复核': 'GPU win probabilities need verification',
    'GPU 与 CPU 根节点向听不符': 'GPU and CPU disagree on initial shanten',
    '未见牌不足': 'Too few unseen tiles',
    '四组固定面子应由听牌精算处理': 'Use exact tenpai evaluation for four fixed sets',
    '等待读清手牌、风位与余牌': 'Checking the hand, winds and tiles left',
    '等待自摸按钮': 'Waiting for Tsumo', '等待荣和按钮': 'Waiting for Ron',
    '等待鸣牌按钮': 'Waiting for a call prompt', '等待合法操作': 'Waiting for a legal move',
    '等待轮到自己': 'Waiting for your turn', '等待识别操作提示': 'Reading the prompt',
    '已立直，等待客户端摸切': 'Riichi declared. Waiting for automatic discards.',
    '跳过操作提示': 'Pass on the prompt', '等待明确的操作': 'Waiting for a clear action',
    '等待识别银之间': 'Looking for the Silver Room', '等待确认银之间': 'Verifying the Silver Room',
    '已跳过，等待新手牌稳定': 'Passed. Waiting for the new hand to settle.',
    '复核操作提示': 'Checking the prompt', '画面已变': 'Screen changed', '未确认': 'Unconfirmed',
    '已识别终局，等待第二帧确认': 'Match results detected. Checking a second frame.',
    '已识别大厅，等待第二帧确认': 'Lobby detected. Checking a second frame.',
    '本场已结束': 'Match complete', '已在大厅': 'In the lobby', '自动打麻将已停止': 'Autoplay stopped',
    '未找到可见的雀魂客户端': 'No visible Mahjong Soul client found',
    '客户端已变更，请重新启用': 'Client changed. Enable autoplay again.',
    '等待菜单变化': 'Waiting for the menu to change', '等待画面变化': 'Waiting for the screen to change',
    '窗口变化，重新识别': 'Window changed. Reading again.',
    '和牌提示已变化，重新识别': 'Win prompt changed. Reading again.',
    '检测到和牌，停止上一步操作': 'Win available. Previous move cancelled.',
    '跳过提示已变化，重新识别': 'Pass prompt changed. Reading again.',
    '手牌或轮次变化，取消重试': 'Hand or turn changed. Retry cancelled.',
    '目标移动，重新识别': 'Target moved. Reading again.', '窗口消息未送达': 'Window did not receive input',
    '已发送': 'Sent', '复核': 'Checking', '立直选牌未确认，重新读桌': 'Riichi discard unconfirmed. Reading again.',
    '等待立直可切牌亮起': 'Waiting for legal riichi discards to light up',
    '等待本场终局': 'Waiting for the end of this match', '不再匹配': 'No more matchmaking',
    '匹配中，等待牌桌': 'Matchmaking. Waiting for the table.',
    '弹窗或交易待核，暂不操作': 'Dialog or transaction detected. Input paused.',
    '对局来源不符': 'Unexpected match type', '结算来源不明确': 'Cannot verify the match result',
    '终局': 'Match over', '结算': 'Results', '最终顺位': 'Final standings', '段位分': 'Rank points',
    '返回大厅': 'Return to lobby', '再来一场': 'Play again', '确认': 'Confirm',
    '确定': 'OK', '继续': 'Continue', '下一步': 'Next', '确认匹配': 'Confirm matchmaking',
    '等待明确的对局结算': 'Waiting for verified match results',
    '牌桌标题可见，等待发牌': 'Table detected. Waiting for the deal.',
    '等待弹窗关闭': 'Waiting for the dialog to close', '房间或模式未确认': 'Room or mode unconfirmed',
    '选择银之间': 'Select Silver Room', '等待段位场房间列表': 'Waiting for the ranked room list',
    '进入段位场': 'Enter ranked play', '等待大厅、结算或发牌': 'Waiting for the lobby, results or deal',
    '等待完整客户区': 'Waiting for a full window view', '本机大厅识别异常': 'Local lobby recognition failed',
    '识别耗时较长，重看大厅': 'Recognition timed out. Checking the lobby again.',
    '等待界面切换': 'Waiting for the next screen', '等待第二帧': 'Checking a second frame',
    '银之间': 'Silver Room', '四人东': '4-player East', '四人南': '4-player South',
    '银之间四人东': 'Silver Room, 4-player East', '银之间四人南': 'Silver Room, 4-player South',
    '等待明确的四人东按钮': 'Waiting for the 4-player East button',
    '等待明确的四人南按钮': 'Waiting for the 4-player South button',
    '仅可选择四人东或四人南': 'Choose 4-player East or South',
}

_SEAT_NOTES = {
    '有明副露，忽略冲突的立直标识': 'open meld conflicts with riichi, ignoring the riichi marker',
    '副露冲突，已排除该组': 'conflicting meld removed',
    '沿用已确认副露': 'using previously confirmed melds',
    '牌河受遮，沿用已确认弃牌': 'river obscured, using confirmed discards',
    '牌河变化，按本帧重新同步': 'river changed, synchronized to this frame',
}
_ROLES = {'三元': 'Dragon', '连风': 'Double wind', '场风': 'Round wind', '自风': 'Seat wind'}
_SET = {'刻': 'triplet', '对': 'pair', '潜力': 'potential', '': ''}
_TILE = r'(?:[东南西北白发中]|(?:赤5|[0-9]{1,3})[万筒索]|？)'


def translate(text: str) -> str:
    """Render a UI label, status, risk explanation or event in the active language."""
    if not is_en() or not text:
        return text
    if text in _TEXT:
        return _TEXT[text]
    if not re.search(r'[\u4e00-\u9fff？]', text):
        return text
    if '·' in text or '→' in text or '\n' in text or '　' in text or '  ' in text:
        return ''.join(part if i % 2 else translate(part.strip())
                       for i,part in enumerate(re.split(r'(\s*[·→]\s*|\n|　+| {2,})', text)))
    for prefix in ('可见超过四张：', 'More than four visible copies of '):
        if text.startswith(prefix):
            return 'More than four visible copies of ' + ', '.join(map(translate, text[len(prefix):].split('、')))
    m = re.fullmatch(r'(赤5|[0-9]{1,3})([万筒索])', text)
    if m:
        return m[1].replace('赤5', 'Red 5') + _CODES[m[2]]
    m = re.fullmatch(r'(连风|自风|场风|三元)([东南西北白发中])(刻|对|潜力)?', text)
    if m:
        return f'{_ROLES[m[1]]} {_TEXT[m[2]]} {_SET[m[3] or ""]}'.rstrip()
    m = re.fullmatch(r'(.+?)还剩 (\d+) 张未见，(.+?)不损失进张', text)
    if m:
        return f'{translate(m[1])} has {m[2]} unseen. {translate(m[3])} preserves ukeire.'
    m = re.fullmatch(r'(清一色|混一色|疑染|疑混一色)([万筒索])', text)
    if m:
        name = {'疑染': 'Possible flush', '疑混一色': 'Possible half flush'}.get(m[1], _TEXT.get(m[1]))
        return f'{name} ({_SUITS[_CODES[m[2]]]})'
    m = re.fullmatch(r'(自家|下家|对家|上家|指示牌|手牌|副露)(.+)', text)
    if m:
        who, event = _TEXT[m[1]], m[2]
        if event in _SEAT_NOTES:
            return f'{who} · {_SEAT_NOTES[event]}'
        if event.startswith('打出'):
            return f'{who} discarded {translate(event[2:])}'
        if event.startswith('疑似暗杠'):
            return f'{who} · Check possible closed kan of {translate(event[4:].split("，")[0])}'
        if event.startswith('副露残缺 '):
            return f'{who} · Incomplete meld {event[5:].split("，")[0]}. Using confirmed tiles.'
        if event.startswith('出现第5张'):
            return f'{who} · Extra copy of {translate(event[5:].split("，")[0])} excluded'
        tile = re.fullmatch(r'第(\d+)张 (.+) 待核',event)
        if tile:
            return f'{who} · Check tile {tile[1]} ({tile[2]})'
        return f'{who} · {translate(event)}'
    m = re.fullmatch(r'(立直切|切|吃|碰|杠|加杠|暗杠|大明杠|荣和)(' + _TILE + ')', text)
    if m:
        return f'{_TEXT[m[1]]} {translate(m[2])}'
    for pattern, template in (
        (r'(\d+) 向听', '{} shanten'), (r'役牌(\d+)番', 'Yakuhai {} han'),
        (r'役牌余(\d+)', 'Value honor, {} unseen'), (r'字牌余(\d+)', 'Honor, {} unseen'),
        (r'明宝(\d+)', '{} visible dora'), (r'重新确认后第 (\d+) 次重试', 'Verified retry #{}'),
        (r'按末张为摸牌估算 (\d+) 点', '{} pts with the last tile as the draw'),
        (r'单牌最低模型分 (.+)', 'Lowest tile confidence {}'),
    ):
        match = re.fullmatch(pattern, text)
        if match:
            return template.format(match[1])
    return text
