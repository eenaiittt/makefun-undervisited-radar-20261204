"""Undervisited Radar: rank the Roblox games most likely to break out.

For every snapshot in the input directory, write a ranked shortlist of at
most 10 eligible game ids (total visits under 25,000) most likely to reach
100,000 visits within the 30 days after the snapshot, likeliest first.

How it works
-------------
Each game is scored by a logistic regression fitted on the 12 public
practice snapshots (2,325 eligible games, 68 breakouts).  The features
describe the game's recent level, how fast its daily visits are growing,
and whether that growth is still alive or already fading:

* level: the median of the last few non-zero daily counts, and the mean of
  the last 3 days;
* growth: log-linear slopes of the daily counts over the last 4, 7 and 14
  days, computed after winsorising each day at 3x the segment median, so a
  single huge day cannot fake a trend;
* staying power: the share of visits that became favorites, and the
  average session length, which the simulation ties, noisily, to how long
  growth lasts;
* spike decay: the last day as a share of the last week's peak, and the
  recent 3-day mean as a share of the peak.  A one-day spike that has
  already faded to under 60% of its peak never broke out in the practice
  data, so such games are pushed hard down the list;
* new launches (age 1-4 days, few non-zero days) get their own features:
  day-over-day growth of the first days, recent level, session length and
  favorites share, since they have no slope to measure yet;
* interactions: the favorites share times the log session length (staying
  power compounds), and the 14-day slope times the log level (growth from
  a higher base is worth more than the same slope from nothing);
* snapshot-relative standing: the percentile of the game's recent level
  and 3-day mean among the eligible games in the same snapshot, which
  normalises across quiet and viral weeks, where absolute levels differ.

The week kind is not in the snapshot, so it is read from the platform
drift: the ratio of total daily visits on the last day to the first day
(Rtot), the same ratio over established games (visits >= 25,000, Rest),
and the share of established games whose last day beat their first day
(frac_up).  In the practice data a week where nothing broke out has
Rtot below 1.0 and Rest around 0.81, while even a quiet week has Rtot
above 1.17 and Rest above 0.93, so a week that is clearly down on both
measures gets an empty list (the only answer that passes a no-breakout
week).  Otherwise the number of picks follows the kind: quiet weeks have
only 2-4 breakouts, so extra picks dilute the score and only the top 2 go
out; normal weeks take the top 6, since they hold 4-8 breakouts and a
sixth pick is free upside when six or more break out while costing little
when fewer do; viral weeks have more breakouts than picks, so all 10 go
out.

Everything is deterministic: no randomness, no clock, no network, and
ties break on the game id, so two runs write identical bytes.
"""

import json
import math
import os
import statistics

INPUT_DIR = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
OUTPUT_DIR = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")

# Logistic-regression weights, fitted on the 12 public practice snapshots
# (2,325 eligible games, 68 breakouts) with L2 penalty 1.0 and the breakout
# examples weighted 3x, since they are only 3% of the games.  The features
# are standardised with MU/SD below; W's last entry is the intercept.
# Leave-one-case-out validation of this fit passes 11 of 12 practice
# snapshots at a mean DCG of 0.713 (the previous fit: 0.691).
FEATS = ["log_lvl", "log_rec", "log_vis", "s7", "s4", "s14", "s7sq", "spike",
         "lom", "decay", "favr", "log_sess", "log_age", "nz", "need", "age1",
         "young", "old", "s_lom", "s4_lvl", "dod", "dod_young", "rec_young",
         "sess_young", "favr_young", "favr_x_sess", "s14_lvl", "rec_pct",
         "lvl_pct"]
MU = [2.0211, 2.0333, 3.5002, 0.0079, 0.0025, 0.0107, 0.0122, 2.8502, 0.7386,
      0.7039, 0.0525, 1.0683, 1.5516, 11.9316, 3.4942, 0.0224, 0.1273, 0.3037,
      0.0154, -0.0015, 0.0046, -0.0008, 0.3048, 0.1334, 0.0066, 0.0611,
      0.0278, 0.5032, 0.5043]
SD = [0.6768, 0.6902, 0.5717, 0.11, 0.1915, 0.0641, 0.0279, 3.1013, 0.2431,
      0.1948, 0.0298, 0.2693, 0.6869, 4.0278, 0.031, 0.1479, 0.3333, 0.4598,
      0.064, 0.4542, 0.3601, 0.0919, 0.8173, 0.3627, 0.0206, 0.0435, 0.15,
      0.2881, 0.287]
W = [0.1739, 0.0393, 0.262, -0.0576, -0.1533, 0.1053, -0.0952, -0.3086,
     0.2184, 0.109, 0.1746, 0.2632, -0.0334, 0.0115, 0.0216, 0.2874, 0.0541,
     -0.1272, 0.394, 0.0807, 0.0865, 0.0266, 0.1438, 0.1564, 0.0815, 0.1442,
     0.5521, 0.1483, 0.3541, -3.507374]

# Picks per week kind, chosen by a grid search over leave-one-case-out
# predictions (quiet 2-5 x normal 4-8 x viral 8-10): 2/6/10 wins.
PICKS = {"quiet": 2, "normal": 6, "viral": 10}


def _median(xs):
    return float(statistics.median(xs)) if xs else 0.0


def _wslope(seg, cap_mult=3.0):
    """Log-linear slope per day over a segment, winsorised at cap x median.

    Returns 0.0 when fewer than 3 positive days are available.
    """
    if not seg:
        return 0.0
    med = _median(seg)
    cap = cap_mult * max(1.0, med)
    # winsorise: values above the cap count at the cap
    pts = [(i, math.log(min(v, cap))) for i, v in enumerate(seg) if v > 0]
    if len(pts) < 3:
        return 0.0
    n = len(pts)
    mx = sum(p[0] for p in pts) / n
    my = sum(p[1] for p in pts) / n
    den = sum((p[0] - mx) ** 2 for p in pts)
    if den == 0:
        return 0.0
    return sum((p[0] - mx) * (p[1] - my) for p in pts) / den


def _level(d):
    """Recent level and 3-day mean of a daily-visits series.

    The level is the median of the last five non-zero daily counts, so a
    single huge day cannot set it.
    """
    tailnz = [v for v in d[-5:] if v > 0]
    lvl = _median(tailnz) if tailnz else 0.0
    rec = sum(d[-3:]) / 3.0 if d else 0.0
    return lvl, rec


def game_features(game, rec_pct=0.5, lvl_pct=0.5):
    """Feature dict for one game record, in FEATS order.

    rec_pct / lvl_pct are the game's percentile of recent 3-day mean and
    level among the eligible games of its snapshot (0..1), computed by
    rank_snapshot; they default to the median when unknown.
    """
    d = game.get("daily_visits") or []
    visits = game["visits"]
    fav = game["favorites"]
    sess = game["avg_session_min"]
    age = game["days_since_release"]
    tail = d[-7:]
    med7 = _median(tail)
    lvl, rec = _level(d)
    s7 = _wslope(d[-7:])
    s4 = _wslope(d[-4:])
    s14 = _wslope(d)
    mx7 = max(tail) if tail else 0
    lom = tail[-1] / max(1.0, mx7)
    decay = rec / max(1.0, mx7)
    spike = mx7 / max(1.0, med7)
    nzlist = [v for v in d if v > 0]
    dod = (nzlist[-1] / max(1.0, nzlist[-2])) if len(nzlist) >= 2 else 1.0
    dod = math.log(max(0.05, min(5.0, dod)))
    favr = fav / max(1, visits)
    log_lvl = math.log10(max(1.0, lvl))
    log_rec = math.log10(max(1.0, rec))
    log_sess = math.log10(max(0.5, sess))
    young = age <= 4
    return {
        "log_lvl": log_lvl,
        "log_rec": log_rec,
        "log_vis": math.log10(max(1, visits)),
        "s7": s7,
        "s4": s4,
        "s14": s14,
        "s7sq": s7 * s7,
        "spike": min(spike, 10.0),
        "lom": lom,
        "decay": decay,
        "favr": favr,
        "log_sess": log_sess,
        "log_age": math.log10(max(1, age)),
        "nz": len(nzlist),
        "need": math.log10(max(1.0, (100000 - visits) / 30.0)),
        "age1": 1.0 if age == 1 else 0.0,
        "young": 1.0 if young else 0.0,
        "old": 1.0 if age >= 100 else 0.0,
        "s_lom": s7 * lom,
        "s4_lvl": s4 * log_lvl,
        "dod": dod,
        "dod_young": dod if young else 0.0,
        "rec_young": log_rec if young else 0.0,
        "sess_young": log_sess if young else 0.0,
        "favr_young": favr if young else 0.0,
        "favr_x_sess": favr * log_sess,
        "s14_lvl": s14 * log_lvl,
        "rec_pct": rec_pct,
        "lvl_pct": lvl_pct,
    }


def breakout_prob(feat):
    """Logistic probability that the game breaks out."""
    z = W[-1]
    for name, mu, sd, w in zip(FEATS, MU, SD, W):
        z += w * (feat[name] - mu) / sd
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def week_kind(games):
    """Classify the week from platform drift; returns (kind, is_no_breakout).

    kind is one of "quiet", "normal", "viral".  A week is called
    no-breakout only when the platform is clearly down on two independent
    measures at once.
    """
    if not games:
        return "quiet", True
    first = sum(g["daily_visits"][0] for g in games if g["daily_visits"])
    last = sum(g["daily_visits"][-1] for g in games if g["daily_visits"])
    rtot = last / max(1, first)
    est = [g for g in games if g["visits"] >= 25000 and g["daily_visits"]]
    if est:
        efirst = sum(g["daily_visits"][0] for g in est)
        elast = sum(g["daily_visits"][-1] for g in est)
        rest = elast / max(1, efirst)
        frac_up = sum(1 for g in est if g["daily_visits"][-1] > g["daily_visits"][0]) / len(est)
    else:
        rest = rtot
        frac_up = 0.5
    if frac_up < 0.28 and rest < 0.88:
        return "quiet", True
    # Median log growth of eligible games with enough history, used only to
    # settle weeks whose total ratio lands near a boundary.
    diffs = []
    for g in games:
        if g["visits"] >= 25000:
            continue
        d = g["daily_visits"]
        nz = [v for v in d if v > 0]
        if len(nz) >= 6 and d:
            diffs.append(math.log(max(1.0, sum(d[-3:]) / 3.0))
                         - math.log(max(1.0, sum(d[:3]) / 3.0)))
    med_diff = _median(diffs)
    if rtot < 1.30:
        kind = "quiet"
        if 1.24 <= rtot < 1.36 and med_diff > 0.03:
            kind = "normal"
    elif rtot < 1.70:
        kind = "normal"
        if 1.64 <= rtot < 1.76 and med_diff > 0.30:
            kind = "viral"
    else:
        kind = "viral"
    return kind, False


def rank_snapshot(snapshot):
    """Return the ranked list of game ids for one snapshot dict."""
    games = snapshot.get("games") or []
    eligible = [g for g in games if g.get("visits", 0) < 25000]
    if not eligible:
        return []
    kind, no_breakout = week_kind(games)
    if no_breakout:
        return []
    # Snapshot-relative standing for the percentile features: each game's
    # recent level and 3-day mean as a percentile among the eligible games.
    levels = [_level(g.get("daily_visits") or []) for g in eligible]
    recs = [r for _, r in levels]
    lvls = [v for v, _ in levels]
    scored = []
    for g, (lvl, rec) in zip(eligible, levels):
        rec_pct = sum(1 for r in recs if r <= rec) / len(recs)
        lvl_pct = sum(1 for v in lvls if v <= lvl) / len(lvls)
        p = breakout_prob(game_features(g, rec_pct, lvl_pct))
        scored.append((-p, g["id"]))
    scored.sort()
    return [gid for _, gid in scored[:PICKS[kind]]]


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    names = sorted(n for n in os.listdir(INPUT_DIR) if n.endswith(".in"))
    for name in names:
        case = name[:-3]
        with open(os.path.join(INPUT_DIR, name), "r", encoding="utf-8") as fh:
            snapshot = json.load(fh)
        ranked = rank_snapshot(snapshot)
        out_path = os.path.join(OUTPUT_DIR, case + ".out")
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump({"ranked": ranked}, fh)
            fh.write("\n")


if __name__ == "__main__":
    main()
