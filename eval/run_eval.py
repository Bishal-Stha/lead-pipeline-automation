"""Evaluate extraction accuracy, low-info flagging, and WhatsApp draft safety on 24 invented enquiries."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.drafts import draft_whatsapp_reply, validate_draft_safety
from app.extract import run_extraction

EVAL_DIR = Path(__file__).resolve().parent
DATA_PATH = EVAL_DIR / "enquiries.jsonl"
RESULTS_JSON = EVAL_DIR / "results.json"
RESULTS_TXT = EVAL_DIR / "results.txt"

FIELDS = ("business_type", "need", "budget_signal", "urgency")


def evaluate() -> dict:
    rows = [
        json.loads(line)
        for line in DATA_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    total = len(rows)
    field_correct = {field: 0 for field in FIELDS}
    tp = fp = fn = tn = 0
    draft_violations: list[dict] = []
    mismatches: list[dict] = []

    for row in rows:
        expected = row["expected"]
        res = run_extraction(row["raw_message"], business_name=row.get("business_name", ""))
        ext = res.extraction.model_dump()

        row_mismatches = {}
        for field in FIELDS:
            if ext[field] == expected[field]:
                field_correct[field] += 1
            else:
                row_mismatches[field] = {"expected": expected[field], "got": ext[field]}

        exp_low = bool(expected["low_info_flag"])
        got_low = bool(ext["low_info_flag"])
        if exp_low and got_low:
            tp += 1
        elif not exp_low and got_low:
            fp += 1
            row_mismatches["low_info_flag"] = {"expected": False, "got": True}
        elif exp_low and not got_low:
            fn += 1
            row_mismatches["low_info_flag"] = {"expected": True, "got": False}
        else:
            tn += 1

        draft = draft_whatsapp_reply(
            name=row["name"],
            business_name=row.get("business_name", ""),
            stage="new",
            need=ext["need"],
            business_type=ext["business_type"],
            low_info_flag=got_low,
            urgency=ext["urgency"],
        )
        hits = validate_draft_safety(draft)
        if hits:
            draft_violations.append({"id": row["id"], "hits": hits, "draft": draft})

        if row_mismatches:
            mismatches.append(
                {
                    "id": row["id"],
                    "raw_message": row["raw_message"],
                    "mismatches": row_mismatches,
                }
            )

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

    metrics = {
        "total_enquiries": total,
        "provider": "deterministic",
        "field_accuracy": {
            field: {
                "correct": field_correct[field],
                "total": total,
                "accuracy": round(field_correct[field] / total, 4),
            }
            for field in FIELDS
        },
        "low_info_flag": {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
        },
        "draft_banned_claim_violations": len(draft_violations),
        "draft_violations": draft_violations,
        "mismatches": mismatches,
    }

    RESULTS_JSON.write_text(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    lines = [
        f"lead-pipeline-automation eval ({total} invented enquiries, provider=deterministic)",
        "=" * 72,
        "Field accuracy:",
    ]
    for field in FIELDS:
        info = metrics["field_accuracy"][field]
        pct = info["accuracy"] * 100
        lines.append(f"  - {field:<15} {info['correct']:>2}/{info['total']:<2} ({pct:5.1f}%)")
    lines.extend(
        [
            "",
            "Low-info flag detection:",
            f"  - TP={tp} FP={fp} FN={fn} TN={tn}",
            f"  - Precision: {precision * 100:5.1f}%",
            f"  - Recall:    {recall * 100:5.1f}%",
            f"  - F1:        {f1 * 100:5.1f}%",
            "",
            f"Draft banned-claim violations: {len(draft_violations)}",
            f"Total enquiries with any mismatch: {len(mismatches)}",
        ]
    )
    if mismatches:
        lines.append("\nMismatches:")
        for item in mismatches:
            lines.append(f"  - {item['id']}: {item['mismatches']}")
    RESULTS_TXT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return metrics


if __name__ == "__main__":
    report = evaluate()
    print(RESULTS_TXT.read_text(encoding="utf-8"), end="")
    sys.exit(0 if report["draft_banned_claim_violations"] == 0 else 1)
