"""Run the original-topic agent over the currently verified priority pool."""
from . import dashboard14, dashboard_production, hotspots, value_scoring
from .store import stamp


def generate(c,role):
    now=stamp()
    cards=hotspots.cards(c,at=now)
    policy=value_scoring.get_policy(c)
    scores=dashboard14._scores(c,cards,policy["id"],now)
    successful={r[0] for r in c.execute("SELECT id FROM tasks WHERE kind='score' AND state='success'")}
    items=[]
    for card in cards:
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
    return {"eligible_count":len(items),"created_events":sum(r["created_topics"]>0 for r in items),
            "created_topics":sum(r["created_topics"] for r in items),
            "already_generated":sum(r["created_topics"]==0 for r in items),"items":items}
