import hashlib
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import catalog, taxonomy

SHANGHAI = timezone(timedelta(hours=8))
def pack(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",",":"))
def uid():
    return uuid.uuid4().hex
def stamp():
    return time.time()
def day(at=None):
    return datetime.fromtimestamp(at if at is not None else stamp(), SHANGHAI).date().isoformat()
def digest(value):
    return hashlib.sha256(pack(value).encode()).hexdigest()

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets(digest TEXT PRIMARY KEY, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS keywords(id TEXT PRIMARY KEY, term TEXT NOT NULL UNIQUE COLLATE NOCASE, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, kind TEXT NOT NULL, state TEXT NOT NULL, input TEXT NOT NULL,
 output TEXT, created REAL NOT NULL, due REAL NOT NULL, started REAL, ended REAL, token TEXT, dedup TEXT UNIQUE);
CREATE INDEX IF NOT EXISTS task_queue ON tasks(state,due);
CREATE TABLE IF NOT EXISTS deps(task TEXT REFERENCES tasks(id), parent TEXT REFERENCES tasks(id), PRIMARY KEY(task,parent));
CREATE TABLE IF NOT EXISTS logs(seq INTEGER PRIMARY KEY, task TEXT REFERENCES tasks(id), at REAL, state TEXT, message TEXT);
CREATE TABLE IF NOT EXISTS schedules(key TEXT PRIMARY KEY, last REAL);
CREATE TABLE IF NOT EXISTS usage(day TEXT, kind TEXT, count INTEGER NOT NULL, PRIMARY KEY(day,kind));
CREATE TABLE IF NOT EXISTS source_evidence(id TEXT PRIMARY KEY, task TEXT UNIQUE REFERENCES tasks(id), platform TEXT, source_url TEXT,
 collected_at REAL, response TEXT, sha256 TEXT);
CREATE TABLE IF NOT EXISTS raw_content(id TEXT PRIMARY KEY, platform TEXT, external_id TEXT, body TEXT NOT NULL,
 first_seen REAL NOT NULL, last_seen REAL NOT NULL, discovered REAL, tracked INTEGER DEFAULT 0, UNIQUE(platform,external_id));
CREATE TABLE IF NOT EXISTS metric_snapshot(id INTEGER PRIMARY KEY, content TEXT REFERENCES raw_content(id), evidence TEXT REFERENCES source_evidence(id),
 at REAL, metrics TEXT NOT NULL, derived TEXT NOT NULL, raw TEXT NOT NULL, analysis TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS snapshot_observation ON metric_snapshot(content,at);
CREATE TABLE IF NOT EXISTS material_analysis(
 id INTEGER PRIMARY KEY, content TEXT NOT NULL, observed_at REAL NOT NULL, kind TEXT NOT NULL, version TEXT NOT NULL,
 sha256 TEXT NOT NULL, source_url TEXT NOT NULL, provenance TEXT NOT NULL, created REAL NOT NULL, result TEXT NOT NULL,
 FOREIGN KEY(content,observed_at) REFERENCES metric_snapshot(content,at),
 UNIQUE(content,observed_at,kind,version,sha256));
CREATE TABLE IF NOT EXISTS cost_ledger(task TEXT PRIMARY KEY REFERENCES tasks(id),day TEXT,reserved_usd REAL,actual_usd REAL,
 input_tokens INTEGER,output_tokens INTEGER,state TEXT,transcription_usd REAL,provider TEXT);
CREATE TABLE IF NOT EXISTS datax_calls(task TEXT PRIMARY KEY REFERENCES tasks(id),endpoint TEXT,day TEXT,cap_micros INTEGER NOT NULL,
 actual_micros INTEGER,idem TEXT UNIQUE NOT NULL,state TEXT,request_id TEXT,http_status INTEGER,receipt TEXT,retry TEXT,at REAL,params TEXT NOT NULL,response TEXT,job TEXT);
CREATE TABLE IF NOT EXISTS attempts(id TEXT PRIMARY KEY,task TEXT REFERENCES tasks(id),at REAL,output TEXT,evidence TEXT,status TEXT);
CREATE TABLE IF NOT EXISTS datax_leases(task TEXT PRIMARY KEY REFERENCES tasks(id),token TEXT NOT NULL,until REAL NOT NULL);
CREATE TABLE IF NOT EXISTS provider_hold(provider TEXT PRIMARY KEY,reason TEXT NOT NULL,until REAL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,at REAL,role TEXT,action TEXT,resource TEXT);
CREATE INDEX IF NOT EXISTS snapshot_content ON metric_snapshot(content,at);
CREATE TABLE IF NOT EXISTS collection_status(task TEXT PRIMARY KEY REFERENCES tasks(id), platform TEXT, scope TEXT, status TEXT,
 message TEXT, count INTEGER, at REAL, evidence TEXT REFERENCES source_evidence(id));
"""

class Store:
    def __init__(self, path):
        self.path = str(Path(path).resolve())
        Path(self.path).parent.mkdir(parents=True,exist_ok=True)
        from . import events, entities, hotspots, evaluation, value_scoring, competitors
        from . import douyin_three_way, manual_library
        with self.connect() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(SCHEMA + taxonomy.SCHEMA + douyin_three_way.SCHEMA + manual_library.SCHEMA)
        with self.tx() as con:
            if "discovered" not in {r["name"] for r in con.execute("pragma table_info(raw_content)")}:
                con.execute("alter table raw_content add column discovered real")
            columns={r["name"] for r in con.execute("pragma table_info(datax_calls)")}
            for column in ("response","job"):
                if column not in columns:
                    con.execute("alter table datax_calls add column "+column+" text")
            if con.execute("select 1 from settings where id=1").fetchone() is None:
                con.execute("insert into settings values(1,?)",(pack(catalog.DEFAULT_SETTINGS),))
                for obj in catalog.seed_terms():
                    con.execute("insert into keywords values(?,?,?)",(uid(),obj["term"],pack(obj)))
            taxonomy.bootstrap(con)
        with self.connect() as con:
            con.executescript(events.SCHEMA + entities.SCHEMA + hotspots.SCHEMA + evaluation.SCHEMA
                              + value_scoring.SCHEMA + competitors.SCHEMA)
        with self.tx() as con:
            if con.execute("select 1 from raw_content limit 1").fetchone() and not con.execute("select 1 from hotspot_event limit 1").fetchone():
                events.rebuild(con, config(con))

    @contextmanager
    def connect(self):
        con = sqlite3.connect(self.path,timeout=15,isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("pragma foreign_keys=on")
        try:
            yield con
        finally:
            con.close()

    @contextmanager
    def tx(self):
        with self.connect() as con:
            con.execute("begin immediate")
            try:
                yield con
                con.commit()
            except BaseException:
                con.rollback()
                raise

    def configure(self,obj):
        with self.tx() as c:
            if "douyin_growth" not in obj:
                obj = dict(obj, douyin_growth=config(c)["douyin_growth"])
            if "script_timing" not in obj:
                obj = dict(obj, script_timing=config(c)["script_timing"])
            updated = catalog.settings(obj)
            previous = config(c)
            c.execute("update settings set body=? where id=1",(pack(updated),))
            if previous["governance"] != updated["governance"]:
                from . import events
                events.rebuild(c, updated)

    def set_keyword(self,obj,kid=None):
        obj = catalog.keyword(obj)
        with self.tx() as c:
            if kid:
                if not c.execute("update keywords set term=?,body=? where id=?",(obj["term"],pack(obj),kid)).rowcount:
                    raise ValueError("关键词不存在")
            else:
                kid = uid()
                c.execute("insert into keywords values(?,?,?)",(kid,obj["term"],pack(obj)))
            taxonomy.sync_keyword(c,kid,obj)
        return kid

    def delete_keyword(self,kid):
        with self.tx() as c:
            if not c.execute("delete from keywords where id=?",(kid,)).rowcount:
                raise ValueError("关键词不存在")

def config(c):
    obj = json.loads(c.execute("select body from settings where id=1").fetchone()[0])
    obj.setdefault("script_timing", catalog.DEFAULT_SETTINGS["script_timing"].copy())
    obj.setdefault("douyin_growth", catalog.DEFAULT_SETTINGS["douyin_growth"].copy())
    from .classifier import classifier_settings
    obj["classifier"] = classifier_settings(obj.get("classifier", {}))
    obj["governance"] = {**catalog.DEFAULT_SETTINGS["governance"], **obj.get("governance", {})}
    obj.setdefault("web_monitor", catalog.DEFAULT_SETTINGS["web_monitor"].copy())
    return obj

def keywords(c):
    rows = [dict(json.loads(r["body"]),id=r["id"]) for r in c.execute("select id,body from keywords")]
    return sorted(rows,key=lambda x:(-x["priority"],x["category"],x["term"]))

def log(c,task,state,message):
    c.execute("insert into logs(task,at,state,message) values(?,?,?,?)",(task,stamp(),state,message))

def reserve(store,kind,setting):
    with store.tx() as c:
        today = day()
        limit = config(c)[setting]
        n = c.execute("select count from usage where day=? and kind=?",(today,kind)).fetchone()
        if (n[0] if n else 0) >= limit:
            raise ValueError("已达到当天预算上限")
        c.execute("insert into usage values(?,?,1) on conflict(day,kind) do update set count=count+1",(today,kind))

def task_row(c,r,detail=False):
    d = dict(r)
    if d["kind"]=="import" and not detail:
        payload = json.loads(d["input"])
        d["input"] = {k:v for k,v in payload.items() if k not in ("records","source_response")}
    else:
        d["input"] = json.loads(d["input"])
    d["output"] = json.loads(d["output"]) if d["output"] else None
    d.pop("token",None)
    d["dependencies"] = [v[0] for v in c.execute("select parent from deps where task=?",(d["id"],))]
    if detail:
        output = d["output"]
        if isinstance(output, dict) and d["kind"] == "script" and (output.get("draft") or {}).get("format_version") == "short-script-v1":
            from . import entities
            row = c.execute("""SELECT * FROM script_reading_evidence WHERE script_id=? AND script_version=?
                               ORDER BY measured_at DESC, measurement_id DESC LIMIT 1""", (d["id"], output["version"])).fetchone()
            output["speech_reading"] = entities._row(row) if row else None
        d["prior_attempts"]=[{"id":a["id"],"at":a["at"],"output":json.loads(a["output"] or "{}")} for a in c.execute("select id,at,output from attempts where task=? order by at",(d["id"],))]
        d["logs"] = [dict(v) for v in c.execute("select at,state,message from logs where task=? order by seq",(d["id"],))]
    return d
