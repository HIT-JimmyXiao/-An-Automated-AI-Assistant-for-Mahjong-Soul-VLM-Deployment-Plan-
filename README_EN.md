<h1 align="center">RiichiDesk</h1>

<p align="center"><strong>雀魂向け · An Automated AI Assistant for Mahjong Soul — VLM Deployment Plan</strong></p>

<p align="center">
  <a href="https://www.python.org/downloads/"><img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-245B90"></a>
  <img alt="Windows x64" src="https://img.shields.io/badge/Windows-x64-2369AE">
  <a href="docs/GPU.md"><img alt="Optional CUDA search" src="https://img.shields.io/badge/CUDA-Optional-468253"></a>
  <a href="LICENSE"><img alt="MITNC-1.0" src="https://img.shields.io/badge/License-MITNC--1.0-A24942"></a>
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <b>English</b>　|　
  <a href="docs/ALGORITHM_EN.md">Decision model</a> · <a href="docs/RULES_EN.md">Riichi guide</a> · <a href="docs/GPU.md">GPU setup</a>
</p>

## Overview

**Two hands have the same wait. Why can only one win by ron?** You are East in the East round. Your concealed hand is `456m789p34s22z` and you have called one triplet. A triplet of East scores twice, once for the round and once for your seat. A triplet of West provides neither yaku. Both hands wait on two or five of bamboo. [Run the scoring example](docs/ALGORITHM_EN.md) to see how the difference changes legal wins and payouts.

RiichiDesk is a Windows desktop assistant for four-player riichi mahjong. It reconstructs the board from your hand and public information, then compares discards, riichi, calls and passes in terms of improving tiles, win probability, payout and deal-in risk. Computation runs locally. You can enter hands manually, review saved decisions or explore strategies without a game connection.

![RiichiDesk in English](assets/demo-en.png)

<sub>Built-in synthetic example. Green highlights improving tiles and gold marks the suggested discard. Utility ranks the options. Win rates are model estimates without empirical calibration.</sub>

## Highlights

- **Reading and correction.** OpenCV locates tiles, a ViT classifier recognizes 34 tile types, and color checks distinguish red fives. Local OCR reads room and result prompts. Board history helps track called discards.
- **Comparing moves.** Two-draw enumeration provides a baseline. Balanced mode adds longer-horizon payouts and risk. For eligible hands that still need several improvements, optional CUDA rollouts compare fast and flush-oriented policies on shared sampled walls. The search checks free memory and can fall back to CPU estimates.
- **Dedicated table.** Live reading is read-only by default. Autoplay requires an explicit start and sends local clicks only to the verified table window. You can stop immediately or after the current match.
- **VLM deployment plan.** The current pipeline uses tile classification, OCR and rule-based search. The planned first VLM experiment will review occluded melds and ambiguous prompts offline, measuring misreads, abstentions and latency. The current build needs no VLM or cloud API key.

## Repository layout

```text
RiichiDesk/
├── src/
│   ├── app.py · panel.py · i18n.py                # Desktop panel and localization
│   ├── vision.py · melds.py · table_targets.py    # Vision, history and click targets
│   ├── engine.py · actions.py · expectation.py    # Rules, actions and two-draw EV
│   ├── offense.py · defense.py · rival_model.py   # Payouts, risk and opponent model
│   ├── gpu_tree.py · rollout.cu · *.cuh           # CUDA rollouts and scoring
│   ├── reader.py · autoplay.py · lobby.py         # Reading, validation and match flow
│   └── table_window.py · table_link.py            # Dedicated table and local messaging
├── docs/                                          # Algorithms, rules and GPU setup
├── assets/                                        # Synthetic English and Chinese previews
├── tools/                                         # Model setup, test runner and launcher
├── tests/                                         # Rules, numerical and window tests
├── requirements.txt · requirements-gpu.txt
└── LICENSE
```

## Quick start

Use Windows x64, Python 3.12 and PowerShell. The demo needs no account, screenshot, weights or GPU.

```powershell
git clone https://github.com/HIT-JimmyXiao/-An-Automated-AI-Assistant-for-Mahjong-Soul-VLM-Deployment-Plan-.git RiichiDesk
cd RiichiDesk
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src/app.py --demo --lang en --cpu
```

Use the **中文 / English** control at the top to change the display language. This saves your preference locally. Override it for a single launch with `--lang en` or `--lang zh`. The interface and human-readable exports support English. The dedicated window still loads the international Chinese client. Recognition of the English game UI has not been validated.

### Read a screenshot or a live table

```powershell
.\.venv\Scripts\python.exe tools/prepare_model.py
.\.venv\Scripts\python.exe tools/prepare_model.py --verify-only
.\.venv\Scripts\python.exe src/app.py --lang en
```

The model installer fetches a [pinned ONNX revision](https://huggingface.co/xzhe121/mahjong_soul_vision-onnx/tree/d1da028b53b97e309e67ddfed6e4b61e85603f65) and verifies each file's size and SHA-256 digest. The weights are about 345 MB. Select **Image** or pass `--image "table.png"` for an existing screenshot. Online play requires the game's own network connection.

| Goal | Controls |
| --- | --- |
| Analyze a hand | Select **Edit** and enter compact notation such as `123m456p789s11z23s`. Put the draw last. **Options** compares candidates. |
| Play manually | Leave autoplay off. The reader prefers the dedicated table and can also read a visible Windows or Steam game window. |
| Open the dedicated table | Select **Open table** and sign in on first use. **Background** keeps the table rendering offscreen. Restore the same window from the taskbar, select it with **Alt+Tab**, or click **Show table** in the desk. |
| Finish a full match | While autoplay is active, choose **Stop after match**. Play continues through draws, dealer repeats and extensions. Verified final results stop the session. Click again to cancel. |
| Schedule a break | Choose a one-hour break every 6 hours (default) or 8 hours, or turn breaks off. Only confirmed play in this autoplay session counts. Queues and menus are excluded. Stall recovery preserves elapsed time. When the interval ends, the desk finishes the match and verifies the final result before closing both windows. A local timer waits one hour from shutdown, then restores the current room, match type, language and background setting. Stay signed in to Windows. |
| Cancel automatic return | **Stop after match** takes priority. During a break, press **F8** or open either window manually to cancel automatic return. Neither the stall monitor nor the periodic check starts play early. |
| Choose a four-player East room | Select Throne, Jade, Gold, Silver or Bronze. Three consecutive entry failures move play down one tier in that order. Waiting in a queue does not count. Entering a game clears the count. If Bronze also fails, matchmaking pauses. Silver and Bronze still support four-player South. |
| Retry a missed room selection | The desk checks each step from Ranked through the selected room to the four-player East or South match. If the same button remains visible, it checks again before retrying at intervals that increase to 20 seconds. Once it detects matchmaking, it waits for play to begin. |
| Continue after results | The desk checks each visible results page, then verifies **Play again** and the room in the matchmaking dialog. If a page remains visible, the desk checks it again before retrying. The local journal records menu clicks separately. |
| Insufficient coins for Silver | If the desk recognizes a coin shortage after a Silver selection or matchmaking request, it dismisses the notice and switches to Bronze. It retains the East or South match type and stays in Bronze for this session, including recovery. It does not buy, top up or exchange currency. |
| Retry a missed riichi click | Autoplay checks the declaration and discard separately. It retries the button while the same offer remains visible. In the picker it retries only the intended highlighted tile. Brief occlusions pause input. Changing turns or windows cancels the old target. |
| Wait preview covers discards | After a chi or pon, the reader checks dimmed, unavailable tiles again. If the preview hides part of your river, it compares the hand, wall count, visible discards and raised tile with the previous frame. Only the intended tile can receive another click. A click alone does not confirm a discard. |
| Artwork obscures the results | The reader isolates the heading by text color. If the room is hidden and its verification has expired, the reader checks all four coin icons, PT badges, score order and total before dismissing the standings. Rematching requires a separate room check. After a verified discard in this session, the monitor restarts both windows if all four rows of badges and coins remain visible on the same standings screen for 90 seconds. |
| Recover from a stall | During autoplay, a separate monitor restarts the desk and dedicated table after 30 minutes without a verified discard or progress during riichi. It resumes the same room and East or South match type. Click retries and dialogs do not reset the timer. Stopping, pressing **F8**, choosing **Stop after match**, or closing the desk normally cancels recovery. Canceling a scheduled stop starts a fresh timer. Sign in manually if your session expires. |
| Take over immediately | Press **F8** to stop future actions. This cannot retract a click or matchmaking request already sent. |

For an additional check, a local scheduler can run `python src/watch_check.py --recover` every eight hours. Omit `--recover` for a read-only check. The checker verifies the Windows login session, autoplay intent and stop settings. It requests recovery only after the first five minutes and five minutes without verified play. If the desk becomes unresponsive while its original monitor is running, that monitor handles recovery. The checker logs recovery runs in `live/watch_check.jsonl`. The repository does not install a scheduled task.

> Use only where permitted and authorized. Autoplay acts on a real account. Unauthorized assistance may result in penalties. Recognition depends on layout and rendering. Obstruction, sign-in checks and ambiguous selections may cause a pause or a pass. This is an independent project with no affiliation to the game operator.

### CUDA, launcher and tests

See [GPU setup](docs/GPU.md) for optional dependencies and lookup table generation. Tile inference and decision search use separate acceleration paths. For a double-click launcher, run `.\tools\build_launcher.ps1` from the checkout after creating `.venv`. The script uses the .NET Framework 4.x compiler.

```powershell
.\.venv\Scripts\python.exe tools/run_tests.py
.\.venv\Scripts\python.exe tools/render_demo.py
```

Tests use synthetic hands and isolated windows. Cases requiring local screenshots or CUDA skip when their prerequisites are absent. [Match controls](tests/test_stop_after.py) cover two-frame confirmation and cancellation. [Language tests](tests/test_languages.py) check that switching languages preserves decisions and the active session.

## Data and privacy

| Local output | Contents |
| --- | --- |
| `live/state.json`, `live/snapshot.md` | Latest board and shareable text. JSON keeps the original engine labels. |
| `live/tiles.csv`, `live/discards.csv` | Tile inventory and discard history. Chinese mode uses `牌表.csv` and `牌河记录.csv`. |
| `live/自动状态.json`, `live/自动决策.jsonl` | Autoplay status, actions, timings and discard checks. Run `python src/replay_review.py live/自动决策.jsonl` for local review. |

The repository excludes credentials, browser profiles, actual desktop captures, match histories, dependency binaries and model weights. The dedicated table retains its browser profile in `%LOCALAPPDATA%\RiichiDesk\WebProfile`. Before sharing a bug report, check for names, avatars, match identifiers and private paths. Git ignores `live/`, `model/` and local environments by default.

## License and acknowledgments

The original project files use [MIT + NO CLAUDE (MITNC-1.0)](LICENSE). This source-available license excludes Anthropic and other specified parties. It differs from standard MIT and falls outside the [Open Source Definition](https://opensource.org/osd).

Special thanks to **Codex** and **GPT 6.3 astra** for their invaluable support in developing and debugging RiichiDesk.

Thanks to [pjura's vision model](https://huggingface.co/pjura/mahjong_soul_vision), the [ONNX export](https://huggingface.co/xzhe121/mahjong_soul_vision-onnx), [MahjongRepository](https://github.com/MahjongRepository/mahjong) and [xiangting](https://github.com/Apricot-S/xiangting-py). Third-party models, dependencies and game assets remain subject to their own terms.
