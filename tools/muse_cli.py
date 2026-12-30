#!/usr/bin/env python3
"""Deterministic Scarlet Gambit decision CLI for external VM operators (Muse).

Zero third-party dependencies (Python 3.10+ stdlib only).
Reuses tools/scorer.py, data/rules.json, and data/items.json.
"""
import argparse
from collections import Counter
from itertools import combinations
import json
import pathlib
import random
import sys

TOOLS_DIR = pathlib.Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import scorer

RANK_ORDER = {
    "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8,
    "9": 9, "10": 10, "J": 11, "Q": 12, "K": 13, "A": 14,
}
ALL_RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]
ALL_SUITS = ["R", "F", "S", "M"]

LAGER_INFO = {
    "琥珀拉格": ("成對", 15, 2),
    "雙料拉格": ("雙發", 20, 2),
    "三花拉格": ("三方", 20, 2),
    "煙熏拉格": ("三二互證", 25, 3),
    "同心拉格": ("同族", 15, 3),
    "五月拉格": ("連環", 30, 3),
    "四彩拉格": ("四家族", 40, 4),
    "完美拉格": ("族中秘聞", 40, 5),
    "孤獨拉格": ("散證", 10, 2),
}
ALLOWED_LAGERS = {"琥珀拉格", "雙料拉格", "三花拉格", "煙熏拉格", "同心拉格"}
BANNED_LAGERS = {"孤獨拉格", "四彩拉格", "完美拉格"}

S_CORES = {"雙射之冠", "飽和集", "苦修"}
BLUE_BASES = {"奇巧之冠", "節儉", "孿生之冠", "默契之冠", "上流階層"}
RED_BASES = {"偶合之冠", "窮途之冠", "雙子之冠", "二進之冠", "同謀"}
TRUE_MULTS = {"加冕", "親與愛", "順與從", "最後一戰"}
FATED_ALLOWED = S_CORES | TRUE_MULTS | {"奇巧之冠", "偶合之冠", "窮途之冠"}
RADIATE_CONFLICTS = {"棄子之冠", "二進之冠", "穩定結構"}
COMBAT_SEALS = {"取悅", "獻禮", "威懾", "升格", "賦權"}
SHOP_LATE_SEALS = {"取悅", "獻禮", "威懾"}
PAIR_HANDS = {"成對", "雙發", "三方", "三二互證", "四家族"}

# Common Simplified Chinese / OCR typo normalization
EXACT_ALIASES = {
    "双射之冠": "雙射之冠",
    "街尾": "銜尾之冠",
    "衔尾之冠": "銜尾之冠",
    "好细": "奸細",
    "奸细": "奸細",
    "煙燻拉格": "煙熏拉格",
    "烟熏拉格": "煙熏拉格",
    "趋光": "樹光",
    "结品": "結晶",
    "散证": "散證",
    "成对": "成對",
    "双发": "雙發",
    "连环": "連環",
    "三二互证": "三二互證",
    "族中秘闻": "族中秘聞",
}
S2T_CHARS = str.maketrans(
    "穷辐射数笼络饱赋权爱炼谋弃悦节俭战孤独趋观熏献继长风蔷矫饰众衔阶层顺与从双储亲跃乐孪进运稳结构镜银强盗蛰机迹变锁发证环连闻点对条",
    "窮輻射數籠絡飽賦權愛煉謀棄悅節儉戰孤獨趨觀熏獻繼長風薔矯飾眾銜階層順與從雙儲親躍樂孿進運穩結構鏡銀強盜蟄機跡變鎖發證環連聞點對條",
)


def _known_catalog() -> set[str]:
    items = scorer.TRUTH["items"]
    names = set(LAGER_INFO.keys()) | S_CORES | BLUE_BASES | RED_BASES | TRUE_MULTS | COMBAT_SEALS | {"輻射", "同盟", "跳躍", "棄子之冠", "穩定結構", "奸細", "安可"}
    for cat in ("informants", "lagers", "seals", "consumables"):
        for it in items.get(cat, []):
            names.add(it["name"])
    return names


KNOWN_CATALOG = _known_catalog()


def normalize_name(raw: str, warn_unknown: bool = True) -> str:
    s = raw.strip()
    if s in EXACT_ALIASES:
        return EXACT_ALIASES[s]
    if s in KNOWN_CATALOG:
        return s
    conv = s.translate(S2T_CHARS)
    if conv in EXACT_ALIASES:
        return EXACT_ALIASES[conv]
    if conv in KNOWN_CATALOG:
        return conv
    if warn_unknown and s and s != "-":
        print(f"WARN: UNKNOWN_ITEM {s}")
    return conv


def default_levels() -> dict[str, list[int]]:
    out = {}
    for name, val in scorer.TRUTH["hand_lv1"].items():
        if val:
            out[name] = [val[0], val[1]]
    return out


def load_state(path: pathlib.Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"State file not found: {path}. Run `init` first.")
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(path: pathlib.Path, state: dict) -> None:
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _is_straight(rank_vals: list[int], allow_gap: bool = False) -> bool:
    if len(rank_vals) != 5 or len(set(rank_vals)) != 5:
        return False
    s = sorted(rank_vals)
    step = 2 if allow_gap else 1
    if all(1 <= s[i + 1] - s[i] <= step for i in range(4)):
        return True
    if 14 in s:
        sl = sorted(1 if r == 14 else r for r in s)
        if all(1 <= sl[i + 1] - sl[i] <= step for i in range(4)):
            return True
    return False


def classify_play(cards: list[dict], allow_gap: bool = False, alliance: bool = False, radiate: bool = False):
    n = len(cards)
    suits = [({"R": "M", "F": "S"}.get(c["suit"], c["suit"]) if alliance else c["suit"]) for c in cards]
    ranks = [c["rank"] for c in cards]
    rvals = [RANK_ORDER[r] for r in ranks]
    counts = Counter(ranks)
    freq = sorted(counts.items(), key=lambda kv: (-kv[1], -RANK_ORDER[kv[0]]))

    is_flush = (n == 5 and len(set(suits)) == 1)
    is_straight = _is_straight(rvals, allow_gap=allow_gap)

    if is_flush and is_straight:
        ht, sc, kk = "族中秘聞", cards, []
    elif freq[0][1] == 4:
        r4 = freq[0][0]
        ht, sc, kk = "四家族", [c for c in cards if c["rank"] == r4], [c for c in cards if c["rank"] != r4]
    elif n == 5 and freq[0][1] == 3 and len(freq) >= 2 and freq[1][1] == 2:
        ht, sc, kk = "三二互證", cards, []
    elif is_flush:
        ht, sc, kk = "同族", cards, []
    elif is_straight:
        ht, sc, kk = "連環", cards, []
    elif freq[0][1] == 3:
        r3 = freq[0][0]
        ht, sc, kk = "三方", [c for c in cards if c["rank"] == r3], [c for c in cards if c["rank"] != r3]
    elif len(freq) >= 2 and freq[0][1] == 2 and freq[1][1] == 2:
        pr = {freq[0][0], freq[1][0]}
        ht, sc, kk = "雙發", [c for c in cards if c["rank"] in pr], [c for c in cards if c["rank"] not in pr]
    elif freq[0][1] == 2:
        r2 = freq[0][0]
        ht, sc, kk = "成對", [c for c in cards if c["rank"] == r2], [c for c in cards if c["rank"] != r2]
    else:
        br = max(ranks, key=lambda r: RANK_ORDER[r])
        scored, sc, kk = False, [], []
        for c in cards:
            if not scored and c["rank"] == br:
                sc.append(c)
                scored = True
            else:
                kk.append(c)
        ht = "散證"

    if radiate:
        return ht, list(cards), []
    return ht, sc, kk


def evaluate_combo(cards: list[dict], state: dict, disc: int, plays: int) -> dict:
    knowers = state.get("knowers", [])
    knames = [k["name"] for k in knowers]
    allow_gap = "跳躍" in knames
    alliance = "同盟" in knames
    radiate = "輻射" in knames

    ht, sc, kk = classify_play(cards, allow_gap=allow_gap, alliance=alliance, radiate=radiate)
    lv_pair = state.get("levels", {}).get(ht)
    if lv_pair:
        base_chips, base_mult = int(lv_pair[0]), int(lv_pair[1])
    else:
        base_chips, base_mult = scorer.resolve_hand_base(ht, 1)

    chips = base_chips + sum(c["chips"] for c in sc)
    mult = float(base_mult)
    ctx = {
        "cards": sc,
        "kickers": kk,
        "hand_type": ht,
        "informants": knames,
        "discards_left": disc,
        "plays_left": plays,
        "stacks": {},
    }

    for k in knowers:
        name = k["name"]
        if name == "二進之冠":
            if len(sc) == 2:
                mult += 15
        elif name == "雙射之冠":
            if ht in PAIR_HANDS:
                mult += 8
        elif name == "飽和集":
            if len(sc) == 5:
                mult += 4
        elif name in scorer.EFFECTS:
            fc, fm, mul, _, _ = scorer.EFFECTS[name](ctx)
            chips += fc
            mult += fm
            if mul != 1.0:
                mult *= mul
        # Apply knower growth & edition modifiers
        chips += int(k.get("growth_blue", 0))
        mult += float(k.get("growth_red", 0))
        if float(k.get("growth_mult", 1.0)) != 1.0:
            mult *= float(k.get("growth_mult", 1.0))
        ed = k.get("edition")
        if ed == "恐懼":
            chips += 50
        elif ed == "狡猾":
            mult += 10
        elif ed == "愉悅":
            mult *= 1.5

    return {"hand_type": ht, "score": round(chips * mult), "scoring_len": len(sc)}


def enumerate_plays(hand: list[dict], state: dict, disc: int, plays: int) -> list[dict]:
    out = []
    n = len(hand)
    for k in range(1, min(5, n) + 1):
        for idxs in combinations(range(n), k):
            combo = [hand[i] for i in idxs]
            ev = evaluate_combo(combo, state, disc=disc, plays=plays)
            out.append({
                "pos": [i + 1 for i in idxs],
                "idxs": set(idxs),
                "hand_type": ev["hand_type"],
                "score": ev["score"],
                "scoring_len": ev["scoring_len"],
            })
    out.sort(key=lambda x: (-x["score"], len(x["pos"])))
    return out


def pad_filter_cards(best: dict, hand: list[dict], state: dict, disc: int, plays: int) -> dict:
    knames = {k["name"] for k in state.get("knowers", [])}
    if len(best["pos"]) >= 5 or "輻射" in knames:
        return best
    counts = Counter(c["rank"] for c in hand)
    has_coronation = "加冕" in knames

    candidates = []
    for i, c in enumerate(hand):
        if i in best["idxs"]:
            continue
        if counts[c["rank"]] >= 2:
            continue
        if has_coronation and c["rank"] in ("K", "Q"):
            continue
        candidates.append((RANK_ORDER[c["rank"]], i))
    candidates.sort()

    chosen_idxs = sorted(best["idxs"])
    for _, idx in candidates:
        if len(chosen_idxs) >= 5:
            break
        trial_idxs = sorted(chosen_idxs + [idx])
        trial_cards = [hand[i] for i in trial_idxs]
        ev = evaluate_combo(trial_cards, state, disc=disc, plays=plays)
        if ev["hand_type"] == best["hand_type"] and ev["score"] >= best["score"]:
            if "二進之冠" in knames and ev["scoring_len"] != 2 and best["scoring_len"] == 2:
                continue
            chosen_idxs = trial_idxs
    if len(chosen_idxs) != len(best["pos"]):
        return {
            **best,
            "pos": [i + 1 for i in chosen_idxs],
            "idxs": set(chosen_idxs),
        }
    return best


def choose_discard(hand: list[dict], state: dict, disc: int, plays: int, pace: float, current_score: int) -> list[int] | None:
    knames = {k["name"] for k in state.get("knowers", [])}
    alliance = "同盟" in knames
    has_coronation = "加冕" in knames
    counts = Counter(c["rank"] for c in hand)

    # Candidate discard index sets (0-based, up to 5 cards)
    cands: set[tuple[int, ...]] = set()

    def add_keep(keep_fn):
        drop = tuple(sorted(
            (i for i, c in enumerate(hand) if not keep_fn(i, c)),
            key=lambda i: RANK_ORDER[hand[i]["rank"]],
        )[:5])
        if drop:
            cands.add(drop)

    # 1. Keep all pairs (and K/Q if 加冕)
    add_keep(lambda i, c: counts[c["rank"]] >= 2 or (has_coronation and c["rank"] in ("K", "Q")))
    # 2. Keep >=4 same suit
    suit_groups = (["RM", "FS"] if alliance else ["R", "F", "S", "M"])
    for sg in suit_groups:
        if sum(1 for c in hand if c["suit"] in sg) >= 4:
            add_keep(lambda i, c, sg=sg: c["suit"] in sg)
    # 3. Keep 4-card straight draw
    for start in range(2, 11):
        window = set(range(start, start + 5))
        present = {RANK_ORDER[c["rank"]] for c in hand} & window
        if len(present) >= 4:
            seen_r = set()
            keep_idxs = set()
            for i, c in enumerate(hand):
                rv = RANK_ORDER[c["rank"]]
                if rv in window and rv not in seen_r:
                    seen_r.add(rv)
                    keep_idxs.add(i)
            add_keep(lambda i, c, ki=keep_idxs: i in ki)
    # 4. Drop lowest 5 cards
    add_keep(lambda i, c: False)

    # Build remaining deck
    hand_raws = Counter(c["raw"] for c in hand)
    deck = []
    for r in ALL_RANKS:
        for s in ALL_SUITS:
            raw = f"{r}{s}"
            if hand_raws[raw] > 0:
                hand_raws[raw] -= 1
            else:
                deck.append(scorer.parse_card(raw))
    if len(deck) < 5:
        return None

    rng = random.Random("".join(c["raw"] for c in hand) + f"_{disc}_{plays}")
    samples = [rng.sample(deck, 5) for _ in range(32)]

    best_metric = (-1, -1.0)
    best_drop = None
    for drop in sorted(cands):
        kept = [hand[i] for i in range(len(hand)) if i not in drop]
        k = len(drop)
        hits = 0
        total_sc = 0
        for samp in samples:
            new_hand = kept + samp[:k]
            top_sc = enumerate_plays(new_hand, state, disc=disc - 1, plays=plays)[0]["score"]
            if top_sc >= pace:
                hits += 1
            total_sc += top_sc
        avg_sc = total_sc / len(samples)
        metric = (hits, avg_sc)
        if metric > best_metric:
            best_metric = metric
            best_drop = drop

    if best_drop is None:
        return None
    if plays > 1 and best_metric[1] <= current_score * 1.05:
        return None
    return [i + 1 for i in sorted(best_drop)]


def cmd_init(args, state_path: pathlib.Path) -> int:
    state = {
        "difficulty": args.diff.upper(),
        "total_rounds": args.rounds,
        "round": 1,
        "slots": args.slots,
        "money": args.money,
        "knowers": [],
        "levels": default_levels(),
        "locked_lagers": [],
        "seals": [],
        "played_counts": {},
    }
    save_state(state_path, state)
    print(f"OK: INIT {state['difficulty']} slots={state['slots']} money={state['money']}")
    return 0


def cmd_hand(args, state_path: pathlib.Path) -> int:
    state = load_state(state_path)
    hand = [scorer.parse_card(tok) for tok in args.cards.split() if tok.strip()]
    need = args.need
    plays = args.plays
    disc = args.disc
    pace = need / max(plays, 1)

    choices = enumerate_plays(hand, state, disc=disc, plays=plays)
    best = choices[0]
    knames = {k["name"] for k in state.get("knowers", [])}

    seal_hint = None
    combat_seals_held = [s for s in state.get("seals", []) if s in COMBAT_SEALS]

    # (a) Lethal priority
    if best["score"] >= need:
        print(f"ACTION: PLAY {best['pos']}")
        print(f"DETAIL: {best['hand_type']} est={best['score']} need={need} pace={round(pace)}")
        return 0

    # (b) 最後一戰 2-play scheduling (plays == 2, disc == 0)
    if "最後一戰" in knames and plays == 2 and disc == 0:
        last_choices = enumerate_plays(hand, state, disc=0, plays=1)
        for first in choices:
            for second in last_choices:
                if first["idxs"].isdisjoint(second["idxs"]) and first["score"] + second["score"] >= need:
                    print(f"ACTION: PLAY {first['pos']}")
                    print(f"DETAIL: {first['hand_type']} est={first['score']} need={need} pace={round(pace)}")
                    return 0

    # (c) On-pace floor play + junk filter
    if best["score"] >= 0.85 * pace or (plays > 1 and best["hand_type"] in {"三二互證", "四家族", "族中秘聞"}):
        padded = pad_filter_cards(best, hand, state, disc=disc, plays=plays)
        print(f"ACTION: PLAY {padded['pos']}")
        print(f"DETAIL: {padded['hand_type']} est={padded['score']} need={need} pace={round(pace)}")
        if plays <= 2 and best["score"] * plays < need and combat_seals_held:
            print(f"SEAL_HINT: USE {combat_seals_held[0]}")
        return 0

    # (d) Discard stop-loss
    reserve_disc = 3 if "苦修" in knames else (2 if "窮途之冠" in knames else 0)
    if plays == 1:
        reserve_disc = 0

    if disc > reserve_disc:
        drop = choose_discard(hand, state, disc=disc, plays=plays, pace=pace, current_score=best["score"])
        if drop:
            print(f"ACTION: DISCARD {drop}")
            print(f"DETAIL: {best['hand_type']} est={best['score']} need={need} pace={round(pace)}")
            if plays <= 2 and combat_seals_held:
                print(f"SEAL_HINT: USE {combat_seals_held[0]}")
            return 0

    # Fallback: play best with filter
    padded = pad_filter_cards(best, hand, state, disc=disc, plays=plays)
    print(f"ACTION: PLAY {padded['pos']}")
    print(f"DETAIL: {padded['hand_type']} est={padded['score']} need={need} pace={round(pace)}")
    if plays <= 2 and best["score"] * plays < need and combat_seals_held:
        print(f"SEAL_HINT: USE {combat_seals_held[0]}")
    return 0


def _bucket_gaps(knowers: list[dict]) -> dict[str, bool]:
    names = {k["name"] for k in knowers}
    has_blue = bool(names & BLUE_BASES) or any(k.get("edition") == "恐懼" for k in knowers)
    has_red = bool(names & RED_BASES) or any(k.get("edition") == "狡猾" for k in knowers)
    has_mult = bool(names & TRUE_MULTS) or any(k.get("edition") == "愉悅" for k in knowers)
    return {"blue": not has_blue, "red": not has_red, "mult": not has_mult}


def _knower_weight(name: str, edition: str | None, gaps: dict[str, bool], rnd: int) -> int:
    if name in S_CORES:
        if name == "苦修" and rnd > 7:
            return 4
        return 100
    w = 10
    if name in TRUE_MULTS or edition == "愉悅":
        w += 40 if gaps["mult"] else 25
    if name in BLUE_BASES or edition == "恐懼":
        w += 30 if gaps["blue"] else 15
    if name in RED_BASES or edition == "狡猾":
        w += 30 if gaps["red"] else 15
    return w


def _parse_shop_item(token: str) -> dict | None:
    tok = token.strip()
    if not tok or tok == "-":
        return None
    parts = tok.split(":")
    name = normalize_name(parts[0])
    cost = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
    tags = [t.strip() for t in parts[2].split("+")] if len(parts) >= 3 and parts[2].strip() else []
    fated = "宿命" in tags
    edition = next((t for t in tags if t in ("恐懼", "狡猾", "愉悅")), None)
    if name in LAGER_INFO:
        kind = "lager"
    elif name in COMBAT_SEALS or any(s["name"] == name for s in scorer.TRUTH["items"].get("seals", [])):
        kind = "seal"
    else:
        kind = "knower"
    return {"name": name, "cost": cost, "fated": fated, "edition": edition, "kind": kind}


def cmd_shop(args, state_path: pathlib.Path) -> int:
    state = load_state(state_path)
    money = args.money
    rnd = args.round
    rerolls = args.rerolls
    knowers = state.get("knowers", [])
    slots = state.get("slots", 5)
    locked = list(state.get("locked_lagers", []))
    seals = list(state.get("seals", []))
    knames = [k["name"] for k in knowers]

    # (a) Conflict check: 輻射 + 棄子之冠/二進之冠/穩定結構
    if "輻射" in knames:
        for idx, k in enumerate(knowers, 1):
            if k["name"] in RADIATE_CONFLICTS and not k.get("fated", False):
                print(f"ACTION: SELL {idx}")
                print(f"REASON: 輻射與{k['name']}衝突，優先賣出")
                return 0

    raw_items = [x for x in args.items.split(",")]
    shop_items = []
    for slot_idx, tok in enumerate(raw_items, 1):
        parsed = _parse_shop_item(tok)
        if parsed:
            parsed["slot"] = slot_idx
            shop_items.append(parsed)

    reserve = 0 if rnd >= 13 else 8
    gaps = _bucket_gaps(knowers)
    best_act = None  # (priority_score, action_str, reason_str, order_hint)

    for it in shop_items:
        name, cost, kind, fated, ed, slot = it["name"], it["cost"], it["kind"], it["fated"], it["edition"], it["slot"]

        if kind == "lager":
            if name in BANNED_LAGERS or name not in ALLOWED_LAGERS:
                continue
            ht = LAGER_INFO[name][0]
            if ht not in locked and len(locked) >= 2:
                continue
            if money - cost < reserve and rnd < 13:
                # Allow cheap lager if money >= cost and we have knowers or early build
                if money < cost:
                    continue
            if money >= cost:
                prio = 45 if ht in locked else 35
                cand = (prio, f"BUY {slot}", f"集中拉格({name}->{ht}) cost={cost} rem={money - cost}", None)
                if best_act is None or cand[0] > best_act[0]:
                    best_act = cand

        elif kind == "seal":
            if 10 <= rnd <= 13 and len(seals) < 2 and name in SHOP_LATE_SEALS:
                if money - cost >= reserve:
                    cand = (30, f"BUY {slot}", f"後段火漆印章({name}) cost={cost} rem={money - cost}", None)
                    if best_act is None or cand[0] > best_act[0]:
                        best_act = cand

        else:  # knower
            if fated and name not in FATED_ALLOWED:
                continue
            if "輻射" in knames and name in RADIATE_CONFLICTS:
                continue
            if name in knames:
                continue
            w = _knower_weight(name, ed, gaps, rnd)
            is_s = (name in S_CORES and not (name == "苦修" and rnd > 7))
            order_hint = "若買入乘算卡請移至知情者最底端" if (name in TRUE_MULTS or ed == "愉悅") else None

            if len(knowers) < slots:
                # Allow buying S-core or needed base if affordable (respect reserve unless S-core or R13 or slots < 3)
                eff_reserve = 0 if (is_s or rnd >= 13 or len(knowers) < 3) else reserve
                if money - cost >= eff_reserve and money >= cost:
                    tag = "S級成長核心" if is_s else "四桶補強"
                    cand = (w, f"BUY {slot}", f"{tag}({name}) cost={cost} rem={money - cost}", order_hint)
                    if best_act is None or cand[0] > best_act[0]:
                        best_act = cand
            else:
                # Full slots: consider SWAP if S-core or R13 All-in upgrade
                if is_s or (rnd >= 13 and w >= 40):
                    sell_cands = []
                    for k_idx, k in enumerate(knowers, 1):
                        if k.get("fated", False) or k["name"] in S_CORES:
                            continue
                        kw = _knower_weight(k["name"], k.get("edition"), gaps, rnd)
                        refund = int(k.get("paid", 4)) // 2
                        if money + refund >= cost and w > kw:
                            sell_cands.append((kw, k_idx, k["name"], refund))
                    if sell_cands:
                        sell_cands.sort()
                        _, sell_idx, sell_name, refund = sell_cands[0]
                        tag = "S級滿格換卡" if is_s else "R13末店All-in換卡"
                        cand = (w + 10, f"SWAP {sell_idx} {slot}", f"{tag}({sell_name}->{name}) cost={cost} rem={money + refund - cost}", order_hint)
                        if best_act is None or cand[0] > best_act[0]:
                            best_act = cand

    if best_act:
        print(f"ACTION: {best_act[1]}")
        print(f"REASON: {best_act[2]}")
        if best_act[3]:
            print(f"ORDER_HINT: {best_act[3]}")
        return 0

    # (e) Reroll or leave
    reroll_cost = 4 + rerolls
    need_reroll = (len(knowers) < slots) or gaps["blue"] or gaps["red"]
    if rnd < 13 and money >= 14 and reroll_cost <= 5 and need_reroll:
        print("ACTION: REROLL")
        print(f"REASON: 無可買項且餘額充足({money})，花{reroll_cost}刷新找底座/填槽")
        return 0

    print("ACTION: NEXT")
    print(f"REASON: 保留戰術現金({money})進入下一回合")
    return 0


def _print_sync_check(state: dict) -> None:
    knames = ",".join(k["name"] for k in state.get("knowers", []))
    lagers = ",".join(state.get("locked_lagers", []))
    print(
        f"SYNC_CHECK: R{state['round']} money={state['money']} "
        f"knowers={len(state['knowers'])}/{state['slots']} [{knames}] locked_lagers=[{lagers}]"
    )


def cmd_update(args, state_path: pathlib.Path) -> int:
    state = load_state(state_path)

    if args.buy_knower:
        parts = args.buy_knower.split(":")
        name = normalize_name(parts[0])
        paid = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
        tags = [t.strip() for t in parts[2].split("+")] if len(parts) >= 3 and parts[2].strip() else []
        fated = "宿命" in tags
        ed = next((t for t in tags if t in ("恐懼", "狡猾", "愉悅")), None)
        state["knowers"].append({
            "name": name, "edition": ed,
            "growth_red": 0, "growth_blue": 0, "growth_mult": 1.0,
            "fated": fated, "paid": paid,
        })
        state["money"] = max(0, state["money"] - paid)

    if args.sell_knower:
        target = normalize_name(args.sell_knower)
        for i, k in enumerate(state["knowers"]):
            if k["name"] == target:
                refund = int(k.get("paid", 4)) // 2
                state["knowers"].pop(i)
                state["money"] += refund
                break

    if args.buy_lager:
        name = normalize_name(args.buy_lager)
        if name in LAGER_INFO:
            ht, db, dr = LAGER_INFO[name]
            cur = state["levels"].get(ht, list(scorer.resolve_hand_base(ht, 1)))
            state["levels"][ht] = [cur[0] + db, cur[1] + dr]
            if ht not in state["locked_lagers"] and len(state["locked_lagers"]) < 2:
                state["locked_lagers"].append(ht)
            state["money"] = max(0, state["money"] - 3)

    if args.buy_seal:
        name = normalize_name(args.buy_seal)
        state["seals"].append(name)

    if args.use_seal:
        name = normalize_name(args.use_seal)
        if name in state["seals"]:
            state["seals"].remove(name)

    if args.reorder:
        new_order = [normalize_name(x) for x in args.reorder.split(",") if x.strip()]
        by_name = {k["name"]: k for k in state["knowers"]}
        reordered = [by_name[n] for n in new_order if n in by_name]
        for k in state["knowers"]:
            if k["name"] not in new_order:
                reordered.append(k)
        state["knowers"] = reordered

    if args.play_record:
        parts = args.play_record.split(":")
        ht = normalize_name(parts[0])
        sc_cnt = int(parts[1]) if len(parts) >= 2 else 0
        state["played_counts"][ht] = state["played_counts"].get(ht, 0) + 1
        for k in state["knowers"]:
            if k["name"] == "雙射之冠" and ht in PAIR_HANDS:
                k["growth_red"] = k.get("growth_red", 0) + 8
            elif k["name"] == "飽和集" and sc_cnt == 5:
                k["growth_red"] = k.get("growth_red", 0) + 4

    if args.round_end:
        if args.disc_left is not None:
            for k in state["knowers"]:
                if k["name"] == "苦修" and args.disc_left >= 3:
                    k["growth_mult"] = round(float(k.get("growth_mult", 1.0)) + 0.5, 2)
        if args.money is not None:
            state["money"] = args.money
        if args.next_round is not None:
            state["round"] = args.next_round

    save_state(state_path, state)
    _print_sync_check(state)
    return 0


def cmd_status(args, state_path: pathlib.Path) -> int:
    state = load_state(state_path)
    _print_sync_check(state)
    gaps = _bucket_gaps(state.get("knowers", []))
    missing = [k for k, v in [("傳聞底座", gaps["blue"]), ("可信度底座", gaps["red"]), ("乘算", gaps["mult"])] if v]
    print(f"BUCKETS_MISSING: {','.join(missing) if missing else 'NONE'}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Deterministic Scarlet Gambit CLI for Muse VM")
    p.add_argument("--state", default="run_state.json", help="Path to run_state.json")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init")
    p_init.add_argument("--diff", required=True)
    p_init.add_argument("--slots", type=int, default=5)
    p_init.add_argument("--money", type=int, default=15)
    p_init.add_argument("--rounds", type=int, default=14)

    p_hand = sub.add_parser("hand")
    p_hand.add_argument("--cards", required=True)
    p_hand.add_argument("--need", type=int, required=True)
    p_hand.add_argument("--plays", type=int, required=True)
    p_hand.add_argument("--disc", type=int, required=True)

    p_shop = sub.add_parser("shop")
    p_shop.add_argument("--money", type=int, required=True)
    p_shop.add_argument("--round", type=int, required=True)
    p_shop.add_argument("--rerolls", type=int, default=0)
    p_shop.add_argument("--items", required=True)

    p_upd = sub.add_parser("update")
    p_upd.add_argument("--buy-knower")
    p_upd.add_argument("--sell-knower")
    p_upd.add_argument("--buy-lager")
    p_upd.add_argument("--buy-seal")
    p_upd.add_argument("--use-seal")
    p_upd.add_argument("--reorder")
    p_upd.add_argument("--play-record")
    p_upd.add_argument("--round-end", action="store_true")
    p_upd.add_argument("--disc-left", type=int)
    p_upd.add_argument("--money", type=int)
    p_upd.add_argument("--next-round", type=int)

    sub.add_parser("status")
    return p


def main(argv: list[str] | None = None) -> int:
    p = build_parser()
    args = p.parse_args(argv)
    state_path = pathlib.Path(args.state)
    dispatch = {
        "init": cmd_init,
        "hand": cmd_hand,
        "shop": cmd_shop,
        "update": cmd_update,
        "status": cmd_status,
    }
    return dispatch[args.cmd](args, state_path)


if __name__ == "__main__":
    sys.exit(main())
