"""Import the original Bilibili console state once without rewriting its JSON."""

import json


def import_legacy_console(engine, path):
    if not path.is_file():
        return
    with engine.store.transaction(engine.namespace, lambda: engine.initial_state(engine.clock())) as state:
        if state.get("legacy_imported") or state["events"]:
            return
        old = json.loads(path.read_text(encoding="utf-8"))
        context = old.get("context", {})
        if context and context.get("platform_id") != engine.namespace:
            return
        first = engine.profile["account"]["id"]
        account = state["accounts"][first]
        account["grant"].update(old["grant"])
        account["draft"] = old["draft"]
        # Old approvals did not bind an operation ID and must be approved again.
        for post in old["posts"]:
            target = post.pop("target", engine.default_target)
            post.update(kind="content_record", account_id=first, target_id=post.get("target_id", target))
        state["posts"] = old["posts"]
        for event in old["events"]:
            event.update(action=event.get("action", event["kind"]), kind="audit_record")
        state["events"] = old["events"][:engine.governance["retention"]["audit_max_entries"]]
        state["viewer"] = {"preference": old["viewer"], "blocked_account": first if old["viewer"] == "hide_this_ai" else None}
        state["legacy_imported"] = True
