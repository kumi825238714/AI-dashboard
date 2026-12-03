"""Apply the frozen Codex reference set to a chosen local acceptance database."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from intelligence import evaluation
from intelligence.store import Store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--reference",choices=("education_reference","education_holdout"), default="education_reference")
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("请选择包含原始验收来源的现有数据库")
    reference = json.loads((ROOT / "checks" / (args.reference + ".json")).read_text())
    store = Store(args.db)
    with store.tx() as con:
        sample_ids = []
        for row in reference["samples"]:
            if row["kind"] == "scenario":
                sample_data = {"kind": "scenario", "source": "09 五条验收情境 v1" if args.reference == "education_reference" else "09 留出验收情境 v1", "title": row["title"]}
            else:
                content = con.execute("select id from raw_content where platform=? and external_id=?",
                                      (row["platform"], row["external_id"])).fetchone()
                if not content:
                    raise ValueError("验收库缺少来源 " + row["external_id"])
                sample_data = {"kind": "content", "content_id": content["id"]}
            sample = evaluation.sample(con, sample_data)
            sample_ids.append(sample["id"])
            evaluation.label(con, sample["id"], {"origin": "codex", "annotator": reference["annotator"],
                             "category": row["category"], "relevance": row["relevance"], "reason": row["reason"]})
        result = evaluation.evaluate(con, sample_ids)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
