"""Real, free Bilibili integration check. The supplied DB is dedicated to this check."""
import argparse
import json
import os
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from intelligence import jobs
from intelligence.store import Store

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--db",required=True)
    args=parser.parse_args()
    path=Path(args.db)
    if path.exists():
        parser.error("验收需要新的独立数据库路径")
    os.umask(0o077)
    store=Store(path)
    spelling="课程研发实测词"
    kid=store.set_keyword({"term":spelling,"category":"验收","subcategory":"运行时读取","synonyms":["旧搜索别名"]})
    with store.tx() as c:
        collect=jobs.create(c,"collect",{"platform":"bilibili","scope":"keyword","keyword_id":kid,"variant":1})
        trend=jobs.create(c,"trend",{},[collect])
    with store.tx() as c:
        snapshot=jobs.create(c,"collect",{"platform":"bilibili","scope":"snapshot","target":"BV1fmKc6DEWk"})
        direct_trend=jobs.create(c,"trend",{},[snapshot])
    store.set_keyword({"term":spelling,"category":"验收","subcategory":"运行时读取","synonyms":["Codex"],"priority":10},kid)
    for _ in range(6):
        if not jobs.run_one(store):break
    with store.connect() as c:
        first=c.execute("select state,output from tasks where id=?",(collect,)).fetchone()
        following=c.execute("select state,output from tasks where id=?",(trend,)).fetchone()
        output=json.loads(first["output"])
        topics=(json.loads(following["output"] or "{}")).get("topics",[])
        direct=c.execute("select state,output from tasks where id=?",(direct_trend,)).fetchone()
        topics+=json.loads(direct["output"] or "{}").get("topics",[])
        matched=next((t["sample_count"] for t in topics if t["term"]==spelling),0)
        result={"collection_task":collect,"analysis_task":trend,"collection_state":first["state"],"analysis_state":following["state"],
                "detail_task":snapshot,"detail_analysis":direct_trend,"detail_analysis_state":direct["state"],"effective_query":output.get("query"),"recorded_source":output.get("source_url"),"snapshots":output.get("snapshots_added"),"matched_content":matched}
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0 if result["effective_query"]=="Codex" and matched else 1
if __name__=="__main__":
    sys.exit(main())
