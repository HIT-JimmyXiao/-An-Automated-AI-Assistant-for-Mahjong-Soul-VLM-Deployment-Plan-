<h1 align="center">RiichiDesk</h1>

<p align="center"><strong>雀魂向け · An Automated AI Assistant for Mahjong Soul — VLM Deployment Plan</strong></p>

<p align="center">
  <a href="https://www.python.org/downloads/"><img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-245B90"></a>
  <img alt="Windows x64" src="https://img.shields.io/badge/Windows-x64-2369AE">
  <a href="docs/GPU.md"><img alt="Optional CUDA search" src="https://img.shields.io/badge/CUDA-Optional-468253"></a>
  <a href="LICENSE"><img alt="MITNC-1.0" src="https://img.shields.io/badge/License-MITNC--1.0-A24942"></a>
</p>

<p align="center">
  <b>简体中文</b> · <a href="README_EN.md">English</a>　|　
  <a href="docs/ALGORITHM.md">算法原理</a> · <a href="docs/RULES.md">规则与役种</a> · <a href="docs/GPU.md">GPU 部署</a>
</p>

## 项目概述

RiichiDesk 是面向 Windows 的四人立直麻将读牌台。它从自己的手牌与公开牌面重建局面，比较切牌、立直、吃碰杠与跳过，列出每个选择的进张、和率、打点和放铳风险。计算在本机完成，可单独用于手动录入、离线复盘与策略研究。

![RiichiDesk 中文示例](assets/demo-zh.png)

## 主要功能

- **读牌与校对**　OpenCV 定位牌块，ViT 分类器识别 34 种基本牌，颜色检测区分赤五。本地 OCR 读取房间和结算提示，历史跟踪补充被鸣走的弃牌。
- **候选比较**　保留两摸枚举作为对照。攻守模式进一步估计余巡价值，对还需多次进张的候选，可用 CUDA 在同一批模拟牌山上比较速度与染手路线。支持显存预算和 CPU 回退。
- **独立窗口**　默认只读。显式开启自动操作后，程序只向核对过的专用窗口发送局部点击。提供立即停止和「本场结束后停止」两种控制。
- **VLM 部署计划**　现在运行的是单牌分类、OCR 和规则搜索。计划先在离线样本上评估视觉语言模型对遮挡副露和多选提示的复核效果，比较误读率、拒判率和延迟。当前版本无需 VLM 或云端 API 密钥。

## 仓库结构

```text
RiichiDesk/
├── src/
│   ├── app.py · panel.py · i18n.py                # 读牌台和中英文界面
│   ├── vision.py · melds.py · table_targets.py    # 截图、牌面识别和历史跟踪
│   ├── engine.py · actions.py · expectation.py    # 规则、动作枚举和两摸期望
│   ├── offense.py · defense.py · rival_model.py   # 打点、风险和对手模型
│   ├── gpu_tree.py · rollout.cu · *.cuh           # CUDA 摸牌模拟与计分
│   ├── reader.py · autoplay.py · lobby.py         # 读屏、复核和对局流程
│   └── table_window.py · table_link.py            # 独立牌桌与本地窗口通信
├── docs/                                          # 算法、规则和 GPU 配置
├── assets/                                        # 合成牌局的中英文界面预览
├── tools/                                         # 模型准备、测试与启动器源码
├── tests/                                         # 规则、数值和窗口行为回归
├── requirements.txt · requirements-gpu.txt
└── LICENSE
```

## 快速开始

使用 Windows x64、Python 3.12 和 PowerShell。以下示例无需登录、截图、模型权重或 GPU。

```powershell
git clone https://github.com/HIT-JimmyXiao/-An-Automated-AI-Assistant-for-Mahjong-Soul-VLM-Deployment-Plan-.git RiichiDesk
cd RiichiDesk
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src/app.py --demo --lang zh --cpu
```

点击顶部 **English** 可立即切换语言，选择会保存在本机。命令行可用 `--lang en` 或 `--lang zh` 指定本次启动语言。英文模式覆盖助手界面和导出内容，游戏本身仍使用国际中文客户端，未验证英文游戏界面的按钮识别。

### 读取截图或牌桌

```powershell
.\.venv\Scripts\python.exe tools/prepare_model.py
.\.venv\Scripts\python.exe tools/prepare_model.py --verify-only
.\.venv\Scripts\python.exe src/app.py --lang zh
```

模型脚本从[固定版本的 ONNX 仓库](https://huggingface.co/xzhe121/mahjong_soul_vision-onnx/tree/d1da028b53b97e309e67ddfed6e4b61e85603f65)获取文件，逐项校验长度和 SHA-256。权重约 345 MB。已有本地截图时，点「读图」或加参数 `--image "table.png"`。在线对局需要游戏自身联网。

| 目标 | 操作 |
| --- | --- |
| 手动分析 | 点「校对」，输入 `123m456p789s11z23s` 等紧凑牌码，摸牌放最后。点「全部方案」查看候选。 |
| 自己打牌 | 保持自动关闭。独立牌桌优先，也可只读可见的 Windows 或 Steam 窗口。 |
| 使用独立牌桌 | 点「打开独立牌桌」。首次需在游戏内登录。点「转到后台」后牌桌会继续渲染。点任务栏里的牌桌图标、用 **Alt+Tab** 选中牌桌，或在读牌台点「显示牌桌」即可找回原窗口。 |
| 打完本场就停 | 自动运行时点「本场结束后停止」。连庄、流局和延长局继续处理，确认整场终局后停止。再次点击可取消预约。 |
| 定时休息 | 底栏可选每 6 小时（默认）或 8 小时休息 1 小时，也可关闭。只累计本次自动会话中已确认的对局时间，大厅和排队不计。故障恢复会续计。到点打完整场，确认终局后关闭读牌台和独立牌桌。从两端退出起计满 1 小时，本地计时进程再按当前房间、赛制、语言和前后台设置重开。请保持 Windows 登录。 |
| 取消休息后恢复 | 「本场结束后停止」优先。休息中按 **F8** 或手动打开任一窗口也会取消本次自动恢复。监控和巡检不会提前开局。 |
| 四人东选房 | 选择王座、玉、金、银或铜之间。同一档连续 3 次进场失败时按此顺序降一级，正常排队不计失败。成功进场清零。铜之间也无法进入时暂停匹配。铜、银保留四人南选项。 |
| 进场时按钮没反应 | 读牌台逐页核对段位场、所选房间和四人东或四人南。若原按钮仍在，会重新核对并重试，间隔逐步延长到 20 秒。识别到正在匹配时等待开局。 |
| 终局后续局 | 程序按实际出现的页面确认顺位、段位分和奖励，再核对「再来一场」及匹配弹窗。若仍在原页面，重新识别后重试。菜单操作单独记入本地决策日志。 |
| 银之间铜币不足 | 选房或申请匹配后，若明确识别出入场铜币不足，程序会退出提示并改选铜之间，保留四人东或四人南。本次自动会话及其重启继续使用铜之间。不会购买、充值或兑换。 |
| 立直点击未生效 | 自动模式分别核对立直按钮和亮起的弃牌。按钮还在时重试按钮，进入选牌后只重试原定的牌。短暂遮挡时等待，换回合或换窗口后取消旧目标。 |
| 听牌提示遮住牌河 | 吃碰后有禁打牌时，读牌台会重新识别暗色牌面。若提示框遮住了自己的弃牌，程序会核对原手牌、剩余牌数、可见牌河和抬起的位置，只补点原定的那张。不把一次点击当成出牌成功。 |
| 终局插画遮挡标题 | 读牌台按字色复核「终局」。房名被遮挡且先前的房间核验已过期时，程序会额外检查四家铜币图标、PT 标记、分数总和与顺序，只能确认顺位。再次匹配要单独核对房间。若本次自动运行已核实过自家弃牌，且四家的两组标记持续可见 90 秒仍未翻页，监控会提前重启读牌台和独立牌桌。 |
| 卡住后自动恢复 | 开启自动后，连续 30 分钟未核实自家出牌或立直摸切进展，独立监控进程会重启读牌台和独立牌桌，按原房间和东南场设置继续。重复点击和弹窗不会重置计时。点「停止自动」、按 **F8**、预约本场后停或正常关闭读牌台都会取消恢复。取消预约后重新计时。登录失效时仍需手动登录。 |
| 立即接手 | 按 **F8** 停止后续动作。已发送的动作和已提交的匹配无法撤回。 |

如需额外巡检，可由本机调度器每八小时运行一次 `python src/watch_check.py --recover`。去掉 `--recover` 只检查状态。程序在同一登录会话中检查自动模式、停止设置及最近出牌进展。启动后至少五分钟且连续五分钟无确认进展时才请求恢复。若面板失联而原监控仍在，由原监控处理。巡检结果追加到 `live/watch_check.jsonl`。仓库不会自动注册定时任务。

> 仅在平台允许且获得授权的场景中使用。自动操作会影响真实账号，违规辅助可能导致处罚。识别依赖画面布局和渲染状态，遇到遮挡、登录验证或不确定的多选提示时可能等待或跳过。项目与游戏运营方无隶属关系。

### CUDA、启动器与测试

按[GPU 配置说明](docs/GPU.md)安装可选依赖并生成查表。识牌加速和决策加速分别配置。需要双击启动时，在已创建 `.venv` 的仓库根目录运行 `.\tools\build_launcher.ps1`，使用 .NET Framework 4.x 编译本地启动器。

```powershell
.\.venv\Scripts\python.exe tools/run_tests.py
.\.venv\Scripts\python.exe tools/render_demo.py
```

测试使用构造手牌与隔离窗口。需要本地截图或 CUDA 的用例在缺少条件时跳过。[自动操作测试](tests/test_stop_after.py)覆盖终局双帧确认和取消预约，[语言测试](tests/test_languages.py)检查切换语言时保留原决策和会话。

## 数据与隐私

| 本地文件 | 内容 |
| --- | --- |
| `live/state.json`、`live/snapshot.md` | 最近局面与可复制的文字分析。JSON 继续使用原始引擎标签。 |
| `live/牌表.csv`、`live/牌河记录.csv` | 可见牌数与弃牌记录。英语模式使用 `tiles.csv` 和 `discards.csv`。 |
| `live/自动状态.json`、`live/自动决策.jsonl` | 自动运行状态、候选、计时与牌河确认，可用 `python src/replay_review.py live/自动决策.jsonl` 在本地复核。 |

仓库不包含账号、登录资料、真实桌面截图、对局日志、预编译依赖和模型权重。独立牌桌把网页资料保存在 `%LOCALAPPDATA%\RiichiDesk\WebProfile`。分享问题样例前请检查昵称、头像、牌谱标识与个人路径。`live/`、`model/` 与本地环境默认由 Git 忽略。

## 许可与致谢

项目原创部分按 [MIT + NO CLAUDE（MITNC-1.0）](LICENSE) 公开源码。该许可明确排除 Anthropic 等指定主体，属于源码可用许可，与标准 MIT 及 [OSI 开源定义](https://opensource.org/osd) 有区别。

特别感谢 **Codex** 和 **GPT 6.3 astra** 对 RiichiDesk 开发与调试的鼎力支持。

感谢 [pjura 的视觉模型](https://huggingface.co/pjura/mahjong_soul_vision)、[ONNX 转换](https://huggingface.co/xzhe121/mahjong_soul_vision-onnx)、[MahjongRepository](https://github.com/MahjongRepository/mahjong) 与 [xiangting](https://github.com/Apricot-S/xiangting-py)。第三方模型、依赖和游戏素材各自沿用原许可或权利归属。
