"""Run the original-topic agent over the currently verified priority pool."""
from . import operation_progress as progress
from . import dashboard14, dashboard_production, hotspots, value_scoring
from .store import stamp


def generate(c,role):
    progress.declare('priority', '生成优先池选题', ['筛选优先池准入热点', '逐条热点生成选题卡', '保存选题卡批次'])
    progress.advance(0, 15)
    now=stamp()
    cards=hotspots.cards(c,at=now)
    policy=value_scoring.get_policy(c)
    scores=dashboard14._scores(c,cards,policy["id"],now)
    successful={r[0] for r in c.execute("SELECT id FROM tasks WHERE kind='score' AND state='success'")}
    items=[]
    for index, card in enumerate(cards):
        progress.advance(1, 25+65*index/max(1,len(cards)), unit_current=index, unit_total=len(cards), unit_label="个热点")
        score=scores.get(card["id"])
        if (not card["auto_eligible"] or not score or score["run_id"] not in successful
                or not score["auto_eligible"] or score["pool"]!="priority"):
            continue
        state=dashboard_production.event_state(c,card["id"])
        if not state["allow_script"]:
            continue
        after=dashboard_production.apply(c,card["id"],{
            "action":"generate_topics","revision":state["revision"]
        },role)
        created=len(after["topics"])-len(state["topics"])
        items.append({"event_id":card["id"],"title":card["title"],"created_topics":created})
    progress.advance(2, 100, unit_current=len(cards), unit_total=len(cards), unit_label="个热点")
    return {"eligible_count":len(items),"created_events":sum(r["created_topics"]>0 for r in items),
            "created_topics":sum(r["created_topics"] for r in items),
            "already_generated":sum(r["created_topics"]==0 for r in items),"items":items}
