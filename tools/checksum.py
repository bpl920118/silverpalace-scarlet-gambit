#!/usr/bin/env python3
"""Unified Scarlet Gambit Checksum v4.
Verifies deck total, info balance, and settlement score by invoking scorer
directly on structured run JSON (zero LLM arithmetic).
"""
import argparse
import json
import pathlib
import sys

try:
    import scorer
except Exception:
    import scorer_v4 as scorer


def check_step(step: dict) -> dict:
    step_id = step.get("step_id", "unknown")
    mismatches = []
    warnings = []

    deck_pred = step.get("deck_pred")
    deck_actual = step.get("deck_actual")
    if deck_pred is not None and deck_actual is not None and str(deck_pred) != str(deck_actual):
        mismatches.append(f"deck: pred={deck_pred} actual={deck_actual}")

    info_pred = step.get("info_pred")
    info_actual = step.get("info_actual")
    if info_pred is not None and info_actual is not None and int(info_pred) != int(info_actual):
        mismatches.append(f"info: pred={info_pred} actual={info_actual}")

    score_actual = step.get("score_actual")
    score_pred = None
    if step.get("action") == "play" and score_actual is not None:
        try:
            cards = [scorer.parse_card(c) for c in step["scoring_cards"]]
            kickers = [scorer.parse_card(c) for c in step.get("kickers", [])]
            res = scorer.score_hand(
                cards=cards,
                hand_type=step["hand_type"],
                level=int(step.get("hand_level", 1)),
                informants=step.get("informants", []),
                discards_left=int(step.get("discards_left", 0)),
                kickers=kickers,
                plays_left=step.get("plays_left"),
                stacks=step.get("stacks", {}),
            )
            score_pred = res["score"]
            warnings.extend(res["warnings"])
            if score_pred != int(score_actual):
                mismatches.append(f"score: scorer={score_pred} actual={score_actual}")
        except ValueError as e:
            warnings.append(f"SCORER_UNCONFIRMED: {e}")

    if mismatches and not warnings:
        status = "DRIFT"
    elif mismatches and warnings:
        status = "DRIFT_WITH_UNCONFIRMED_RULES"
    elif warnings:
        status = "UNCONFIRMED"
    else:
        status = "OK"

    return {
        "step_id": step_id,
        "status": status,
        "score_pred": score_pred,
        "score_actual": score_actual,
        "mismatches": mismatches,
        "warnings": warnings,
    }


def main():
    p = argparse.ArgumentParser(description="Unified Scarlet Gambit Checksum v4")
    p.add_argument("--run", help="Path to structured run JSON file")
    p.add_argument("--deck-pred")
    p.add_argument("--deck-actual")
    p.add_argument("--info-pred", type=int)
    p.add_argument("--info-actual", type=int)
    p.add_argument("--score-pred", type=int)
    p.add_argument("--score-actual", type=int)
    p.add_argument("--json", action="store_true")
    a = p.parse_args()

    if a.run:
        data = json.loads(pathlib.Path(a.run).read_text(encoding="utf-8"))
        results = [check_step(s) for s in data.get("steps", [])]
        has_drift = any(r["status"].startswith("DRIFT") for r in results)
        summary = {
            "run_id": data.get("run_id"),
            "rules_version": data.get("rules_version"),
            "overall": "DRIFT" if has_drift else ("UNCONFIRMED" if any(r["status"] == "UNCONFIRMED" for r in results) else "OK"),
            "steps": results,
        }
        if a.json:
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        else:
            print(f"RUN {summary['run_id']} -> {summary['overall']}")
            for r in results:
                extra = ""
                if r["mismatches"]:
                    extra += " | MISMATCH: " + "; ".join(r["mismatches"])
                if r["warnings"]:
                    extra += " | WARN: " + "; ".join(r["warnings"])
                print(f"  [{r['status']}] {r['step_id']} (pred={r['score_pred']}, actual={r['score_actual']}){extra}")
        sys.exit(1 if has_drift else 0)

    required = [a.deck_pred, a.deck_actual, a.info_pred, a.info_actual, a.score_pred, a.score_actual]
    if any(x is None for x in required):
        p.error("Either pass --run <file.json> OR all six --*-pred/--*-actual flags")

    bad = []
    for label, pred, actual in [
        ("deck", a.deck_pred, a.deck_actual),
        ("info", a.info_pred, a.info_actual),
        ("score", a.score_pred, a.score_actual),
    ]:
        if str(pred) != str(actual):
            bad.append(f"{label}: pred={pred} actual={actual}")
    if bad:
        print("DRIFT " + " | ".join(bad))
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()
