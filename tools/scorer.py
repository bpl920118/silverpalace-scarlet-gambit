#!/usr/bin/env python3
"""Deterministic Scarlet Gambit scorer v4.
Reads base hand values, card chips, suits, and lager increments directly from
rules.json and items.json. Never silently zeroes unconfirmed rules.
"""
import argparse
import json
import pathlib
import re
import sys

BASE = pathlib.Path(__file__).parent


def load_json(name: str):
    stem = pathlib.Path(name).stem
    candidates = [
        BASE / name,
        BASE / "data" / name,
        BASE.parent / "data" / name,
        pathlib.Path.cwd() / name,
        pathlib.Path.cwd() / "data" / name,
        BASE / f"{stem}_v4.json",
    ]
    for p in candidates:
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
    raise FileNotFoundError(f"Required truth file not found or invalid JSON: {name}")


def _canonical_hand_name(raw: str) -> str:
    return re.sub(r"\(.*?\)", "", raw).strip()


def _parse_cxm(text: str):
    if not text or text == "TBD":
        return None
    m = re.fullmatch(r"\s*(\d+)\s*[xX×]\s*(\d+)\s*", text)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def _parse_lager_inc(effect: str):
    if not effect:
        return None
    m = re.search(r"\+(\d+)\s*傳聞\s*\+(\d+)\s*可信度/級", effect)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def load_truth():
    rules = load_json("rules.json")
    items = load_json("items.json")

    card_chips = {
        k: int(v)
        for k, v in rules["base_rules"]["card_chips"].items()
        if isinstance(v, int) and not isinstance(v, bool)
    }
    suits = dict(rules["suits"])

    hand_lv1 = {}
    for raw_name, val in rules["hand_types_lv1"].items():
        hand_lv1[_canonical_hand_name(raw_name)] = _parse_cxm(val)

    lager_inc = {}
    observed_levels = {}
    for lg in items.get("lagers", []):
        if not lg.get("hand"):
            continue
        hname = _canonical_hand_name(lg["hand"])
        lager_inc[hname] = _parse_lager_inc(lg.get("effect"))
        obs = {}
        for lv_str, cxm_str in (lg.get("levels") or {}).items():
            parsed = _parse_cxm(cxm_str)
            if parsed:
                obs[int(lv_str)] = parsed
        observed_levels[hname] = obs

    known_items = {it["name"]: it for it in items.get("informants", [])}
    return {
        "rules": rules,
        "items": items,
        "card_chips": card_chips,
        "suits": suits,
        "hand_lv1": hand_lv1,
        "lager_inc": lager_inc,
        "observed_levels": observed_levels,
        "known_items": known_items,
    }


TRUTH = load_truth()


def parse_card(s: str):
    s = s.strip().upper()
    if len(s) < 2:
        raise ValueError(f"Invalid card notation (need rank+suit e.g. AR, 10F): {s}")
    suit = s[-1]
    rank = s[:-1]
    if suit not in TRUTH["suits"]:
        raise ValueError(f"Unknown suit '{suit}' in card '{s}'. Valid: {list(TRUTH['suits'])}")
    if rank in TRUTH["card_chips"]:
        chips = TRUTH["card_chips"][rank]
    else:
        if not rank.isdigit() or not (2 <= int(rank) <= 10):
            raise ValueError(f"Invalid rank '{rank}' in card '{s}'")
        chips = int(rank)
    return {
        "raw": s,
        "rank": rank,
        "suit": suit,
        "chips": chips,
        "face": rank in ("J", "Q", "K"),
        "num_odd": rank in ("A", "3", "5", "7", "9"),
        "num_even": rank in ("2", "4", "6", "8", "10"),
        "parity_ambiguous": rank in ("J", "Q", "K"),
    }


def parse_stacks(raw: str):
    out = {}
    if not raw:
        return out
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise ValueError(f"Invalid stack format '{part}', expected Name=Value")
        k, v = part.split("=", 1)
        out[k.strip()] = float(v.strip())
    return out


def _suit_crown(suit_code: str):
    def fn(ctx):
        cnt = sum(1 for x in ctx["cards"] if x["suit"] == suit_code)
        return (0, 3 * cnt, 1.0, cnt > 0, [])
    return fn


def _odd_crown(ctx):
    cnt = sum(1 for x in ctx["cards"] if x["num_odd"])
    warns = ["UNCONFIRMED_CONFLICT(奇巧之冠): 12:22 抄錄記 +2 可信度 vs 13:19/cards.json 記 +31 傳聞，待實機核對"]
    amb = [x["raw"] for x in ctx["cards"] if x["parity_ambiguous"]]
    if amb:
        warns.append(f"UNCONFIRMED_PARITY(奇巧之冠): {amb} not counted until in-game parity verified")
    return (31 * cnt, 0, 1.0, cnt > 0, warns)


def _even_crown(ctx):
    cnt = sum(1 for x in ctx["cards"] if x["num_even"])
    warns = []
    amb = [x["raw"] for x in ctx["cards"] if x["parity_ambiguous"]]
    if amb:
        warns.append(f"UNCONFIRMED_PARITY(偶合之冠): {amb} not counted until in-game parity verified")
    return (0, 4 * cnt, 1.0, cnt > 0, warns)


def _coronation(ctx):
    cnt = sum(1 for x in ctx["cards"] if x["rank"] in ("K", "Q"))
    warns = []
    if cnt >= 1:
        warns.append("VERIFY_TIMING(加冕): modeled as 2^count in slot order; verify per-card vs slot timing")
    return (0, 0, float(2 ** cnt) if cnt > 0 else 1.0, cnt > 0, warns)


def _last_stand(ctx):
    if ctx["plays_left"] is None:
        return (0, 0, 1.0, False, ["MISSING_PARAM(最後一戰): pass --plays-left to evaluate"])
    trig = ctx["plays_left"] == 1
    return (0, 0, 3.0 if trig else 1.0, trig, [])


def _scaling_chips(name: str):
    def fn(ctx):
        if name not in ctx["stacks"]:
            return (0, 0, 1.0, False, [f"STATEFUL_UNMODELED({name}): pass --stacks {name}=<current_chips>"])
        val = int(ctx["stacks"][name])
        return (val, 0, 1.0, val > 0, [])
    return fn


def _pair_mult(bonus: int, name: str):
    def fn(ctx):
        h = ctx["hand_type"]
        warns = []
        if h in ("三方", "三二互證", "四家族"):
            warns.append(f"UNCONFIRMED_CONTAINS_PAIR({name}): hand={h}, currently only triggers on 成對/雙發")
        trig = h in ("成對", "雙發")
        return (0, bonus if trig else 0, 1.0, trig, warns)
    return fn


def _twopair_bonus(chips_b: int, mult_b: int, name: str):
    def fn(ctx):
        h = ctx["hand_type"]
        warns = []
        if h == "三二互證":
            warns.append(f"UNCONFIRMED_CONTAINS_TWOPAIR({name}): hand=三二互證, currently only triggers on 雙發")
        trig = h == "雙發"
        return (chips_b if trig else 0, mult_b if trig else 0, 1.0, trig, warns)
    return fn


EFFECTS = {
    "血薔之冠": _suit_crown("R"),
    "長風之冠": _suit_crown("F"),
    "霜雪之冠": _suit_crown("S"),
    "金月之冠": _suit_crown("M"),
    "流淌之冠": lambda ctx: (0, 12 if ctx["hand_type"] in ("連環", "族中秘聞") else 0, 1.0, ctx["hand_type"] in ("連環", "族中秘聞"), []),
    "承繼之冠": lambda ctx: (60 if ctx["hand_type"] in ("連環", "族中秘聞") else 0, 0, 1.0, ctx["hand_type"] in ("連環", "族中秘聞"), []),
    "血親之冠": lambda ctx: (60 if ctx["hand_type"] in ("同族", "族中秘聞") else 0, 0, 1.0, ctx["hand_type"] in ("同族", "族中秘聞"), []),
    "同樂之冠": lambda ctx: (0, 10 if ctx["hand_type"] in ("同族", "族中秘聞") else 0, 1.0, ctx["hand_type"] in ("同族", "族中秘聞"), []),
    "雙子之冠": _pair_mult(8, "雙子之冠"),
    "二進之冠": _pair_mult(15, "二進之冠"),
    "鏡中之冠": _twopair_bonus(0, 10, "鏡中之冠"),
    "孿生之冠": _twopair_bonus(50, 0, "孿生之冠"),
    "眾者之冠": lambda ctx: (0, 12 if ctx["hand_type"] in ("三方", "三二互證", "四家族") else 0, 1.0, ctx["hand_type"] in ("三方", "三二互證", "四家族"), [] if ctx["hand_type"] == "三方" else (["UNCONFIRMED_CONTAINS_TRIPS(眾者之冠)"] if ctx["hand_type"] in ("三二互證", "四家族") else [])),
    "三位之冠": lambda ctx: (80 if ctx["hand_type"] in ("三方", "三二互證", "四家族") else 0, 0, 1.0, ctx["hand_type"] in ("三方", "三二互證", "四家族"), []),
    "窮途之冠": lambda ctx: (0, 15 if ctx["discards_left"] >= 2 else 0, 1.0, ctx["discards_left"] >= 2, []),
    "順與從": lambda ctx: (0, 0, 3.0 if ctx["hand_type"] in ("連環", "族中秘聞") else 1.0, ctx["hand_type"] in ("連環", "族中秘聞"), []),
    "親與愛": lambda ctx: (0, 0, 2.0 if ctx["hand_type"] in ("同族", "族中秘聞") else 1.0, ctx["hand_type"] in ("同族", "族中秘聞"), []),
    "相衝突集": lambda ctx: (60 if len(ctx["cards"]) >= 2 and len({x["rank"] for x in ctx["cards"]}) == len(ctx["cards"]) else 0, 0, 1.0, len(ctx["cards"]) >= 2 and len({x["rank"] for x in ctx["cards"]}) == len(ctx["cards"]), []),
    "上流階層": lambda ctx: (30 * sum(1 for x in ctx["cards"] if x["face"]), 0, 1.0, any(x["face"] for x in ctx["cards"]), []),
    "首秀": lambda ctx: (0, 6 * sum(1 for x in ctx["cards"] if x["face"]), 1.0, any(x["face"] for x in ctx["cards"]), []),
    "奇巧之冠": _odd_crown,
    "偶合之冠": _even_crown,
    "加冕": _coronation,
    "同謀": lambda ctx: (0, 3 * len(ctx["informants"]), 1.0, len(ctx["informants"]) > 0, []),
    "棄子之冠": lambda ctx: (20 * len(ctx["kickers"]), 0, 1.0, len(ctx["kickers"]) > 0, []),
    "穩定結構": lambda ctx: (0, 10 if len(ctx["kickers"]) == 2 else 0, 1.0, len(ctx["kickers"]) == 2, []),
    "籠絡": lambda ctx: (
        (lambda cond: (50 if cond else 0, 0, 1.0, cond, []))(
            ctx["hand_type"] in ("連環", "族中秘聞")
            and max((sum(1 for x in ctx["cards"] if x["suit"] == su) for su in TRUTH["suits"]), default=0) >= 3
        )
    ),
    "節律之冠": _scaling_chips("節律之冠"),
    "節儉": _scaling_chips("節儉"),
    "最後一戰": _last_stand,
    "挑剔": lambda ctx: (0, 0, 1.0, False, []),
    "特權": lambda ctx: (0, 0, 1.0, False, []),
    "跳躍": lambda ctx: (0, 0, 1.0, False, []),
    "守財奴": lambda ctx: (0, 0, 1.0, False, []),
}


def resolve_hand_base(hand_type: str, level: int):
    if hand_type not in TRUTH["hand_lv1"]:
        raise ValueError(f"Unknown hand_type '{hand_type}'. Valid: {list(TRUTH['hand_lv1'])}")
    if level < 1:
        raise ValueError(f"level must be >= 1, got {level}")

    obs = TRUTH["observed_levels"].get(hand_type, {})
    if level in obs:
        return obs[level]

    lv1 = TRUTH["hand_lv1"][hand_type]
    if lv1 is None:
        raise ValueError(f"UNCONFIRMED_HAND_LV1: '{hand_type}' Lv1 is TBD in rules.json (observed levels: {sorted(obs)})")
    if level == 1:
        return lv1

    inc = TRUTH["lager_inc"].get(hand_type)
    if inc is None:
        raise ValueError(f"UNCONFIRMED_LAGER_INC: '{hand_type}' per-level growth is null/conflict in items.json")
    return lv1[0] + inc[0] * (level - 1), lv1[1] + inc[1] * (level - 1)


def score_hand(cards, hand_type, level, informants, discards_left=0, kickers=None, plays_left=None, stacks=None):
    kickers = kickers or []
    stacks = stacks or {}
    base_chips, base_mult = resolve_hand_base(hand_type, level)

    chips = base_chips + sum(x["chips"] for x in cards)
    mult = float(base_mult)
    log = [f"base {hand_type} Lv{level} (+scoring cards): chips={chips} mult={mult:g}"]
    warnings = []

    ctx = {
        "cards": cards,
        "kickers": kickers,
        "hand_type": hand_type,
        "informants": informants,
        "discards_left": discards_left,
        "plays_left": plays_left,
        "stacks": stacks,
    }

    for slot, name in enumerate(informants):
        if name not in TRUTH["known_items"]:
            warnings.append(f"UNKNOWN_ITEM_IN_JSON({name}): not found in items.json")
        fn = EFFECTS.get(name)
        if fn is None:
            msg = f"NO_EFFECT_MODEL({name}): unconfirmed in scorer"
            warnings.append(msg)
            log.append(f"slot{slot} {name}: {msg}")
            continue
        fc, fm, mul, trig, w = fn(ctx)
        warnings.extend(w)
        chips += fc
        mult += fm
        if mul != 1.0:
            mult *= mul
        log.append(f"slot{slot} {name}: triggered={trig} +{fc}chips +{fm}mult x{mul:g} -> chips={chips} mult={mult:g}")

    final_score = round(chips * mult)
    return {
        "chips": chips,
        "mult": mult,
        "score": final_score,
        "confirmed": len(warnings) == 0,
        "warnings": warnings,
        "log": log,
    }


def main():
    p = argparse.ArgumentParser(description="Deterministic Scarlet Gambit scorer v4")
    p.add_argument("--cards", required=True, help="Scoring cards comma list, e.g. AR,KF,10S")
    p.add_argument("--kickers", default="", help="Non-scoring cards comma list, e.g. 2M,5S")
    p.add_argument("--hand-type", required=True, help="Hand type in Chinese, e.g. 同族, 連環, 三二互證")
    p.add_argument("--level", type=int, default=1)
    p.add_argument("--informants", default="", help="Informants left-to-right comma list")
    p.add_argument("--discards-left", type=int, default=0)
    p.add_argument("--plays-left", type=int, default=None, help="Plays left BEFORE this hand (1 = last play)")
    p.add_argument("--stacks", default="", help="Stateful informant current bonuses, e.g. 節律之冠=45,節儉=50")
    p.add_argument("--json", action="store_true", help="Output JSON")
    a = p.parse_args()

    cards = [parse_card(s) for s in a.cards.split(",") if s.strip()]
    kickers = [parse_card(s) for s in a.kickers.split(",") if s.strip()]
    inf = [s.strip() for s in a.informants.split(",") if s.strip()]
    stacks = parse_stacks(a.stacks)

    try:
        res = score_hand(cards, a.hand_type, a.level, inf, a.discards_left, kickers, a.plays_left, stacks)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)

    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print("\n".join(res["log"]))
        for w in res["warnings"]:
            print(f"WARN: {w}")
        status = "CONFIRMED" if res["confirmed"] else "UNCONFIRMED"
        print(f"RESULT status={status} chips={res['chips']} mult={res['mult']:g} score={res['score']}")


if __name__ == "__main__":
    main()
