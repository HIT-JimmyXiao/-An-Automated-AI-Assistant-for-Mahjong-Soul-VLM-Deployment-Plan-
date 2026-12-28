"""UI strings are translated at presentation boundaries only."""
import re
from PyQt5 import QtWidgets as qt
from i18n import is_en
from game_text import translate

EN = {
    "雀魂读牌台  ·  RiichiDesk": "Mahjong Soul  ·  RiichiDesk",
    "雀魂读牌台": "RiichiDesk",
    "校对与录入  ·  四人日麻": "Edit a four-player hand",
    "万 m　筒 p　索 s　东南西北白发中 1–7z　赤五 0m / 0p / 0s　　例　123m456p789s东东白白": "m characters   p circles   s bamboo   1–7z E S W N white green red   Red fives 0m / 0p / 0s    Example 123m456p789s1155z",
    "手牌": "Hand",
    "宝牌指示牌": "Dora indicators",
    "余牌": "Wall",
    "未知": "Unknown",
    "场风": "Round",
    "自风": "Seat",
    "东": "East",
    "南": "South",
    "西": "West",
    "北": "North",
    "无来牌": "None",
    "下家末张": "Right",
    "对家末张": "Across",
    "上家末张": "Left",
    "可鸣牌": "Offer",
    "本场": "Honba",
    "供托": "Sticks",
    "摸牌填在末尾": "Drawn tile goes last",
    "座位": "Seat",
    "自家": "You",
    "下家": "Right",
    "对家": "Across",
    "上家": "Left",
    "牌河 · 按先后顺序": "Discards in order",
    "明副露 · 各组空格分开": "Melds (space-separated)",
    "被鸣走": "Taken",
    "立直": "Riichi",
    "待吃碰时把来牌填到该家牌河末尾并选来源。已鸣走的牌不再留河。暗杠用 !1111m 表示。": "Put the offered tile last in its owner's river. Remove called tiles from the river. Use !1111m for a closed kan.",
    "保存后分析静态局面，点「开始读屏」可返回实局。": "Save to analyze this hand. Choose Start to return to live reading.",
    "保存并分析": "Analyze hand",
    "取消": "Cancel",
    "请输入完整副露": "Enter a complete meld.",
    "场风自动": "Auto wind",
    "东场": "East round",
    "南场": "South round",
    "西场": "West round",
    "北场": "North round",
    "自动识别东场与南场，延长局可手动指定": "Detect East and South automatically or select the round wind.",
    "攻守期望": "Balanced",
    "期望得点": "Points EV",
    "自摸期望": "Tsumo EV",
    "攻守期望考虑余巡、役种、立直与放铳。期望得点和自摸期望保留原两摸算法供对照。": "Balanced considers remaining turns, yaku, riichi and deal-in risk. Points EV and Tsumo EV look ahead two draws.",
    "开始读屏": "Start",
    "暂停读屏": "Pause",
    "只读可见的雀魂游戏客户区 · 本窗口按空格也可切换": "Read the table. Press Space here to pause or resume.",
    "复制快照": "Copy",
    "复制当前快照到本地剪贴板，由你决定是否粘贴": "Copy a text snapshot to the clipboard.",
    "快照已复制": "Copied",
    "全部方案": "Options",
    "比较所有切牌与每种鸣牌后的合法弃牌": "Compare discards and legal follow-ups to calls.",
    "校对": "Edit",
    "手动输入、改牌和风位": "Enter tiles, edit the board and correct the winds.",
    "读图": "Image",
    "选择裁到游戏客户区的 PNG 或 JPG": "Choose a PNG or JPG of the game window.",
    "示例": "Demo",
    "打开静态演示局面": "Analyze a built-in example without connecting to the game.",
    "规则": "Rules",
    "日麻规则与役种一览": "Riichi rules and yaku",
    "查看牌表文件": "Open output folder",
    "打开当前快照目录和 34 种牌的 CSV 表": "Open the snapshot and tile inventory folder.",
    "银之间 · 四人东": "Silver · East",
    "银之间 · 四人南": "Silver · South",
    "自动打麻将": "Autoplay",
    "仅向独立牌桌内部发送点击，按 F8 停止。Steam 窗口只读。使用违规辅助有账号处罚风险。": "Only the dedicated table accepts clicks. Steam is read-only. Press F8 to stop. Unauthorized assistance may result in account penalties.",
    "打开独立牌桌": "Open table",
    "打开或找回独立牌桌。首次需你在游戏内登录。": "Open or restore the dedicated table. Sign in on first use.",
    "打开或找回独立牌桌": "Open or restore the dedicated table.",
    "转到后台": "Background",
    "将独立窗口移到屏幕外继续渲染。无需留出左屏，点此可恢复。": "Keep rendering offscreen. Click again to restore.",
    "本场结束后停止": "Stop after match",
    "延时停止 · 打完本场，包括连庄和延长局。终局后不再匹配，再点一次取消。": "Play out the entire match, including repeats and extensions. Stop before the next queue. Click again to cancel.",
    "取消预约": "Cancel stop",
    "正在打开…": "Opening…",
    "正在打开或找回独立牌桌…": "Opening or restoring the table…",
    "实时": "Live",
    "截图": "Image",
    "手动": "Manual",
    "离线": "Offline",
    "暂停": "Paused",
    "已暂停 · 点击开始读屏或打开示例": "Paused · Select Start or Demo",
    "正在读取…": "Reading…",
    "打开游戏截图": "Open a table screenshot",
    "图片 (*.png *.jpg *.jpeg *.bmp *.webp)": "Images (*.png *.jpg *.jpeg *.bmp *.webp)",
    "四人日麻  ·  规则与役种": "Four-player riichi · Rules and yaku",
    "显示牌桌": "Show table",
    "取消启动  F8": "Cancel  F8",
    "停止自动  F8": "Stop  F8",
    "本场后停": "Stop after match",
    "自动中": "Autoplay",
    "自动已关闭   ·   段位场使用违规辅助有账号处罚风险": "Autoplay off · Unauthorized play risks account penalties",
    "余局收益与放铳风险为估计值 · 悬停候选看计算明细": "Win rates and deal-in costs are estimates. Hover over a move for details.",
    "原两摸算法 · 未扣放铳损失": "Two-draw model · No deal-in adjustment",
    "已确认": "Confirmed",
    "静态快照": "Snapshot",
    "画面已超时，等待重新确认": "Stale frame. Waiting for a new reading.",
    "核对雀魂窗口…": "Checking the table…",
    "牌桌已更换 · 自动已停止，请重新启用": "Table changed. Restart autoplay to continue.",
    "牌桌已关闭或更换 · 自动已停止": "Table closed or replaced. Autoplay stopped.",
    "牌桌没有就绪，请重新打开": "Table unavailable. Reopen it.",
    "未能打开独立牌桌": "Unable to open the table.",
    "牌桌未就绪，请重试": "Table unavailable. Please retry.",
    "请先打开独立牌桌": "Open the table first.",
    "牌桌未响应，请点「打开独立牌桌」重试": "Table unresponsive. Select Open table to retry.",
    "独立牌桌已打开 · 自动已关闭": "Table ready · Autoplay off",
    "正在打开独立牌桌，请稍候": "Opening the table. Please wait.",
    "独立牌桌未能显示，可能仍在启动或关闭，请稍后重试": "The table may still be opening or closing. Try again shortly.",
    "无法打开独立牌桌：": "Could not open table. ",
    "独立牌桌启动失败，退出码": "Table failed to launch. Exit code ",
    "雀魂读牌台 · 正在关闭…": "RiichiDesk · Closing…",
    "正在关闭读牌台…": "Closing RiichiDesk…",
    "读牌台仍在启动或关闭，请稍后重试。": "RiichiDesk is still opening or closing. Try again shortly.",
    "启动失败，详情见 live\\error.log": "Startup failed. See live/error.log for details.",
    "方案": "Action",
    "估值": "Utility",
    "余局和率": "Win %",
    "和牌均值": "Mean win",
    "两摸期望": "2-draw EV",
    "放铳损失": "Deal-in cost",
    "向听": "Shanten",
    "役种与有效牌": "Yaku and improving tiles",
    "期望点": "EV",
    "自摸 / 点": "Tsumo / pts",
    "荣和 / 点": "Ron / pts",
    "听牌率": "Tenpai %",
    "期末向听": "Final shanten",
    "危险": "Risk",
    "有效牌": "Improving tiles",
    "等待明确的操作": "Waiting for a clear action",
    "等待立直可切牌亮起": "Waiting for available riichi discards",
    "等待读清手牌、风位与余牌": "Checking the hand, winds and wall",
    "等待自摸按钮": "Waiting for Tsumo",
    "等待合法操作": "Waiting for a legal action",
    "等待轮到自己": "Waiting for your turn",
    "等待识别操作提示": "Checking action buttons",
    "跳过流局": "Decline abortive draw",
    "已立直，等待客户端摸切": "Riichi declared. Waiting for auto-discard.",
    "等待识别银之间": "Looking for Silver",
    "已跳过，等待新手牌稳定": "Passed. Waiting for the hand to settle.",
    "未找到可见的雀魂客户端": "No visible game window",
    "客户端已变更，请重新启用": "Game window changed. Restart autoplay.",
    "窗口变化，重新识别": "Window changed. Checking again.",
    "目标移动，重新识别": "Target moved. Checking again.",
    "窗口消息未送达": "The table did not acknowledge the click",
    "立直选牌未确认，重新读桌": "Riichi discard unconfirmed. Reading again.",
    "等待牌桌动画结束": "Waiting for animation",
    "等待本场终局": "Waiting for match end",
    "不再匹配": "No requeue",
    "等待鸣牌按钮": "Waiting for call buttons",
    "九种九牌": "Nine terminals",
    "复核操作提示": "Checking prompt",
    "画面已变": "Screen changed",
    "自动打麻将已停止": "Autoplay stopped",
    "等待菜单变化": "Waiting for menu",
    "等待画面变化": "Waiting for screen update",
    "已发送": "Sent",
    "立直选牌": "Riichi discard",
    "复核": "Checking",
    "等待荣和按钮": "Waiting for Ron",
    "未确认": "Unconfirmed",
    "，等待第二帧确认": " · waiting for a second frame",
    "本场已结束": "Match finished",
    "已在大厅": "In lobby",
    "和牌提示已变化，重新识别": "Win prompt changed. Checking again.",
    "检测到和牌，停止上一步操作": "Win detected. Previous action cancelled.",
    "重新确认后第": "Retry ",
    "次重试": " ",
    "等待确认银之间": "Verifying Silver",
    "已识别": "Detected ",
    "终局": "Match end",
    "跳过提示已变化，重新识别": "Pass prompt changed. Checking again.",
    "跳过操作提示": "Pass",
    "手牌或轮次变化，取消重试": "Hand or turn changed. Retry cancelled.",
    "等待大厅、结算或发牌": "Waiting for lobby, results or deal",
    "匹配中，等待牌桌": "Matching · waiting for table",
    "弹窗或交易待核，暂不操作": "Dialog or transaction requires review",
    "对局来源不符": "Unexpected match",
    "等待明确的对局结算": "Waiting for final results",
    "等待核对终局房间和四家分数": "Checking the final room and all four scores",
    "终局奖励 · 关闭": "Dismiss match rewards",
    "宝匣与羁绊 · 确认": "Confirm chest and bond results",
    "连接异常 · 确认重试": "Connection lost · Retry",
    "自动摸切 · 我回了": "Away mode · Resume play",
    "90 秒未见进展": "No progress for 90 s",
    "牌桌标题可见，等待发牌": "Table found. Waiting for deal.",
    "等待弹窗关闭": "Waiting for dialog to close",
    "等待段位场房间列表": "Waiting for ranked rooms",
    "等待完整客户区": "Waiting for the full game window",
    "识别耗时较长，重看大厅": "Reading timed out. Checking lobby again.",
    "等待界面切换": "Waiting for page change",
    "结算来源不明确": "Unverified result",
    "房间或模式未确认": "Checking room and mode",
    "进入段位场": "Enter ranked",
    "确认匹配": "Confirm match",
    "等待第二帧": "Waiting for second frame",
    "结算": "Results",
    "返回大厅": "Return to lobby",
    "等待明确的": "Looking for ",
    "按钮": " button",
    "选择银之间": "Select Silver",
    "本机大厅识别异常": "Lobby recognition error",
    "再来一场": "Play again",
    "大厅": "Lobby",
    "银之间": "Silver ",
    "四人东": "East",
    "四人南": "South",
    "最终顺位": "Final standings",
    "段位分": "Rank points",
    "确认": "Confirm",
    "确定": "OK",
    "推理耗时较长": "Analysis timed out",
    "重新确认画面": "Refreshing frame",
    "正在加载本地识别模型…": "Loading local recognition model…",
    "正在重试": "Retrying",
    "分析失败": "Analysis failed",
    "读取图片失败": "Image read failed",
    "请选择完整的游戏截图": "Select a full table screenshot",
    "等待复核": "Awaiting verification",
    "牌面变化": "Hand changed",
    "等待第二帧确认": "Waiting for a second frame",
    "等待居中的游戏画面": "Waiting for centered game view",
    "窗口留边尚未稳定": "Checking viewport margins",
    "等待雀魂窗口": "Waiting for Mahjong Soul",
    "请让左屏牌桌保持可见": "Keep the game window visible",
    "未看到手牌": "No hand detected",
    "等待发牌或动画结束": "Waiting for a deal or animation",
    "手牌未稳定": "Waiting for the hand to settle",
    "牌桌已最小化": "Table minimized",
    "点「转到后台」可在屏幕外继续": "Select Background to keep rendering",
    "等待独立牌桌": "Waiting for dedicated table",
    "请将牌桌放大至至少 930 × 500": "Enlarge the game window to at least 930 × 500",
    "请点「打开独立牌桌」": "Select Open table",
    "独立牌桌画面空白，等待渲染": "Waiting for rendering",
    "牌桌被遮住": "Table obstructed",
    "请移开正中或手牌上的窗口": "Uncover the center and hand",
    "独立牌桌暂未响应，等待恢复": "Table unresponsive. Waiting for recovery.",
    "等待牌桌恢复": "Waiting for recovery",
    "牌码格式错误，请使用 123m456p789s11z 这样的写法。": "Invalid tiles. Use compact notation such as 123m456p789s11z.",
    "必须有四家": "Four players required",
    "有未确认的牌，请校对": "Check unknown tiles",
    "等待手牌": "Waiting for the hand",
    "风位或余牌无效": "Invalid wind or wall count",
    "每家最多四组副露": "At most four melds per seat",
    "被鸣牌记录无效": "Check called discards",
    "立直与明副露冲突，请校对": "Riichi requires a closed hand",
    "请选择来牌玩家，并把来牌放在该家牌河末尾": "Choose a player and put the offer at the end of their river",
    "暗杠需要完整的四张牌": "Enter all four tiles of a closed kan",
    "副露不完整，请按组校对": "Check incomplete melds",
    "手牌与副露数量不符，请校对": "Hand size disagrees with meld count",
    "指示牌超过五张": "Too many dora indicators",
    "赤五重复，请校对": "Duplicate red five",
    "可见超过四张：": "More than four visible copies of ",
}

# Only whole phrases can occur inside status messages. Keep tile names
# and short yaku/action tokens for the game translator.
_PHRASE = re.compile("|".join(re.escape(k) for k in sorted(EN, key=len, reverse=True)
                               if len(k) >= 3 or k in ('终局','已发送','复核','大厅','确认','确定','结算','按钮')))

def ui(value):
    if not is_en() or not value:
        return value
    if value in EN:
        return EN[value]
    return translate(_PHRASE.sub(lambda m: EN[m[0]], value))


class _Localized:
    def setText(self, text):
        self._source = text
        super().setText(ui(text))

    def setToolTip(self, tip):
        self._hint = tip
        super().setToolTip(ui(tip))

    def retranslate(self):
        if hasattr(self, '_source'):
            self.setText(self._source)
        if hasattr(self, '_hint'):
            self.setToolTip(self._hint)


class QLabel(_Localized, qt.QLabel):
    def __init__(self, text=''):
        super().__init__()
        self.setText(text)


class QPushButton(_Localized, qt.QPushButton):
    def __init__(self, text):
        super().__init__()
        self.setText(text)


class QComboBox(_Localized, qt.QComboBox):
    def addItems(self, values):
        for value in values:
            self.addItem(ui(value), value)

    def retranslate(self):
        super().retranslate()
        blocked = self.blockSignals(True)
        try:
            for i in range(self.count()):
                self.setItemText(i, ui(self.itemData(i)))
        finally:
            self.blockSignals(blocked)
