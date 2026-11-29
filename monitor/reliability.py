"""Evidence-based 24-hour checks; rapid manual reruns cannot qualify."""
from datetime import datetime, timedelta


def moment(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def record_check(state, previous, timestamp, trigger):
    check = {"at": timestamp, "trigger": trigger, "status": state["status"],
             "unique_vins": state["unique_vins"], "new_vins": state["new_vins"],
             "discovery_vins": state["discovery_vins"], "errors": len(state["errors"])}
    history = (previous.get("checks", []) + [check])[-168:]
    state["checks"] = history
    state["reliability_started_at"] = previous.get("reliability_started_at") or timestamp
    cutoff = moment(timestamp) - timedelta(hours=24)
    recent = [c for c in history if moment(c["at"]) > cutoff]
    # At most one result per scheduled hour; choose the latest if a run is retried.
    slots = {c["at"][:13]: c for c in recent if c.get("trigger") == "schedule"}
    complete = moment(timestamp) - moment(state["reliability_started_at"]) >= timedelta(hours=24)
    good = sum(c["status"] == "success" for c in slots.values())
    state["reliability"] = {
        "window_hours": 24, "scheduled_hours_observed": len(slots),
        "successful_hours": good, "missing_hours": max(0, 24 - len(slots)),
        "assessment": "collecting" if not complete else "insufficient_runs" if len(slots) < 20 else "reliable" if good / len(slots) >= .95 else "degraded",
        "success_rate": good / len(slots) if slots else None,
    }
