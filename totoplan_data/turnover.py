"""Turnover estimate and top-tier carryover from past results.

Spor Toto splits the prize pool over four tiers: 15 -> 45 %, 14 -> 18 %,
13 -> 17 %, 12 -> 20 %. Prizes in the operator results are per winning column.
The pool is 77.5 % of the turnover (Game.SPOR_TOTO.payoutRatio in the app).
When nobody hits 15, the 15-tier share rolls over to the next round.
"""

from statistics import median

SHARES = {15: 0.45, 14: 0.18, 13: 0.17, 12: 0.20}
PAYOUT_RATIO = 0.775


def pool_of(tiers, usable_tiers):
    """Pool from the usable tiers that had winners; None when none is usable.

    tiers: {tier: (count, prize per column)}.
    """
    num = den = 0.0
    for t in usable_tiers:
        count, prize = tiers[t]
        if count > 0:
            num += count * prize
            den += SHARES[t]
    return num / den if den > 0 else None


def chain(rounds):
    """Walk closed rounds in close order.

    rounds: list of (round_id, tiers or None), oldest first.
    Returns {round_id: info} with
      carry_in   carryover that came into the round (TL, None = unknown)
      carry_out  carryover that goes to the next round (None = unknown)
      pool       estimated pool of the round (None if not computable)
    """
    out = {}
    prev_out = None  # unknown before the first round
    for rid, tiers in rounds:
        carry_in = prev_out
        if tiers is None:
            out[rid] = {"carry_in": carry_in, "carry_out": None, "pool": None}
            prev_out = None
            continue
        usable = [14, 13, 12]
        if carry_in == 0:  # tier 15 is clean only when nothing rolled in
            usable = [15] + usable
        pool = pool_of(tiers, usable)
        if tiers[15][0] > 0:
            carry_out = 0.0
        elif pool is None:
            carry_out = None
        else:
            # Own 15-tier share plus what rolled in. Unknown carry_in -> unknown.
            carry_out = SHARES[15] * pool + carry_in if carry_in is not None else None
        out[rid] = {"carry_in": carry_in, "carry_out": carry_out, "pool": pool}
        prev_out = carry_out
    return out


def estimate_turnover(chained, order, last_n=8):
    """round(median(pool of the last N usable rounds) / 0.775, -5) or None."""
    pools = [chained[r]["pool"] for r in order
             if chained.get(r) and chained[r]["pool"] is not None]
    pools = pools[-last_n:]
    if not pools:
        return None
    return int(round(median(pools) / PAYOUT_RATIO, -5))
