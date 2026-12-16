#!/usr/bin/env python3
"""Write a compact predictions.csv for one DeepEye-SQL run.

Reads the final pipeline snapshot (sql_selection.snapshot.data/items.jsonl) and
keeps, per question: ids, question, gold and predicted SQL, time per phase and
token counts. Execution accuracy for the run is in its logs/run.log.

Usage: python script/export_predictions.py <run_dir> <out_dir>
"""
import csv
import json
import sys
from pathlib import Path

run_dir, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
src = run_dir / "sql_selection.snapshot.data" / "items.jsonl"
out_dir.mkdir(parents=True, exist_ok=True)

PHASES = ["value_retrieval", "schema_linking", "sql_generation", "sql_revision", "sql_selection"]
FIELDS = (["question_id", "database_id", "difficulty", "question", "evidence",
           "gold_sql", "predicted_sql", "total_time_s"]
          + [f"{p}_time_s" for p in PHASES]
          + ["prompt_tokens", "completion_tokens", "total_tokens"])

n = 0
with open(src) as fin, open(out_dir / "predictions.csv", "w", newline="") as fout:
    writer = csv.DictWriter(fout, fieldnames=FIELDS)
    writer.writeheader()
    for line in fin:
        d = json.loads(line)
        inp, art = d["input"], d["pipeline_artifacts"]
        metrics = art.get("metrics", {})
        cost = metrics.get("total_llm_cost", {})
        row = {
            "question_id": inp.get("question_id"),
            "database_id": inp.get("database_id"),
            "difficulty": inp.get("difficulty"),
            "question": inp.get("question"),
            "evidence": inp.get("evidence"),
            "gold_sql": inp.get("gold_sql"),
            "predicted_sql": art.get("sql_selection", {}).get("final_selected_sql"),
            "total_time_s": round(metrics.get("total_time", 0.0), 3),
            "prompt_tokens": cost.get("prompt_tokens"),
            "completion_tokens": cost.get("completion_tokens"),
            "total_tokens": cost.get("total_tokens"),
        }
        for p in PHASES:
            t = art.get(p, {}).get(f"{p}_time")
            row[f"{p}_time_s"] = round(t, 3) if t is not None else ""
        writer.writerow(row)
        n += 1
print(f"{run_dir.name}: {n} questions -> {out_dir / 'predictions.csv'}")
