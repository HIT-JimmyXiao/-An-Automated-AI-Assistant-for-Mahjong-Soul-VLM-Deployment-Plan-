# Four-player riichi decision model

[中文](ALGORITHM.md) · [English](ALGORITHM_EN.md)

Given the player's hand and public information, the engine compares discards, calls and riichi declarations. Three quantities help interpret its recommendations. **Ukeire** counts available tiles that advance the hand. **Payout** depends on the winning pattern, han and fu. **Utility** also accounts for time left, deal-in exposure and the cost of declaring riichi.

## 1. A two-sided wait with two different outcomes

Suppose the player is East in the East round. The concealed tiles are `456m789p34s22z`, alongside one open triplet. The indicator is four of bamboo, making five of bamboo dora. What changes if we replace a triplet of East winds with a triplet of West winds?

Install `mahjong` and `xiangting` from the [dependency list](../requirements.txt), then run this synthetic example from [src](../src/). It calls the shape and scoring functions in [engine.py](../src/engine.py) directly. No screenshot, model weights or GPU are required. `m p s z` denote characters, circles, bamboo and honors. `0s` denotes the red five of bamboo.

```python
from engine import Board, counts, parse, score_win, waits, TILES

for meld in ('111z', '333z'):
    b = Board(hand=parse('456m789p34s22z'), seat=0, round=0, indicators=['4s'])
    b.melds[0] = [parse(meld)]
    assert not b.check()
    sh, faces = waits(tuple(counts(b.hand)))
    ron = [score_win(b, b.hand, w, False) for w in ('2s', '5s', '0s')]
    print(meld, sh, [TILES[i] for i in faces], ron)
```

```text
111z 0 ['2s', '5s'] [2900, 5800, 11600]
333z 0 ['2s', '5s'] [0, 0, 0]
```

Both shapes are in tenpai, or zero shanten. East earns two han because it is both the seat and round wind. A regular five adds one han of dora and a red five adds another. With the West triplet, this open hand lacks a yaku. Dora alone cannot qualify it for a win. Here `score_win` gives the payment for a specified tile. The decision layer also checks furiten and which opponent offered the tile before allowing ron.

## 2. From pixels to board state

| Stage | Method | Output and checks |
| --- | --- | --- |
| [Image normalization](../src/vision.py) | Identify window borders, scale proportionally by height, then pad or crop horizontally | A 2560 × 1369 reference frame with offsets for mapping points back to the original image |
| [Segmentation and classification](../src/vision.py) | Color masks, connected components, position and orientation separate the hand, rivers, melds and indicators. New crops are converted to RGB and scaled with `x / 127.5 - 1` | ONNX input `[B, 3, 224, 224]` with at most 8 tiles per batch. Softmax scores cover 34 faces. Color tests distinguish red fives |
| [History tracking](../src/melds.py) | Use changes in melds, discards and the hand to track called tiles | `Board` holds the player's hand and public state for all four players. History resets across hands or when the source client changes |
| [Frame confirmation](../src/reader.py) | For unambiguous ordinary discards, a copy of the tracker permits a first-frame preview without committing history | The [action layer](../src/autoplay.py) checks two observations, target coordinates and a fresh image before dispatch. When a skip prompt disappears, it waits 0.8 seconds before starting a new confirmation |

Low-confidence crops can be classified again in a different orientation. Animation, colors and occlusion can still cause errors. `Board.check()` verifies tile counts, meld structure and hand size. When the player's melds are incomplete, analysis is limited to shape and improvements, leaving point estimates unset. Tile classification confidence and estimated win probability measure different things.

On the player's ordinary discard turn with no action prompt, the visible rivers should contain `70 − tiles left − kans − 1` tiles in total. Chi and pon remove a discard and allow a play without drawing. Each kan requires a replacement draw. If the recorded river has one extra tile at the end, the tracker can correct it after two stable observations agree with the wall count, hand, melds and other rivers. A retry still needs a fresh check of the turn, hand, river and target position. The [river regression tests](../tests/test_river_recovery.py) exercise this sequence.

The first tap may only raise a tile. If discarding it would leave the hand in tenpai, a wait preview can cover the third row of discards. The reader compares the original river positions with every visible discard and checks the wall count. It can retry through this preview only if the same tile remains raised, every missing position lies under the panel and the rest of the table and turn still match. Confirmation still requires a new discard in two successive frames. See the [wait preview tests](../tests/test_wait_retry.py).

When the intended tile rises, the previously hovered tile may drop back into place. If only the original target is raised, the reader can take an immediate second frame to recheck the slot, hand and turn before the first retry. The delay after Skip still applies. A highlight can change how an existing five in any river is read. This keeps the original legal target and retry count intact. The hand and each newly discarded tile still distinguish red and regular fives.

After a unique chi or pon, the reader can recover dimmed kuikae tiles only by classifying their faces and matching the expected hand, rivers, meld and turn. These slots remain ineligible for clicks.

### Checking actual discards

The desktop app keeps about 4,096 local decision events. Run `python src/discard_audit.py live/自动决策.jsonl` to group repeated clicks on the same turn. Use `--left` for leftmost tiles, `--issues` for mismatches, unresolved cuts and missing post-call clicks, or `--csv filename` to create a report. New records use a zero-based `slot`. For older records the tool infers the first slot only when that tile is unique in the hand and the coordinates agree.

If the target changes mid-turn, the audit reports the number of switches in `target_switches` and the final choice in `last_target`. It compares the actual discard to the first choice. The `--issues` flag includes these turns even when the discard ultimately matches.

Direct receipts require two matching observations of the new discard. Later corroboration requires the tile removed from the hand to match the river extension. Elapsed time runs to the confirming observation, which can be a later turn. The evidence identifies the discarded tile but cannot distinguish automation, manual intervention and client timeouts.

## 3. Inventory and legal actions

[engine.py](../src/engine.py) encodes shape as 34 counts. A red five and a regular five share a shape index. For face $i$, let $H_i,R_i,M_i,I_i$ count its copies in the player's hand, all rivers, all fixed groups and the indicators. The unseen count and total pool size are

$$
u_i=4-H_i-R_i-M_i-I_i,\qquad N=\sum_i u_i.
$$

A called discard moves from a river to a meld and is counted once. `taken` preserves the discard history for furiten and safe-tile checks. The unseen pool includes opponents' concealed tiles and the unseen dead wall. The separate `left` counter limits the number of future draws. In the example, $N=122$ and each wait has four unseen copies, including one red five among the fives.

[actions.py](../src/actions.py) and [expectation.py](../src/expectation.py) organize the decision in two layers.

1. **After drawing**, enumerate distinct discards, separating red and regular fives. When the hand is closed and the wall and score permit it, the default policy compares the same discard with and without declaring riichi. After riichi, ordinary discards are restricted to the drawn tile. A possible concealed kan receives an additional wait-preservation check.
2. **On an opponent's discard**, compare passing, ron and available calls. Chi is limited to the player on the left. For each chi or pon, enumerate discards allowed under the immediate exchange restriction, or kuikae. Compare the best continuation of each call against the other actions. A kan changes the timing to account for the replacement draw. The interface skips ambiguous combinations it cannot distinguish.

`report['options']` contains ranked actions. `report['branches']` retains the alternatives within each call. `waits` and `cuts` use `xiangting` for shanten, improving faces and discard sets. The CPU scores completed hands with `mahjong`.

## 4. Two-draw reference and remaining-wall forecast

**Two-draw reference.** If $a$ of $N$ unseen tiles are targets, the probability of missing them in $k$ uniform draws without replacement is

$$
P_{\rm miss}=\frac{\binom{N-a}{k}}{\binom{N}{k}}.
$$

[`stage`](../src/expectation.py) enumerates the first draw and subsequent discards, conditioning on turn order and time remaining through the second personal draw opportunity. `自摸期望` counts self-draws. `期望得点` also includes ron opportunities in this window, modeling opponents' discards as draws from the unseen pool. The field `ev` records this short-horizon expectation.

**Default policy.** [offense.py](../src/offense.py) estimates gross receipts through the end of the hand as `long_ev`. It retains `ev` separately because the two horizons overlap.

| Shanten after the discard | Forecast |
| --- | --- |
| 0 | Enumerate live waits and accumulate expected receipts over remaining opportunities, accounting for tsumo, ron, red fives and furiten |
| 1 | Enumerate the first effective draw and tenpai discards. Compare silent tenpai and eligible riichi plans, allowing for the lost stick on unsuccessful declarations |
| ≥ 2 | Build a prior from shanten transitions, improvement counts and plausible yaku. Use the current inventory and next hand shapes for the first two transitions, then heuristic widths. Blend in GPU samples when available |

The distant forecast considers live value-honor triplets, all simples, flushes and outside hands, among other routes. For hands without fixed melds at two or three shanten, seven pairs gets a separate estimate when its shanten matches the best available shape. This estimate depends on how many singletons still have live partners. `routes` lists plausible yaku. A specific completion determines the final payout.

## 5. Comparing policies on the GPU

The [scheduler](../src/gpu_tree.py) samples eligible branches at two or more shanten with a point estimate and enough remaining draws. Per policy, the limits are 65,536 trajectories, 16,384 trajectories for terminal scoring and 18 personal draws. The number of policies, available memory and whether the player is waiting for a draw can reduce the budget.

1. **Common walls.** A fixed seed generates physical draws without replacement in a `[trajectories, depth]` array. Candidates share the same rows. Red fives carry a separate flag. [rollout.cu](../src/rollout.cu) computes shanten from [base-five lookup tables](../src/suit_table.py). The regular policy reuses first-draw enumeration when available. Deeper decisions preserve the best shanten and use local connections, pairs and dora to choose a discard.
2. **First tenpai.** `gpu_hist[0]` counts paths that never reach tenpai. Other bins give the personal draw on which tenpai first becomes possible. [finish.cuh](../src/finish.cuh) replays each sampled path only to this point. It evaluates discards and waits without seeing future sampled draws. [payout.cuh](../src/payout.cuh) scores tsumo and ron, each with and without riichi.
3. **Flush comparison.** A second policy favors one suit when it has at least seven tiles including fixed groups, at most $\min(3,s)$ tiles belong to other numbered suits, and no fixed group conflicts. Here $s$ is shanten. Let $d_j$ be the flush policy's net gain over the regular policy on wall $j$ and $\Delta p$ its change in mean win probability. The entire flush policy is selected only if $\bar d>\max(3,2\,\mathrm{SE}(d))+1800\max(0,-\Delta p)$. For example, a five percentage point drop in win probability requires an extra 90 points of expected gain. Selecting a winner on each path would overstate the achievable return.
4. **Blending.** With a histogram, the first-tenpai estimate mixes 60% simulated mass and 40% shanten-transition mass, accounting for the hand ending early. If $n$ terminal samples reached tenpai, a second weight $w=0.82n/(n+96)$ blends the terminal estimate with that prior for win probability, gross receipts and future riichi cost. Both steps share samples, so their agreement is not independent validation.

## 6. Opponent behavior and ranking

The [release model](../src/rival_model.py) estimates how readily an opponent who draws face $i$ might discard it. After tenpai the GPU uses a `[3, 34]` weight matrix $A$. For a legal ron set $W$, the estimated chance on opponent $p$'s opportunity is $\sum_{i\in W}u_i A_{p,i}/N$, with the path's draws removed from inventory. Rows need no normalization. Near-tenpai CPU forecasts use simpler face and dora weights.

The [defense model](../src/defense.py) estimates what the player risks paying on the current discard. It models each opponent's readiness, possible waits and conditional cost. A tile previously discarded by one opponent is safe against that player alone. Suji, blocked sequences, riichi, visible value honors, dora and evidence of a flush affect the estimates. Marginal losses are summed to allow multiple ron winners. A red-five discard multiplies this loss by 1.3. The displayed risk index is for interpretation only.

Apart from special handling such as an immediate ron, the [ranking function](../src/expectation.py) uses

$$
U=0.88E_{\rm long}+0.12E_{\rm two}+1000P_{\rm win}+S+T+B-\lambda L-D.
$$

- $S$ covers shape and value honors within the same action. Early in the hand, comparable discards can favor retaining a dragon, seat wind or round wind with at least two unseen copies. A double wind carries more weight. This tie-break has a bounded range.
- $T$ gives the net [speed preference](../src/speed_policy.py) after limits and a small deduction for enabling calls. A hand needs live outs and a positive win estimate to earn a bonus. With $p=P_{\rm win}$, the additional win term starts at $1450p/\max(1,s)^2+550\min(p,P_{\rm win2})$. The tenpai term considers readiness within two draws, win probability and whether a current wait allows ron. A riichi bonus requires live ron outs and a gain in win probability or gross value over staying silent.
- $B$ estimates exhaustive-draw compensation in tenpai with at most 12 tiles left. $D$ is the net riichi expense, equal to $1000(1-P_{\rm win})$ for an immediate declaration and weighted over paths for a future one.
- $L$ is the expected deal-in loss on this discard. In ordinary conditions $\lambda$ starts at 0.01 for the first eight turns and rises smoothly to 0.55 by turn 14. Qualifying riichi or strong flush signals can raise it to 0.72.

The [call model](../src/call_pressure.py) considers each opponent's exposed sets, frequency and recent actions. A concealed kan is excluded and a pon upgraded to kan counts once. Faster opponents increase the preference for quick hands. A call bonus requires lower shanten and at least the win probability of passing. The model uses unseen tiles to estimate whether a rival could call a discard. Only the next player can chi. This uncalibrated estimate costs at most 18 ranking points and is separate from deal-in loss.

In ordinary play, the speed advantage over the original leader is capped at 120 to 480 ranking points. Extra raw deal-in loss above 150 points or weighted loss above 65 points blocks a switch driven by speed. A strong threat reduces the cap to 70 points and rules out increases in either loss. At future tenpai, CPU and CUDA choose waits using net points plus $600p$. Payouts and their variance stay in point units.

For an immediate riichi, the [ura-dora calculation](../src/ura.py) sets aside the winning tile and enumerates bonus distributions for a hidden indicator per visible indicator, sampling unseen copies without replacement. Each outcome is scored with payment caps. The gross forecast already includes `ura_ev`. The two-draw baseline and simulated future declarations omit this increase.

`utility` includes explicit preferences for winning and hand efficiency, so its value differs from expected net points. `projected_value` estimates average gross receipts conditional on a win. `projected_win` is the model's estimated win probability.

## 7. Validation, fallback and future work

- **Validation.** Tests for [winds and wins](../tests/test_wind_win.py), [payouts](../tests/test_payout.py), [first tenpai](../tests/test_finish.py) and [paired policies](../tests/test_routes.py) check rules, interfaces and CPU/GPU agreement. They do not establish a higher match win rate.
- **Fallback.** The scheduler skips GPU work when no branch qualifies. Low memory triggers CPU estimation for that decision and allows a later retry. Other GPU failures are cached for the current process. Screenshot recognition separately requires suitable ONNX weights and labels.
- **Scope.** Rollouts sample personal draws. Opponents' hidden hands, future calls and early wins are simplified, and post-tenpai rates lack full empirical calibration. Terminal scoring omits situational effects such as ippatsu, ura-dora and haitei. The objective covers the current hand. The engine does not solve a four-player equilibrium or optimize final match placement.
- **Vision-language models.** The current reader uses image processing and a tile classifier. A possible future experiment would use a vision-language model (VLM) for offline review of obscured melds and ambiguous prompts, measuring errors, abstentions and latency on manually labeled examples. No VLM participates in recognition, ranking or dispatch today.
