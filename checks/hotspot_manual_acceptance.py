"""Prepare a disposable real-data browser QA copy. Never opens the source for writing."""
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from intelligence import manual_library, metric_repair, service
from intelligence.store import Store


def prepare(source, directory):
    directory=directory.resolve()
    if not directory.is_relative_to(Path('/tmp').resolve()):
        raise ValueError('验收目录必须在 /tmp 下')
    directory.mkdir(parents=True,exist_ok=True)
    destination=directory/'intelligence.sqlite'
    if destination.exists() or destination==source.resolve():
        raise ValueError('验收库必须是新建的隔离副本')
    with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)) as src:
        with closing(sqlite3.connect(destination)) as dst:
            src.backup(dst)
    store=Store(destination)
    server=service.LocalServer(('127.0.0.1',0),store,{})
    server.server_close()
    with store.tx() as c:
        repairs=metric_repair.repair_shares(c,apply=True)
        candidates=c.execute("""SELECT id FROM raw_content WHERE json_extract(body,'$.content_type')='video'
            ORDER BY platform='douyin' DESC,last_seen DESC LIMIT 100""").fetchall()
        selected=[]
        for row in candidates:
            try:
                manual_library.write(c,{'content_id':row[0],'tags':['隔离验收'],'note':'仅在 /tmp 副本验证保存流程；互动指标来自已有授权快照。'},'editor')
                selected.append(row[0])
            except ValueError:
                continue
            if len(selected)>=4:
                break
    report={'source_read_only':str(source.resolve()),'qa_database':str(destination),'saved_content_ids':selected,
            'repaired_shares_in_copy':len(repairs),'external_paid_calls':0}
    (directory/'preparation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    return report


if __name__=='__main__':
    print(json.dumps(prepare(Path(sys.argv[1]),Path(sys.argv[2])),ensure_ascii=False,indent=2))
