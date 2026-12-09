"""Classify the existing source inventory without changing the education taxonomy."""
import json
from .ops_common import text, paged
from .store import pack, stamp

SCHEMA = """
CREATE TABLE IF NOT EXISTS ops_industry_rule(
 name TEXT PRIMARY KEY, words TEXT NOT NULL, updated_at REAL NOT NULL
);
"""
DEFAULTS = {
    "医疗健康":["医疗","健康","临床","医院","医药","诊断","healthcare"],
    "金融财经":["金融","银行","股票","基金","保险","证券","finance"],
    "制造与交通":["制造","汽车","工业","机器人","自动驾驶","robotics"],
    "电商与零售":["电商","零售","直播带货","店铺","商品","营销","e-commerce"],
    "政务与公共服务":["政务","政府","政法","公共服务","发改委","政办"],
    "文化传媒":["音乐","电影","视频","影视","动漫","创作","video"],
    "农业与文旅":["农业","乡村","旅游","文旅","景区","农产品"],
    "软件与信息技术":["编程","芯片","开源","数据库","算力","开发者","coding","developer"]
}


def rules(c):
    return {**DEFAULTS, **{r[0]:json.loads(r[1]) for r in c.execute("SELECT name,words FROM ops_industry_rule ORDER BY name")}}


def read(c,page,query,role):
    definitions = rules(c)
    counts = dict.fromkeys([*definitions,"未分类"],0)
    target = query.get("industry")
    if target and target not in counts:
        raise ValueError("行业不存在")
    rows = []
    for raw in c.execute("""SELECT id,title,original_url,platform,summary,platform_tags,last_seen
                            FROM content_item ORDER BY last_seen DESC,id"""):
        if query.get("platform") and query["platform"]!=raw["platform"]:
            continue
        content = " ".join(str(raw[k] or "") for k in ("title","summary","platform_tags")).casefold()
        if query.get("q","").strip().casefold() not in content:
            continue
        matched = {name:[w for w in words if w.casefold() in content] for name,words in definitions.items()}
        hits = {k:v for k,v in matched.items() if v} or {"未分类":[]}
        for name in hits:
            counts[name]+=1
        if not target or target in hits:
            rows.append({**dict(raw),"matches":hits})
    return paged(rows,query,counts=counts,rules=definitions)


def write(c,page,data,role):
    if role!="admin":
        raise PermissionError("仅管理员可修改行业规则")
    name = text(data.get("name"),"行业名称",30)
    if name=="未分类":
        raise ValueError("未分类为保留名称")
    if data.get("action")=="reset":
        c.execute("DELETE FROM ops_industry_rule WHERE name=?",(name,))
    elif data.get("action")=="save":
        words=data.get("words")
        if not isinstance(words,list) or not 1<=len(words)<=40:
            raise ValueError("请填写 1 至 40 个关键词")
        words=list(dict.fromkeys(text(w,"关键词",40) for w in words))
        if name not in rules(c) and len(rules(c))>=60:
            raise ValueError("行业规则最多 60 组")
        c.execute("INSERT OR REPLACE INTO ops_industry_rule VALUES(?,?,?)",(name,pack(words),stamp()))
    else:
        raise ValueError("规则操作无效")
    return {"name":name}
