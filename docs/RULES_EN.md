# Four-player riichi mahjong rules and yaku

[中文](RULES.md) · [Decision model](ALGORITHM_EN.md) · [Project guide](../README_EN.md)

This guide covers standard four-player East and East–South matches in Mahjong Soul. Friendly rooms, events and tournaments can use different rules. Check the table settings and in-game settlement for the rules in force. A **closed hand** has made no chi, pon or open kan. A concealed kan preserves closed status.

## Can the hand win?

1. A standard winning hand consists of **four sets and one pair**. A set is a sequence of three consecutive tiles in one suit, a triplet of identical tiles or a declared quad (kan). Seven Pairs and Thirteen Orphans have their own shapes.
2. A win requires at least one **yaku**, a qualifying pattern or circumstance. Dora, red dora and ura-dora add han only after the hand qualifies. A closed hand in tenpai can declare riichi if eligible. Winning by self-draw with a closed hand is itself worth one han.
3. **Tsumo** means winning on your own draw. **Ron** means winning on another player's discard. Furiten prevents ron while leaving tsumo available. The yaku and furiten checks are separate.
4. Consider `123456m789p11z45s`. You wait on `3s` and `6s`. If East is the round wind, the East pair rules out Pinfu. With no other yaku, staying silent leaves you reliant on a condition such as closed-hand tsumo. If you previously discarded `3s`, furiten blocks ron on both waits.

For background, see the [Mahjong Soul FAQ](https://mahjongsoul.com/faq/) and the [four-player riichi rules](https://riichi.uk/Riichi-rules-2025-EN.pdf).

## Tiles, seats and the course of a hand

- **Tiles.** There are 136 tiles, four copies of 34 faces. Characters (`m`), circles (`p`) and bamboo (`s`) run from 1 to 9. Honors (`z`) are East, South, West, North, White, Green and Red in that order. A red five (`0m`, `0p` or `0s`) replaces a regular five. Terminals are suited 1s and 9s. Simples are suited 2s through 8s. Honors cannot form sequences, and sequences cannot wrap from 9 to 1.
- **Seats.** Play proceeds counterclockwise. The next player is on your right, the opposite player sits across from you, and the previous player is on your left. The dealer's seat wind is East. The remaining seats are South, West and North in turn order. The round wind is evaluated separately.
- **Double wind.** In the East round, the dealer's East triplet or kan scores two han, one for each wind role. For the South player, East and South triplets each score one han. West and North have no value-wind han for either player in this example. An East pair can affect fu and Pinfu eligibility. The value of keeping a lone East also depends on the unseen copies and time left.
- **Deal.** Players typically start with 25,000 points each. Each receives 13 tiles, and the dealer takes the extra tile and discards first. The dead wall holds 14 tiles. A regular hand has 70 live-wall draws including the dealer's first tile. A kan provides a replacement draw from the dead wall and shortens the live wall.
- **Match structure.** An East match normally runs from East 1 to East 4. A half-game (hanchan) adds South 1 through South 4. The dealer usually repeats after winning or being in tenpai at an exhaustive draw. Repeats and draws increase the honba counter. A non-dealer win passes the dealership and usually resets honba. Target score, dealer placement, extension and bankruptcy rules affect when play ends. Check the round wind in the reader if the match goes into an extension.
- **Reading the river.** A sideways discard usually marks a riichi declaration. A called tile moves into an exposed set, leaving the river one tile shorter. Riichi sticks offer an additional clue. The visible river may omit earlier discards that were called.

## Calls, riichi and silent tenpai

| Action | Requirements and effect |
| --- | --- |
| Chi | Take a suited tile from the player on your left to form a sequence. Expose the set, then discard. Immediate exchange restrictions (kuikae) apply. |
| Pon | Take any opponent's discard to complete a triplet from a pair. Expose the set, then discard. Ron has priority over pon and kan, which have priority over chi. |
| Open kan (daiminkan) | Take an opponent's discard as the fourth copy of a tile you hold as a concealed triplet. Expose all four tiles, draw a replacement and reveal the new indicator according to the table rules. |
| Added kan (kakan) | Add a fourth copy to a previously called pon. Another player may be able to win on this tile by robbing the kan. |
| Concealed kan (ankan) | Declare four identical tiles held in the hand. Closed status is preserved. After riichi, restrictions on the hand shape and waits apply. The Thirteen Orphans exception for robbing a concealed kan depends on the room. |
| Riichi | Be in closed tenpai with at least 1,000 points and normally at least four live-wall tiles remaining. Discard the declaration tile and deposit a stick. Once accepted, discard each new draw unless winning or declaring a permitted concealed kan. |
| Silent tenpai (damaten) | Stay ready without declaring riichi. You can change waits or fold. Ron requires another yaku. Riichi is required for ippatsu and ura-dora. |

Chi, pon and kan are unavailable once the final live-wall tile has been drawn. Check the room rules for multiple ron, triple ron, the timing of kan indicators and responsibility payments. The position of the sideways tile in an exposed group can help identify who supplied it.

## Furiten and defense

- **Discard furiten.** If you previously discarded any face that completes your current shape, you cannot ron on any of its waits. This includes your discards taken by calls and a side of the wait that supplies no yaku. Changing the wait can clear this restriction.
- **Temporary furiten.** Before riichi, passing an opponent's discard that completes your shape usually prevents ron until your next draw. Follow the game's furiten indicator when calls intervene.
- **Riichi furiten.** Passing a winning tile after declaring riichi prevents ron for the rest of that hand.
- **Genbutsu.** A player's own discards are safe against that player's ron. Another opponent may still win on the same face. Against a riichi player, tiles that have already passed after the declaration are generally safe against that player too. The reader checks each player's river and confirmed records of their discards taken by calls.
- **Flush signals.** Several calls in one suit and frequent early discards of the other suits suggest a possible Half Flush or Full Flush. An exposed honor triplet rules out a Full Flush. Weigh this evidence alongside the turn number, known safe tiles, suji and walls. These signals alone cannot establish tenpai or hand value.
- **Suji.** Seeing `4m` in a player's river restricts some two-sided waits involving `1m` or `7m`. A player holding `89m` can still wait on `7m` at the edge. Seeing `1m` alone leaves a possible `4m` or `7m` wait from `56m`.
- **Walls (kabe).** Four visible copies of a face rule out concealed combinations requiring another copy. Depending on the tile, a pair wait, a double-pair wait, a closed wait, Seven Pairs or Thirteen Orphans may still be possible. A previously unseen honor can be a value tile or part of a pair.
- **Decision order.** Identify riichi players, exposed sets and the dealer. Compare your distance to tenpai and likely payout against the availability of safe discards, especially tiles safe against multiple opponents. The cost of dealing in often matters more late in the hand or when protecting a lead.

See [Furiten and Displaying sets in the rules](https://riichi.uk/Riichi-rules-2025-EN.pdf#page=13) for further detail.

## Standard yaku

The two numeric columns give han for closed and open hands. A dash means the yaku is unavailable. This table assumes open All Simples is allowed. Independent yaku can stack. Mutually exclusive forms count only at the applicable higher value.

Cross-references include the [USPML reference sheet](https://uspml.com/documents/uspml_reference.pdf) and the [Mahjong Soul yaku guide in Traditional Chinese](https://deeplab.pro/zh-hant/news/mahjong-soul-mahjong-hime-yaku-guide).

| Yaku | Closed | Open | Qualification |
| --- | ---: | ---: | --- |
| Riichi | 1 | — | Win after a valid riichi declaration. |
| Ippatsu | 1 | — | Win within the first uninterrupted turn after riichi, through your next draw. Chi, pon or kan interrupts the window. |
| Closed self-draw (Menzen Tsumo) | 1 | — | Win by drawing the tile yourself while closed. |
| All Simples (Tanyao) | 1 | 1 | Use only suited tiles numbered 2 through 8. |
| Pinfu | 1 | — | Four sequences, a non-value pair and a two-sided wait. Applies to ron and tsumo, with special fu treatment for tsumo. |
| Pure Double Sequence (Iipeikou) | 1 | — | Two identical sequences in the same suit, such as two copies of `234m`. |
| Value tiles (Yakuhai) | 1 each | 1 each | A triplet or kan of any dragon, the round wind or your seat wind. A double wind scores twice. |
| Last live-wall draw (Haitei) | 1 | 1 | Win by drawing the last live-wall tile. |
| Last discard (Houtei) | 1 | 1 | Win on the final discard. |
| After a kan (Rinshan Kaihou) | 1 | 1 | Win by drawing the replacement tile following a legal kan. |
| Robbing a kan (Chankan) | 1 | 1 | Usually a win on the tile another player adds to a pon. |
| Double Riichi | 2 | — | Declare on your first discard before any call or kan. Replaces ordinary riichi. |
| Seven Pairs (Chiitoitsu) | 2 | — | Seven distinct pairs. Four identical tiles cannot count as two pairs. Fixed at 25 fu. |
| All Triplets (Toitoi) | 2 | 2 | Four triplets or quads and a pair. |
| Three Concealed Triplets (Sanankou) | 2 | 2 | Three concealed triplets or concealed quads. The triplet completed by ron on a double-pair wait counts as open. |
| Three Kans (Sankantsu) | 2 | 2 | Complete three quads in your own hand. |
| Triple Triplets (Sanshoku Doukou) | 2 | 2 | A triplet or quad of the same rank in each suit. |
| All Terminals and Honors (Honroutou) | 2 | 2 | Use only terminals and honors. Often combines with All Triplets or Seven Pairs. |
| Little Three Dragons (Shousangen) | 2 | 2 | Two dragon triplets or quads and a pair of the third dragon. The two Yakuhai also score. |
| Mixed Triple Sequence (Sanshoku Doujun) | 2 | 1 | A sequence of the same ranks in each of the three suits. |
| Pure Straight (Ittsu) | 2 | 1 | The sequences 123, 456 and 789 in one suit. |
| Mixed Outside Hand (Chanta) | 2 | 1 | Every set and the pair contain a terminal or honor. Include both honors and at least one sequence. |
| Twice Pure Double Sequence (Ryanpeikou) | 3 | — | Four sequences arranged as two pairs of identical sequences. Excludes Iipeikou and Seven Pairs. |
| Pure Outside Hand (Junchan) | 3 | 2 | Every set and the pair contain a terminal. Include a sequence and no honors. |
| Half Flush (Honitsu) | 3 | 2 | One numbered suit plus honors. |
| Full Flush (Chinitsu) | 6 | 5 | All tiles belong to one numbered suit. |

## Yakuman and special wins

| Hand | Qualification |
| --- | --- |
| Heavenly Hand and Earthly Hand (Tenhou, Chiihou) | The dealer wins on the initial deal, or a non-dealer wins on their first draw before any call or kan. |
| Thirteen Orphans (Kokushi Musou) | One of every terminal and honor plus a duplicate of any one. Holding all thirteen distinct faces before winning gives the thirteen-sided wait. |
| Four Concealed Triplets (Suuankou) | Four concealed triplets or quads. A double-pair wait requires tsumo. A single wait for the pair allows ron when all four sets are already complete. |
| Big Three Dragons (Daisangen) | Triplets or quads of White, Green and Red. |
| Little Four Winds and Big Four Winds (Shousuushii, Daisuushii) | Three wind triplets or quads and a pair of the fourth wind, or four wind triplets or quads. |
| All Honors (Tsuuiisou) | Use only honors. |
| All Terminals (Chinroutou) | Use only suited 1s and 9s. |
| All Green (Ryuuiisou) | Use only `23468s` and Green dragons. |
| Nine Gates (Chuuren Poutou) | A closed single-suit hand containing 1112345678999 plus one more tile of that suit. Holding exactly that base before the win gives Pure Nine Gates. |
| Four Kans (Suukantsu) | Complete four quads in one hand and win. |

Common Mahjong Soul settings can award double yakuman for thirteen-sided Thirteen Orphans, single-wait Four Concealed Triplets, Pure Nine Gates and Big Four Winds. The room decides whether yakuman stack, how counted yakuman work, and whether responsibility payments or local yaku apply.

Responsibility payments (pao) often concern the discard that enabled the decisive exposed set for Big Three Dragons or Big Four Winds. Renhou and historical local yaku are outside this standard list. Nagashi Mangan is a special exhaustive-draw settlement.

## Dora, fu and payments

**Dora.** Each indicator points to the next tile in its cycle. Suited 9 wraps to 1. Winds cycle East → South → West → North → East. Dragons cycle White → Green → Red → White. Each matching tile adds one han per indicator. Repeated indicators stack, and each red five adds another han. A riichi winner may reveal the corresponding hidden indicators for ura-dora. A kan normally adds an indicator, up to five visible indicators. Yakuman use separate scoring.

**Fu.** Begin a standard hand at 20 fu. Add 10 for closed ron or normally 2 for tsumo. A value pair usually adds 2, and a double-wind pair can add 4 depending on the rules. A single wait for the pair, a closed middle wait or an edge wait adds 2. Sequences, two-sided waits and double-pair waits have no fu of their own. A triplet completed by ron counts as open for fu.

| Set | Simples | Terminals or honors |
| --- | ---: | ---: |
| Open triplet | 2 | 4 |
| Concealed triplet | 4 | 8 |
| Open kan | 8 | 16 |
| Concealed kan | 16 | 32 |

Round the total up to the next multiple of ten. Seven Pairs stays at 25 fu. Pinfu scores 20 fu on tsumo and 30 on closed ron. An open ron with no additional fu is usually scored at 30 fu.

**Payments.** Below mangan, basic points are $B=\mathrm{fu}\times 2^{\mathrm{han}+2}$. Round each player's payment up separately to the next 100 points.

| Winner | Ron | Tsumo |
| --- | --- | --- |
| Non-dealer | Discarder pays $4B$ | Dealer pays $2B$, other two players pay $B$ each |
| Dealer | Discarder pays $6B$ | Each opponent pays $2B$ |

Each honba normally adds 300 points to ron or 100 from each opponent to tsumo. Deposited riichi sticks are settled separately.

For a non-dealer with 3 han and 30 fu, $B=30\times32=960$. Ron pays 3,900. Tsumo pays 1,000, 1,000 and 2,000 for a total of 4,000, before honba and deposits.

| Limit | Condition | Non-dealer ron | Dealer ron |
| --- | --- | ---: | ---: |
| Mangan | 5 han, 4 han with at least 40 fu, or 3 han with at least 70 fu | 8,000 | 12,000 |
| Haneman | 6–7 han | 12,000 | 18,000 |
| Baiman | 8–10 han | 16,000 | 24,000 |
| Sanbaiman | 11–12 han | 24,000 | 36,000 |
| Yakuman | A yakuman hand, or a counted yakuman of 13 or more han if allowed | 32,000 | 48,000 |

The kiriage mangan option affects borderline hands such as 3 han 60 fu and 4 han 30 fu. See the [comparison of popular rulesets](https://riichi.wiki/Comparison_of_popular_rulesets).

## Draws and the end of a match

- **Exhaustive draw.** Formal tenpai determines payment. Usually players outside tenpai share a total payment of 3,000 points to the ready players. One ready player receives 1,000 from each opponent. With two ready players, each receives 1,500. With three, the remaining player pays 3,000. There is no exchange if everyone or no one is ready. Riichi sticks usually carry over to the next win.
- **Nagashi Mangan.** At an exhaustive draw, all of your discards must usually be terminals or honors and none may have been called. The room determines whether your own calls disqualify you.
- **Nine terminals and honors.** On the first draw, before any calls, a player holding at least nine distinct terminal or honor faces may choose an abortive draw.
- **Other abortive draws.** Rules vary for four matching wind discards, four riichi declarations and four kans. Four kans usually require multiple players for an abortive draw. One player with all four can still pursue Four Kans. The room also decides how to settle simultaneous ron claims.
- **Placement.** Near South 4, compare the score gaps with what a ron or tsumo would change. The reader does not optimize final match placement.

## Using the reader

The panel's tenpai label describes shape. A ready hand may lack a yaku, or all winning copies may already be visible. Improvement counts use unseen tiles. At tenpai, the calculation also checks ordinary tsumo eligibility. One static frame cannot reliably establish earlier passed wins, ippatsu, replacement-draw timing, the last live draw, complete call history or hidden indicators. Treat the game's actual win prompt as authoritative.

When comparing calls, first check the offered tile and its source. Chi and pon restrict immediately discarding the same face. Some chi patterns also forbid immediately discarding the other end of the sequence. Open **全部方案** (all options) to inspect the permitted discards. The first draw after a kan is treated as a replacement draw.

**Identify a yaku before opening the hand.** In `6799m46p2256788s`, calling pon on `9m` rules out both All Simples and closed-hand riichi. If the player on the left instead discards `5p`, calling chi to make `456p` and discarding a `9m` leaves a route to open All Simples once the other nine is gone. A legal call may still be a poor choice.

The default **攻守期望** policy balances remaining-hand receipts, immediate deal-in risk, riichi costs and late tenpai value. Genbutsu and suspected flushes can change the ranking. The **期望得点** baseline considers tsumo and modeled opponent discards through at most two personal draws. **自摸期望** counts only future tsumo. Both baselines use the risk index as a late tie-break. Opponent behavior and distant yaku remain estimates.

See the [decision model](ALGORITHM_EN.md) for formulas and GPU sampling, and the [English project guide](../README_EN.md) for the dedicated table and the F8 stop control.
