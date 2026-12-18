#!/usr/bin/env python3
"""Deterministic Scarlet Gambit Policy v3.3 (Script-Ready).

Eliminates every vague prose rule in v3.2.md so automation scripts
(e.g. silverpalace-auto) can execute the exact same policy without an LLM:
  1. Exact hand classification & best 1-5 card play selection via scorer.py.
  2. Deterministic informant ordering (additive left -> multiplicative right).
  3. Exact 1.5x full-slot swap formula via scorer.py benchmark evaluation.
  4. Exact shop budget, buffer, lager-cap (<=2), fate-protection, & reroll rules.
  5. Exact discard reserve (窮途之冠 >=2) & seal trigger thresholds.
  6. Validation-mode R5 stop-loss defaults to flag_only (no sample truncation).
"""
from collections import Counter
from itertools import combinations
import json
try:
    import scorer
except Exception:
    import scorer_v4 as scorer

RANK_ORDER = {"2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8, "9": 9, "10": 10, "J": 11, "Q": 12, "K": 13, "A": 14}
MULT_INFORMANTS = {"順與從", "親與愛", "最後一戰", "加冕"}
CORE_BASES = {"奇巧之冠", "偶合之冠", "窮途之冠", "同謀"}
SUIT_CROWNS = {"血薔之冠", "長風之冠", "霜雪之冠", "金月之冠"}
LAGER_TO_HAND = {
    "雙料拉格": "雙發",
    "煙熏拉格": "三二互證",
    "煙燻拉格": "三二互證",
    "同心拉格": "同族",
    "五月拉格": "連環",
    "三花拉格": "三方",
    "琥珀拉格": "成對",
    "完美拉格": "族中秘聞",
    "四彩拉格": "四家族",
    "孤獨拉格": "散證",
}

BENCHMARK_HANDS = {
    "dual_base": ("雙發", ["10R", "10F", "7S", "7M"], ["5R"]),
    "full_house": ("三二互證", ["QR", "QF", "QS", "8M", "8R"], []),
    "flush": ("同族", ["AR", "KR", "9R", "6R", "4R"], []),
    "straight": ("連環", ["10R", "9F", "8S", "7M", "6R"], []),
}


def order_informants(informants: list[str]) -> list[str]:
    """Hard constraint: additive informants left, multiplicative informants right."""
    left = [x for x in informants if x not in MULT_INFORMANTS]
    right = [x for x in informants if x in MULT_INFORMANTS]
    return left + right


def _is_straight(ranks: list[int], allow_gap: bool = False) -> bool:
    if len(ranks) != 5 or len(set(ranks)) != 5:
        return False
    s = sorted(ranks)
    max_step = 2 if allow_gap else 1
    if all(1 <= s[i + 1] - s[i] <= max_step for i in range(4)):
        return True
    if 14 in s:
        s_low = sorted(1 if r == 14 else r for r in s)
        if all(1 <= s_low[i + 1] - s_low[i] <= max_step for i in range(4)):
            return True
    return False


def classify_play(cards: list[dict], allow_gap_straight: bool = False):
    n = len(cards)
    if not (1 <= n <= 5):
        raise ValueError("Play must contain 1 to 5 cards")

    suits = [c["suit"] for c in cards]
    ranks = [c["rank"] for c in cards]
    rank_vals = [RANK_ORDER[r] for r in ranks]
    counts = Counter(ranks)
    freq = sorted(counts.items(), key=lambda kv: (-kv[1], -RANK_ORDER[kv[0]]))

    is_flush = (n == 5 and len(set(suits)) == 1)
    is_straight = _is_straight(rank_vals, allow_gap=allow_gap_straight)

    if is_flush and is_straight:
        return "族中秘聞", cards, []
    if freq[0][1] == 4:
        r4 = freq[0][0]
        return "四家族", [c for c in cards if c["rank"] == r4], [c for c in cards if c["rank"] != r4]
    if n == 5 and freq[0][1] == 3 and len(freq) >= 2 and freq[1][1] == 2:
        return "三二互證", cards, []
    if is_flush:
        return "同族", cards, []
    if is_straight:
        return "連環", cards, []
    if freq[0][1] == 3:
        r3 = freq[0][0]
        return "三方", [c for c in cards if c["rank"] == r3], [c for c in cards if c["rank"] != r3]
    if len(freq) >= 2 and freq[0][1] == 2 and freq[1][1] == 2:
        pair_ranks = {freq[0][0], freq[1][0]}
        return "雙發", [c for c in cards if c["rank"] in pair_ranks], [c for c in cards if c["rank"] not in pair_ranks]
    if freq[0][1] == 2:
        r2 = freq[0][0]
        return "成對", [c for c in cards if c["rank"] == r2], [c for c in cards if c["rank"] != r2]
    best_r = max(ranks, key=lambda r: RANK_ORDER[r])
    scored = False
    sc, kk = [], []
    for c in cards:
        if not scored and c["rank"] == best_r:
            sc.append(c)
            scored = True
        else:
            kk.append(c)
    return "散證", sc, kk


def select_best_play(
    hand_raw: list[str],
    hand_levels: dict[str, int],
    informants: list[str],
    discards_left: int,
    plays_left: int,
    stacks: dict[str, float] | None = None,
) -> dict:
    cards = [scorer.parse_card(s) for s in hand_raw]
    allow_gap = "跳躍" in informants
    ordered_inf = order_informants(informants)
    best = None

    for k in range(1, min(5, len(cards)) + 1):
        for combo in combinations(cards, k):
            combo_list = list(combo)
            ht, sc, kk = classify_play(combo_list, allow_gap_straight=allow_gap)
            lv = hand_levels.get(ht, 1)
            try:
                res = scorer.score_hand(
                    cards=sc,
                    hand_type=ht,
                    level=lv,
                    informants=ordered_inf,
                    discards_left=discards_left,
                    kickers=kk,
                    plays_left=plays_left,
                    stacks=stacks or {},
                )
            except ValueError:
                continue
            cand = {
                "play": [c["raw"] for c in combo_list],
                "hand_type": ht,
                "level": lv,
                "scoring_cards": [c["raw"] for c in sc],
                "kickers": [c["raw"] for c in kk],
                "score": res["score"],
                "confirmed": res["confirmed"],
                "warnings": res["warnings"],
            }
            if best is None or cand["score"] > best["score"]:
                best = cand
    return best


def detect_branch(informants: list[str], hand_levels: dict[str, int]) -> tuple[str, bool]:
    inf_set = set(informants)
    if "跳躍" in inf_set and ({"流淌之冠", "順與從", "承繼之冠"} & inf_set):
        return "straight", True
    base_cnt = len(inf_set & CORE_BASES)
    crown_cnt = len(inf_set & SUIT_CROWNS)
    max_lv = max(hand_levels.values(), default=1)

    if base_cnt >= 2:
        return "dual_base", True
    if (base_cnt == 1 and crown_cnt >= 1) or ("親與愛" in inf_set) or hand_levels.get("同族", 1) >= 3:
        formed = (crown_cnt >= 1 or "親與愛" in inf_set) and (hand_levels.get("同族", 1) >= 2 or len(informants) >= 3)
        return "flush", formed
    if hand_levels.get("三二互證", 1) >= 3:
        return "full_house", len(informants) >= 2
    formed = (len(informants) >= 3 and max_lv >= 2)
    return "dual_base", formed


def evaluate_swap(
    candidate: str,
    informants: list[str],
    fate_slots: set[int],
    branch: str,
    hand_levels: dict[str, int],
    discards_left: int = 2,
    plays_left: int = 2,
    swap_ratio: float = 1.5,
) -> dict:
    ht, sc_raw, kk_raw = BENCHMARK_HANDS.get(branch, BENCHMARK_HANDS["dual_base"])
    lv = hand_levels.get(ht, 1)
    sc = [scorer.parse_card(x) for x in sc_raw]
    kk = [scorer.parse_card(x) for x in kk_raw]

    base_score = scorer.score_hand(sc, ht, lv, order_informants(informants), discards_left, kk, plays_left)["score"]

    if len(informants) < 5:
        new_inf = order_informants(informants + [candidate])
        new_score = scorer.score_hand(sc, ht, lv, new_inf, discards_left, kk, plays_left)["score"]
        return {"action": "buy_into_empty_slot", "gain_ratio": round(new_score / max(base_score, 1), 3), "base_score": base_score, "new_score": new_score}

    best_idx, best_ratio, best_new = None, 0.0, base_score
    for idx in range(len(informants)):
        if idx in fate_slots:
            continue
        trial = informants[:idx] + [candidate] + informants[idx + 1:]
        new_score = scorer.score_hand(sc, ht, lv, order_informants(trial), discards_left, kk, plays_left)["score"]
        ratio = new_score / max(base_score, 1)
        if ratio > best_ratio:
            best_ratio, best_idx, best_new = ratio, idx, new_score

    if best_idx is not None and best_ratio >= swap_ratio:
        return {"action": "swap", "replace_slot": best_idx, "replace_name": informants[best_idx], "gain_ratio": round(best_ratio, 3), "base_score": base_score, "new_score": best_new}
    return {"action": "skip", "best_ratio": round(best_ratio, 3), "threshold": swap_ratio}


def decide_shop_action(
    round_num: int,
    info: int,
    reroll_cost: int,
    shop_items: list[dict],
    informants: list[str],
    fate_slots: set[int],
    hand_levels: dict[str, int],
    invested_lagers: set[str],
    difficulty: str = "IV",
) -> dict:
    branch, formed = detect_branch(informants, hand_levels)
    decisions = []

    for item in shop_items:
        name = item["name"]
        price = int(item["price"])
        kind = item["kind"]
        is_fate = bool(item.get("fate", False))

        if price > info:
            continue
        if round_num == 1 and price >= 10:
            decisions.append({"item": name, "action": "reject", "reason": "R1_price>=10"})
            continue
        if round_num < 6 and price > 8 and not formed:
            decisions.append({"item": name, "action": "reject", "reason": "pre_R6_price>8_unformed"})
            continue
        if kind == "lager":
            target_hand = LAGER_TO_HAND.get(name)
            if target_hand not in invested_lagers and len(invested_lagers) >= 2:
                decisions.append({"item": name, "action": "reject", "reason": "lager_cap_2_reached"})
                continue
            if target_hand in ("散證", "四家族", "族中秘聞"):
                decisions.append({"item": name, "action": "reject", "reason": "low_floor_lager"})
                continue
            decisions.append({"item": name, "action": "buy", "priority": 2, "price": price, "reason": f"lager_{target_hand}"})
        elif kind == "informant":
            if difficulty in ("VI", "VIII") and is_fate and name not in (CORE_BASES | SUIT_CROWNS | MULT_INFORMANTS | {"流淌之冠", "承繼之冠", "血親之冠", "同樂之冠"}):
                decisions.append({"item": name, "action": "reject", "reason": "fate_trap_protection"})
                continue
            if info - price < 4 and price > 5 and len(informants) >= 3:
                decisions.append({"item": name, "action": "reject", "reason": "info_buffer<4"})
                continue
            if name in scorer.EFFECTS:
                ev = evaluate_swap(name, informants, fate_slots, branch, hand_levels)
                if ev["action"] in ("buy_into_empty_slot", "swap") and ev["gain_ratio"] > 1.05:
                    decisions.append({"item": name, "action": ev["action"], "priority": 1, "price": price, "eval": ev})
                else:
                    decisions.append({"item": name, "action": "reject", "reason": f"low_gain_{ev.get('best_ratio', ev.get('gain_ratio'))}"})
            else:
                decisions.append({"item": name, "action": "reject", "reason": "unmodeled_informant"})
        elif kind == "seal":
            if name in ("生息", "振翅", "結晶", "樹光", "趨光") and branch == "flush" and price <= 2:
                decisions.append({"item": name, "action": "buy", "priority": 3, "price": price, "reason": "flush_convert_seal"})
            elif name in ("獻禮", "取悅", "矯飾") and round_num >= 6 and info - price >= 0:
                decisions.append({"item": name, "action": "buy", "priority": 3, "price": price, "reason": "late_mult_seal"})

    buys = sorted([d for d in decisions if d["action"] in ("buy", "buy_into_empty_slot", "swap")], key=lambda x: (x["priority"], x["price"]))
    if buys:
        return {"branch": branch, "formed": formed, "decision": buys[0], "all_evals": decisions}

    can_reroll = (info >= 10 and reroll_cost <= 5 and info - reroll_cost >= 4)
    return {
        "branch": branch,
        "formed": formed,
        "decision": {"action": "reroll" if can_reroll else "leave_shop", "reroll_cost": reroll_cost},
        "all_evals": decisions,
    }


def check_discard_and_seal(
    score_gap: int,
    plays_left: int,
    discards_left: int,
    best_play_score: int,
    informants: list[str],
    has_mult_seal: bool,
) -> dict:
    min_reserve = 2 if "窮途之冠" in informants else 0
    can_discard = discards_left > min_reserve
    needed_per_play = score_gap / max(plays_left, 1)

    use_seal = False
    seal_reason = None
    if has_mult_seal and plays_left <= 2 and best_play_score < needed_per_play:
        use_seal = True
        seal_reason = "last_2_plays_below_pace"

    if best_play_score >= score_gap:
        move = "play_now_clear"
    elif best_play_score >= needed_per_play:
        move = "play_now_on_pace"
    elif can_discard:
        move = "discard_for_upgrade"
    else:
        move = "play_now_forced"

    return {
        "move": move,
        "use_seal": use_seal,
        "seal_reason": seal_reason,
        "needed_per_play": round(needed_per_play, 1),
        "best_play_score": best_play_score,
        "discard_reserve_min": min_reserve,
    }


def check_r5_stop_loss(
    round_num: int,
    informants: list[str],
    hand_levels: dict[str, int],
    recent_plays_left: list[int],
    validation_mode: bool = True,
) -> dict:
    branch, formed = detect_branch(informants, hand_levels)
    struggling = (len(recent_plays_left) >= 2 and all(p == 0 for p in recent_plays_left[-2:]))
    triggered = (round_num >= 5 and not formed and struggling)
    action = "flag_only_continue" if (triggered and validation_mode) else ("restart" if triggered else "continue")
    return {"triggered": triggered, "action": action, "branch": branch, "formed": formed}


if __name__ == "__main__":
    hand = ["AR", "KR", "QR", "10R", "9R", "8M", "5S", "2F"]
    best = select_best_play(hand, {"同族": 1}, ["血薔之冠", "親與愛"], discards_left=2, plays_left=4)
    print("BEST PLAY:", json.dumps(best, ensure_ascii=False))
    shop = decide_shop_action(
        round_num=1,
        info=15,
        reroll_cost=4,
        shop_items=[
            {"name": "奇數至上", "price": 13, "kind": "informant"},
            {"name": "血薔之冠", "price": 5, "kind": "informant"},
            {"name": "煙熏拉格", "price": 3, "kind": "lager"},
        ],
        informants=[],
        fate_slots=set(),
        hand_levels={"雙發": 1},
        invested_lagers=set(),
    )
    print("SHOP:", json.dumps(shop["decision"], ensure_ascii=False))
    sl = check_r5_stop_loss(5, ["血薔之冠"], {"雙發": 1}, [0, 0], validation_mode=True)
    print("R5 STOP LOSS:", json.dumps(sl, ensure_ascii=False))
    hc = select_best_play(["AR", "KF", "9S", "6M", "2R"], {"散證": 1}, [], discards_left=0, plays_left=1)
    assert hc is not None and hc["hand_type"] == "散證", f"High card play failed: {hc}"
    print("HIGH CARD:", json.dumps(hc, ensure_ascii=False))
