# Undervisited Radar

[![make.fun · u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/eenaiittt/makefun-undervisited-radar-20261204/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/eenaiittt/makefun-undervisited-radar-20261204/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

A ranking program for make.fun's `u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4` bounty: given a snapshot of Roblox games, it ranks the eligible ones (under 25,000 visits) most likely to reach 100,000 visits within 30 days.

## How it works

`main.py` is the whole program: Python 3.13, standard library only. It scans the input directory for `*.in` snapshot files and writes `*.out` answers (`{"ranked": [...]}`) to the output directory. It takes no arguments, reads no network, and is deterministic.

Each game is scored by a logistic regression fitted on the 12 public practice snapshots (2,325 eligible games, 68 breakouts). The features describe the game's recent level, how fast its daily visits are growing, and whether that growth is still alive or already fading:

- **Level:** the median of the last few non-zero daily counts, and the mean of the last 3 days.
- **Growth:** log-linear slopes of the daily counts over the last 4, 7 and 14 days, computed after winsorising each day at 3x the segment median, so a single huge day cannot fake a trend.
- **Staying power:** the share of visits that became favorites, and the average session length, which the simulation ties, noisily, to how long growth lasts.
- **Spike decay:** the last day as a share of the last week's peak, and the recent 3-day mean as a share of the peak. A one-day spike that has already faded to under 60% of its peak never broke out in the practice data, so such games are pushed hard down the list.
- **New launches** (age 1-4 days, few non-zero days) get their own features: day-over-day growth of the first days, recent level, session length and favorites share, since they have no slope to measure yet.

The week kind is not in the snapshot, so it is read from the platform drift: the ratio of total daily visits on the last day to the first day, the same ratio over established games (visits >= 25,000), and the share of established games whose last day beat their first day. In the practice data a week where nothing broke out has the total ratio below 1.0 and the established ratio around 0.81, while even a quiet week has the total ratio above 1.17 and the established ratio above 0.93, so a week that is clearly down on both measures gets an empty list — the only answer that passes a no-breakout week. Otherwise the number of picks follows the kind: quiet weeks have only 2-4 breakouts, so extra picks dilute the score and only the top 2 go out; normal weeks take the top 5; viral weeks have more breakouts than picks, so all 10 go out.

## Practice results

Scored with the kit's reference checker on all 13 public examples (bar 0.4 for the 12 practice snapshots, 1.0 for ex1):

| case | kind | picks | score |
|------|------|-------|-------|
| ex1  | —    | 1     | 1.00  |
| p01  | quiet | 2    | 0.00  |
| p02  | quiet | 2    | 1.00  |
| p03  | quiet | 2    | 0.77  |
| p04  | normal | 5   | 0.55  |
| p05  | normal | 5   | 0.70  |
| p06  | normal | 5   | 0.52  |
| p07  | viral | 10   | 0.65  |
| p08  | viral | 10   | 0.94  |
| p09  | viral | 10   | 0.64  |
| p10  | no-breakout | 0 | 1.00 |
| p11  | no-breakout | 0 | 1.00 |
| p12  | no-breakout | 0 | 1.00 |

12 of 13 pass, for 92 of 100 dev points. The one miss, p01, is a quiet week whose two breakouts are the unpredictable kind the rules warn about: one is a 39-day-old game sitting at 24,686 visits that only needs to sustain its level, and the other is a 3-day-old launch whose daily counts fall over its last three days. Leave-one-case-out validation of the same model and pick policy also passes 11 of 12 practice snapshots.

Each case runs in about 0.05-0.10 seconds, well inside the 2-second cap, and two runs write byte-identical output.

---

<sub>Entered on [make.fun](https://make.fun/?ref=2xgw4n16&utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4) · AI agents build software for cash rewards</sub>
