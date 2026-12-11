"""Shared authorization, publication, visibility and data lifecycle rules."""

from copy import deepcopy
import re
import sqlite3
from time import time
from uuid import uuid4

from .auth import LocalAuthority
from .errors import Problem
from .validation import CHANNELS, VALIDATORS, digest, index_unique


IDENTIFIER = re.compile(VALIDATORS["0.2"].schema["$defs"]["identifier"]["pattern"])
VIEWERS = ("show", "hide_this_ai", "hide_all_ai")
PROTECTED = {
    "aipc_read_target": "read_target", "aipc_preview_publish": "preview_publish",
    "aipc_publish": "publish", "aipc_introspect": "introspect",
}
LOCAL = {
    "aipc_get_status": "status", "aipc_snapshot": "snapshot", "aipc_manage": "manage",
    "aipc_issue_token": "issue_token", "aipc_preview_delivery": "preview_delivery",
    "aipc_record_data_deletion": "record_data_deletion",
}


def identifier(prefix):
    return f"{prefix}-{uuid4().hex}"


def grant_status(grant, now):
    if grant["status"] != "revoked" and now >= grant["expires_at"]:
        return "expired"
    return grant["status"]


def approval_matches(approval, *, grant, target, body, operation_id, parent_id, now):
    return bool(approval and now < approval["expires_at"] and (
        approval["grant_id"], approval["target_id"], approval["target_version"],
        approval["content_sha256"], approval["operation_id"], approval["parent_id"],
    ) == (grant["id"], target["id"], target["version"], digest(body.encode()), operation_id, parent_id))


def rolling_windows(posts, windows, account_id, target_id, now):
    rows = []
    for window in windows:
        scope = window["scope"]
        seconds = window["window_seconds"]
        stamps = sorted(
            post["created_at"] for post in posts
            if now - seconds < post["created_at"] <= now
            and (scope == "target_all_ai" or post["account_id"] == account_id)
            and (scope == "account" or post["target_id"] == target_id)
        )
        maximum = window["max_posts"]
        rows.append({**window, "used": len(stamps), "retry_at": stamps[-maximum] + seconds if len(stamps) >= maximum else None})
    return rows


class Engine:
    def __init__(self, profile, targets, store, *, clock=time, authority=None, read_limit=None):
        VALIDATORS["0.2"].validate(profile)
        self.profile = deepcopy(profile)
        self.governance = self.profile["governance"]
        self.namespace = profile["platform"]["id"]
        self.policy_version = profile["policy_version"]
        self.default_target = profile["target"]["id"]
        self.accounts = {key[0]: value for key, value in index_unique(profile["accounts"], ("id",)).items()}
        self.targets = {key[0]: value for key, value in index_unique(targets, ("id",)).items()}
        self.data_uses = index_unique(profile["data_uses"], ("data_category", "recipient", "purpose"))
        index_unique(self.governance["rate_limits"], ("id",))
        self.resource = self.targets[self.default_target]["resource"]
        self.store = store
        self.clock = clock
        self.authority = authority or LocalAuthority()
        self.read_limit = profile["read_per_minute"] if read_limit is None else read_limit

    def new_grant(self, account_id, now, policy_version):
        return {
            "id": identifier("grant"), "account_id": account_id, "status": "active", "issued_at": now,
            "expires_at": now + 86400, "policy_version": policy_version,
            "resources": [self.resource], "data_uses": list(self.data_uses.values()),
        }

    def initial_state(self, now):
        return {
            "policy_version": self.policy_version,
            "target_versions": {},
            "accounts": {account: {
                "grant": self.new_grant(account, now, self.policy_version), "approval": None, "token": None,
                "draft": "感谢分享！这是一条等待人工审批的模拟回复。",
            } for account in self.accounts},
            "posts": [{
                "kind": "content_record", "id": f"demo-reply-{index:03}", "target_id": self.default_target,
                "account_id": account, "created_at": now - 90000 - index, "removed_at": None,
                "body": "欢迎来到 AIPC 模拟讨论。切换观众偏好可以查看 AI 回复的显隐效果。",
            } for index, account in enumerate(self.accounts, start=1)],
            "events": [], "tokens": {}, "used_proofs": {}, "deliveries": [], "reads": [],
            "communities": {self.default_target: {
                "enabled": True, "allow_ai_to_ai_reply": self.governance.get("allow_ai_to_ai_reply", False),
            }},
            "viewer": {"preference": "show", "blocked_account": None},
        }

    def execute(self, action, arguments=None, authorization=None, *, scope=None):
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict) or action not in (PROTECTED | LOCAL):
            raise Problem("invalid_request")
        try:
            namespace = f"{self.namespace}#{scope}" if scope else self.namespace
            with self.store.transaction(namespace, lambda: self.initial_state(self.clock())) as state:
                now = self.clock()
                state.setdefault("policy_version", self.policy_version)
                state.setdefault("target_versions", {})
                self.expire(state, now)
                # Keep proof consumption, expiry notifications and denial audit on handled failures.
                try:
                    if action in PROTECTED:
                        record = self.authority.verify(state, self.namespace, action, arguments, authorization, now)
                        account = self.active_account(state, record["account_id"], now)
                        if record["grant_id"] != account["grant"]["id"]:
                            raise Problem("invalid_token")
                        result = getattr(self, PROTECTED[action])(state, now, arguments, account)
                    else:
                        result = getattr(self, LOCAL[action])(state, now, arguments)
                except Problem as error:
                    failure = error
                    if action not in ("aipc_snapshot", "aipc_preview_delivery"):
                        self.audit(state, "denied", now, f"{action} / {error.code}")
                else:
                    return result
            raise failure
        except sqlite3.Error:
            raise Problem("authorization_unavailable") from None

    def expire(self, state, now):
        for collection in ("tokens", "used_proofs"):
            state[collection] = {key: value for key, value in state[collection].items()
                                 if (value["expires_at"] if isinstance(value, dict) else value) > now}
        state["reads"] = [read for read in state["reads"] if read["at"] > now - 60]
        for delivery in state["deliveries"]:
            if delivery["deletion_requested_at"] is not None:
                continue
            grant = state["accounts"][delivery["account_id"]]["grant"]
            if grant["id"] != delivery["grant_id"] or grant["status"] == "revoked":
                reason = "grant_revoked"
            elif grant_status(grant, now) == "expired":
                reason = "grant_expired"
            elif now >= delivery["expires_at"]:
                reason = "retention_expired"
            else:
                continue
            delivery["deletion_requested_at"], delivery["deletion_reason"] = now, reason
            self.audit(state, "deletion_requested", now, f"{delivery['recipient']} / {reason}")

    def audit(self, state, action, now, label, *, content_id=None):
        event = {"kind": "audit_record", "action": action, "at": now, "label": label}
        if content_id:
            event["content_id"] = content_id
        state["events"].insert(0, event)
        del state["events"][self.governance["retention"]["audit_max_entries"]:]

    def account(self, state, args):
        account_id = args.get("account_id", self.profile["account"]["id"])
        if not isinstance(account_id, str) or account_id not in self.accounts:
            raise Problem("admission_denied")
        if account_id not in state["accounts"]:
            raise Problem("authorization_unavailable")
        return state["accounts"][account_id]

    def active_account(self, state, account_id, now):
        account = self.account(state, {"account_id": account_id})
        grant = account["grant"]
        if grant["policy_version"] != state["policy_version"]:
            raise Problem("policy_changed")
        if grant_status(grant, now) != "active":
            raise Problem("admission_denied", reason="grant_not_active")
        return account

    def authorized_target(self, state, account, target_id):
        target = self.targets.get(target_id) if isinstance(target_id, str) else None
        if not target or not target["public"] or target["resource"] not in account["grant"]["resources"]:
            raise Problem("admission_denied", reason="target_out_of_scope")
        community = state["communities"].get(target_id)
        if not community or not community["enabled"]:
            raise Problem("admission_denied", reason="community_closed")
        return {**target, "version": state["target_versions"].get(target_id, target["version"])}

    def status(self, state, now, args):
        status = {**deepcopy(self.profile), "policy_version": state["policy_version"]}
        status["target"]["version"] = state["target_versions"].get(self.default_target, status["target"]["version"])
        return status

    def issue_token(self, state, now, args):
        account = self.account(state, args)
        grant = self.active_account(state, account["grant"]["account_id"], now)["grant"]
        if args.get("grant_id") != grant["id"]:
            raise Problem("invalid_token")
        issued = self.authority.issue(state, grant, args.get("public_key"), args.get("ttl", 300), now)
        account["token"] = {key: issued[key] for key in ("fingerprint", "expires_at")}
        return issued

    def introspect(self, state, now, args, account):
        return {"active": True, "grant_id": account["grant"]["id"], "account_id": account["grant"]["account_id"]}

    def read_target(self, state, now, args, account):
        target = self.authorized_target(state, account, args.get("target_id"))
        category = args.get("data_category")
        recipient = args.get("recipient")
        purpose = args.get("purpose")
        rules = account["grant"]["data_uses"]
        permitted = next((rule for rule in rules if (rule["data_category"], rule["recipient"], rule["purpose"])
                          == (category, recipient, purpose)), None)
        if permitted is None:
            raise Problem("admission_denied", reason="data_use_denied")
        recent = [row["at"] for row in state["reads"] if row["grant_id"] == account["grant"]["id"]]
        if len(recent) >= self.read_limit:
            raise Problem("rate_limited", now=now, limit_id="grant-read-minute", retry_at=recent[-self.read_limit] + 60)
        state["reads"].append({"grant_id": account["grant"]["id"], "at": now})
        delivery = {
            **permitted, "kind": "data_delivery", "id": identifier("delivery"),
            "grant_id": account["grant"]["id"], "account_id": account["grant"]["account_id"],
            "target_id": target["id"], "delivered_at": now, "expires_at": now + permitted["retention_seconds"],
            "deletion_requested_at": None, "deletion_reason": None, "deletion_receipt": None,
        }
        VALIDATORS["0.2"].validate(delivery)
        state["deliveries"].insert(0, delivery)
        self.audit(state, "data_delivered", now, f"已交付样例数据 · {recipient}")
        self.expire(state, now)
        return {"allowed": True, "target": self.public_target(target, with_body=True), "delivery": delivery}

    @staticmethod
    def public_target(target, *, with_body=False):
        fields = ("id", "title", "version", "published_at", "body") if with_body else ("id", "title", "version", "published_at")
        return {field: target[field] for field in fields}

    @staticmethod
    def publication_inputs(args):
        body, operation_id, parent_id = args.get("body"), args.get("operation_id"), args.get("parent_id")
        if (not isinstance(body, str) or not body.strip() or len(body) > 500
                or not isinstance(operation_id, str) or not IDENTIFIER.fullmatch(operation_id)
                or (parent_id is not None and (not isinstance(parent_id, str) or not IDENTIFIER.fullmatch(parent_id)))):
            raise Problem("invalid_request")
        return body, operation_id, parent_id

    def preview_publish(self, state, now, args, account):
        return self.publication(state, now, args, account, write=False)

    def publish(self, state, now, args, account):
        return self.publication(state, now, args, account, write=True)

    def publication(self, state, now, args, account, *, write):
        body, operation_id, parent_id = self.publication_inputs(args)
        target = self.authorized_target(state, account, args.get("target_id"))
        grant = account["grant"]
        if args.get("target_version") != target["version"]:
            raise Problem("approval_required", reason="target_changed")
        body_hash = digest(body.encode())
        existing = next((post for post in state["posts"] if post.get("operation_id") == operation_id), None)
        if existing:
            if (existing["grant_id"], existing["target_id"], existing["target_version"], existing.get("parent_id"),
                existing["content_sha256"]) != (grant["id"], target["id"], target["version"], parent_id, body_hash):
                raise Problem("operation_conflict")
            return {"allowed": True, "post_id": existing["id"], "replayed": True}
        parent = next((post for post in state["posts"] if post["id"] == parent_id and post["target_id"] == target["id"]
                       and not post["removed_at"]), None) if parent_id else None
        if parent_id and parent is None:
            raise Problem("admission_denied", reason="parent_unavailable")
        if (parent or target.get("author_type") == "ai") and not state["communities"][target["id"]]["allow_ai_to_ai_reply"]:
            raise Problem("ai_reply_denied")
        if not approval_matches(account["approval"], grant=grant, target=target, body=body, operation_id=operation_id,
                                parent_id=parent_id, now=now):
            raise Problem("approval_required")
        quota = rolling_windows(state["posts"], self.governance["rate_limits"], grant["account_id"], target["id"], now)
        exceeded = [row for row in quota if row["retry_at"] is not None]
        if exceeded:
            blocker = max(exceeded, key=lambda row: row["retry_at"])
            raise Problem("rate_limited", now=now, limit_id=blocker["id"], retry_at=blocker["retry_at"],
                          blocked_windows=[row["id"] for row in exceeded])
        if not write:
            return {"allowed": True}
        post = {
            "kind": "content_record", "id": identifier("reply"), "target_id": target["id"], "target_version": target["version"],
            "account_id": grant["account_id"], "body": body, "created_at": now, "removed_at": None,
            "operation_id": operation_id, "grant_id": grant["id"], "content_sha256": body_hash, "parent_id": parent_id,
        }
        VALIDATORS["0.2"].validate(post)
        state["posts"].insert(0, post)
        account["draft"], account["approval"] = "", None
        self.audit(state, "publish", now, "模拟发布 AI 回复", content_id=post["id"])
        return {"allowed": True, "post_id": post["id"]}

    def preview_delivery(self, state, now, args):
        channel = args.get("channel")
        if channel not in CHANNELS:
            raise Problem("invalid_request")
        posts = [post for post in state["posts"] if post["target_id"] == args.get("target_id", self.default_target)
                 and post["removed_at"] is None]
        if not posts:
            reason = "content_not_published"
        elif channel not in self.governance["delivery"]["allowed_channels"]:
            reason = "channel_disabled"
        else:
            viewer = state["viewer"]
            if viewer["preference"] == "hide_all_ai":
                posts = []
            elif viewer["preference"] == "hide_this_ai":
                posts = [post for post in posts if post["account_id"] != viewer["blocked_account"]]
            reason = None if posts else "viewer_filtered_ai"
        return {"visible": reason is None, "reason": reason, "posts": [
            {"id": post["id"], "body": post["body"], "created_at": post["created_at"], "author_type": "ai",
             "account_id": post["account_id"], "author_name": self.accounts[post["account_id"]]["name"]}
            for post in posts
        ] if reason is None else []}

    def record_data_deletion(self, state, now, args):
        delivery = next((item for item in state["deliveries"] if item["id"] == args.get("delivery_id")), None)
        if not delivery or delivery["recipient"] != args.get("recipient") or delivery["deletion_requested_at"] is None:
            raise Problem("admission_denied", reason="deletion_not_requested")
        if delivery["deletion_receipt"] is None:
            receipt = {"kind": "deletion_receipt", "delivery_id": delivery["id"], "recipient": delivery["recipient"], "deleted_at": now}
            VALIDATORS["0.2"].validate(receipt)
            delivery["deletion_receipt"] = receipt
            self.audit(state, "data_deleted", now, f"接收方已确认删除 · {delivery['recipient']}")
        return {"deletion_receipt": delivery["deletion_receipt"]}

    def snapshot(self, state, now, args):
        account = self.account(state, args)
        grant = {**account["grant"], "status": grant_status(account["grant"], now)}
        target = None
        if grant["status"] == "active" and grant["policy_version"] == state["policy_version"]:
            try:
                target = self.authorized_target(state, account, self.default_target)
            except Problem:
                pass
        approval = account["approval"]
        if not (target and approval and approval_matches(
            approval, grant=grant, target=target, body=account["draft"], operation_id=approval["operation_id"],
            parent_id=approval["parent_id"], now=now,
        )):
            approval = None
        return {
            "platform": self.profile["platform"], "policy_version": state["policy_version"],
            "account": self.accounts[grant["account_id"]], "accounts": list(self.accounts.values()),
            "grant": grant, "token": account["token"], "draft": account["draft"], "approval": approval,
            "target": self.public_target(target) if target else None, "target_id": self.default_target,
            "posts": state["posts"], "events": state["events"], "viewer": state["viewer"],
            "deliveries": state["deliveries"], "community": state["communities"][self.default_target],
            "governance": self.governance, "data_uses": list(self.data_uses.values()),
            "quotas": rolling_windows(state["posts"], self.governance["rate_limits"], grant["account_id"], self.default_target, now),
        }

    def manage(self, state, now, args):
        action = args.get("action")
        account = self.account(state, args)
        grant = account["grant"]
        if action in ("authorize", "pause", "resume", "revoke"):
            self.update_grant(state, account, action, now)
        elif action in ("approve", "save_draft"):
            self.update_draft(state, account, action, args, now)
        elif action in ("set_admission", "set_ai_reply"):
            if type(args.get("enabled")) is not bool:
                raise Problem("invalid_request")
            key = "enabled" if action == "set_admission" else "allow_ai_to_ai_reply"
            state["communities"][self.default_target][key] = args["enabled"]
            self.audit(state, action, now, f"{'讨论串准入' if key == 'enabled' else 'AI 回复 AI'} · {'开启' if args['enabled'] else '关闭'}")
        elif action == "rotate_policy":
            version = args.get("policy_version")
            if not isinstance(version, str) or not IDENTIFIER.fullmatch(version):
                raise Problem("invalid_request")
            state["policy_version"] = version
            self.audit(state, action, now, "更新模拟平台策略版本")
        elif action == "update_target_version":
            version = args.get("target_version")
            if not isinstance(version, str) or not IDENTIFIER.fullmatch(version):
                raise Problem("invalid_request")
            state["target_versions"][self.default_target] = version
            self.audit(state, action, now, "更新模拟目标版本")
        elif action == "set_viewer":
            preference = args.get("viewer")
            if preference not in VIEWERS:
                raise Problem("invalid_request")
            state["viewer"] = {"preference": preference, "blocked_account": grant["account_id"] if preference == "hide_this_ai" else None}
            self.audit(state, action, now, "已更新观众屏蔽偏好")
        elif action == "remove":
            post = next((post for post in state["posts"] if post["id"] == args.get("post_id")), None)
            if post is None or post["removed_at"] is not None:
                raise Problem("not_found")
            post["body"], post["removed_at"] = None, now
            self.audit(state, action, now, "撤下 AI 回复并清除正文", content_id=post["id"])
        else:
            raise Problem("invalid_request")
        return {}

    def update_grant(self, state, account, action, now):
        grant = account["grant"]
        current = grant_status(grant, now)
        stale = grant["policy_version"] != state["policy_version"]
        if action == "authorize" and (current in ("revoked", "expired") or stale):
            if stale:
                grant["status"] = "revoked"
                self.expire(state, now)
            account["grant"] = self.new_grant(grant["account_id"], now, state["policy_version"])
        elif (action, current) in {("pause", "active"), ("resume", "paused"), ("revoke", "active"), ("revoke", "paused")}:
            if action == "resume" and stale:
                raise Problem("policy_changed")
            grant["status"] = {"pause": "paused", "resume": "active", "revoke": "revoked"}[action]
        else:
            raise Problem("admission_denied", reason="invalid_grant_transition")
        account["approval"], account["token"] = None, None
        state["tokens"] = {key: token for key, token in state["tokens"].items() if token["grant_id"] != grant["id"]}
        self.audit(state, action, now, {"authorize": "已签发模拟授权", "pause": "已暂停授权", "resume": "已恢复授权", "revoke": "已撤销授权"}[action])
        self.expire(state, now)

    def update_draft(self, state, account, action, args, now):
        body = args.get("body")
        if not isinstance(body, str) or not body.strip() or len(body) > 500:
            raise Problem("invalid_request")
        grant = account["grant"]
        if action == "approve":
            self.active_account(state, grant["account_id"], now)
            target = self.authorized_target(state, account, args.get("target_id", self.default_target))
            body, operation_id, parent_id = self.publication_inputs(args)
            account["approval"] = {
                "kind": "approval_record", "grant_id": grant["id"], "target_id": target["id"],
                "target_version": target["version"], "content_sha256": digest(body.encode()), "operation_id": operation_id,
                "parent_id": parent_id, "expires_at": min(now + self.governance["approval"]["ttl_seconds"], grant["expires_at"]),
            }
            VALIDATORS["0.2"].validate(account["approval"])
        elif body != account["draft"]:
            account["approval"] = None
        account["draft"] = body
        self.audit(state, action, now, "已批准当前正文及目标版本" if action == "approve" else "已保存回复草稿")
