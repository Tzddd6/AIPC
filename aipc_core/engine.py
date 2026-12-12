"""Orchestration and transaction boundaries for shared platform actions."""

from copy import deepcopy
import re
import sqlite3
from time import time
from uuid import uuid4

from .capabilities import comments, drafts
from .constraints import policy
from .constraints.approval import approval_matches, check_target_version, create_approval
from .constraints.auth import LocalAuthority
from .constraints.grant import (
    AUTONOMY_LEVELS, GRANT_DURATIONS, autonomy_level, check_autonomy, shorten_grant,
    check_active_grant, check_platform_admission, check_reply_target, check_target_scope, grant_status, new_grant, next_grant_status,
)
from .constraints.rate_limit import (
    COMMENT_LIMITS, check_comment_page_size, check_publication_quota, check_read_quota, enforce_comment_quota, rolling_windows,
)
from .errors import Problem
from .governance import audit, data_privacy, delivery, moderation
from .governance.delivery import VIEWERS as VIEWERS
from .validation import CHANNELS as CHANNELS, VALIDATORS, digest, index_unique


IDENTIFIER = re.compile(VALIDATORS["0.2"].schema["$defs"]["identifier"]["pattern"])
PROTECTED = {
    "aipc_read_target": "read_target", "aipc_list_comments": "list_comments", "aipc_preview_publish": "preview_publish",
    "aipc_publish": "publish", "aipc_introspect": "introspect",
}
LOCAL = {
    "aipc_get_status": "status", "aipc_snapshot": "snapshot", "aipc_manage": "manage",
    "aipc_issue_token": "issue_token", "aipc_preview_delivery": "preview_delivery",
    "aipc_record_data_deletion": "record_data_deletion", "aipc_query_audit": "query_audit",
}


def identifier(prefix):
    return f"{prefix}-{uuid4().hex}"


class Engine:
    def __init__(self, profile, targets, store, *, clock=time, authority=None, read_limit=None):
        VALIDATORS["0.2"].validate(profile)
        self.profile = deepcopy(profile)
        self.governance = self.profile["governance"]
        self.policy_limits = policy.defaults(self.governance)
        self.initial_policy = policy.validate_policy(profile.get("admission_policy", self.policy_limits), self.policy_limits)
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
        self.comment_limits = self.governance.get("comment_limits", COMMENT_LIMITS)
        if self.comment_limits["max_items"] < self.comment_limits["max_page_size"]:
            raise ValueError("The rolling comment item limit must fit one maximum-sized page")

    def new_grant(self, account_id, now, policy_version, duration=86400):
        return new_grant(identifier("grant"), account_id, now, policy_version, self.resource, self.data_uses.values(), duration)

    def initial_state(self, now):
        return {
            "policy_version": self.policy_version,
            "admission_policy": deepcopy(self.initial_policy),
            "target_versions": {},
            "target_states": {}, "platform_enabled": True,
            "accounts": {account: {
                "grant": self.new_grant(account, now, self.policy_version, self.initial_policy["max_grant_seconds"]),
                "autonomy_level": self.initial_policy["max_level"], "approval": None, "token": None,
                "draft": "感谢分享！这是一条等待人工审批的模拟回复。",
            } for account in self.accounts},
            "posts": [{
                "kind": "content_record", "id": f"demo-reply-{index:03}", "target_id": self.default_target,
                "account_id": account, "created_at": now - 90000 - index, "removed_at": None,
                "body": "欢迎来到 AIPC 模拟讨论。切换观众偏好可以查看 AI 回复的显隐效果。",
            } for index, account in enumerate(self.accounts, start=1)],
            "events": [], "tokens": {}, "used_proofs": {}, "deliveries": [], "reads": [], "comment_reads": [],
            "communities": {self.default_target: self.community_defaults()},
            "viewer": {"preference": "show", "blocked_account": None},
        }

    def community_defaults(self):
        return {"enabled": True, "allow_ai_to_ai_reply": self.governance.get("allow_ai_to_ai_reply", False)}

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
                state.setdefault("admission_policy", deepcopy(self.policy_limits))
                policy.validate_policy(state["admission_policy"], self.policy_limits)
                state.setdefault("target_versions", {})
                state.setdefault("target_states", {})
                state.setdefault("platform_enabled", True)
                for target in self.targets.values():
                    if target["resource"] == self.resource:
                        state["communities"].setdefault(target["id"], self.community_defaults())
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
                        reason = error.details.get("reason")
                        label = f"{action} / {error.code}"
                        self.audit(state, "denied", now, f"{label} / {reason}" if reason else label)
                else:
                    return result
            raise failure
        except sqlite3.Error:
            raise Problem("authorization_unavailable") from None

    def expire(self, state, now):
        for account in state["accounts"].values():
            grant = account["grant"]
            if grant["status"] in ("active", "paused") and now >= grant["expires_at"]:
                grant["status"] = "expired"
                self.invalidate_approvals(state, account, grant["id"])
                self.audit(state, "grant_expired", now, f"{grant['account_id']} · 授权已到期")
        for collection in ("tokens", "used_proofs"):
            state[collection] = {key: value for key, value in state[collection].items()
                                 if (value["expires_at"] if isinstance(value, dict) else value) > now}
        state["reads"] = [read for read in state["reads"] if read["at"] > now - 60]
        state["comment_reads"] = [row for row in state.get("comment_reads", ())
                                  if row["at"] > now - self.comment_limits["window_seconds"]]
        for item in data_privacy.request_due_deletions(state["deliveries"], state["accounts"], now):
            self.audit(state, "deletion_requested", now, f"{item['recipient']} / {item['deletion_reason']}", delivery_id=item["id"])

    def audit(self, state, action, now, label, *, content_id=None, delivery_id=None, operation_id=None):
        event = {"kind": "audit_record", "action": action, "at": now, "label": label}
        event.update({key: value for key, value in {"content_id": content_id, "delivery_id": delivery_id,
                                                   "operation_id": operation_id}.items() if value is not None})
        state["events"].insert(0, event)
        del state["events"][self.governance["retention"]["audit_max_entries"]:]

    def query_audit(self, state, now, args):
        operation_id, delivery_id = args.get("operation_id"), args.get("delivery_id")
        if operation_id is not None and delivery_id is not None:
            raise Problem("invalid_request")
        for value in (operation_id, delivery_id):
            if value is not None and (not isinstance(value, str) or not IDENTIFIER.fullmatch(value)):
                raise Problem("invalid_request")
        return {"events": audit.linked_events(state["events"], operation_id, delivery_id)}

    def account(self, state, args):
        account_id = args.get("account_id", self.profile["account"]["id"])
        if not isinstance(account_id, str) or account_id not in self.accounts:
            raise Problem("admission_denied")
        if account_id not in state["accounts"]:
            raise Problem("authorization_unavailable")
        return state["accounts"][account_id]

    def active_account(self, state, account_id, now):
        account = self.account(state, {"account_id": account_id})
        check_platform_admission(state.get("platform_enabled", True))
        check_active_grant(account["grant"], state["policy_version"], now)
        return account

    def target_context(self, state, target_id):
        target = self.targets.get(target_id) if isinstance(target_id, str) else None
        if target is None:
            return None
        override = state.get("target_states", {}).get(target_id)
        status = override or target.get("target_state", "public" if target["public"] else "self_only")
        return {**target, "target_state": status, "public": target["public"] if override is None else status != "self_only",
                "version": state["target_versions"].get(target_id, target["version"])}

    def authorized_target(self, state, account, target_id):
        if not isinstance(target_id, str):
            raise Problem("admission_denied", reason="target_out_of_scope")
        target = self.target_context(state, target_id)
        check_target_scope(account["grant"], target, state["communities"].get(target_id))
        return target

    def status(self, state, now, args):
        status = {**deepcopy(self.profile), "policy_version": state["policy_version"]}
        status["admission_policy"] = deepcopy(state["admission_policy"])
        status["governance"] = policy.effective_governance(self.governance, state["admission_policy"])
        target = self.target_context(state, self.default_target)
        for field in ("version", "target_state", "section_id", "contains_ai_generated_content"):
            if field in target:
                status["target"][field] = target[field]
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
        grant = account["grant"]
        permitted = data_privacy.approved_data_use(
            grant["data_uses"], args.get("data_category"), args.get("recipient"), args.get("purpose"),
        )
        check_read_quota(state["reads"], grant["id"], self.read_limit, now)
        state["reads"].append({"grant_id": grant["id"], "at": now})
        item = self.deliver_data(state, now, permitted, grant, target["id"])
        return {"allowed": True, "target": self.public_target(target, with_body=True), "delivery": item}

    def deliver_data(self, state, now, permitted, grant, target_id, *, paginated=False):
        item = data_privacy.create_delivery(identifier("delivery"), permitted, grant, target_id, now)
        state["deliveries"].insert(0, item)
        action = "comments_listed" if paginated else "data_delivered"
        label = "已交付评论摘要" if paginated else "已交付样例数据"
        self.audit(state, action, now, f"{label} · {item['recipient']}", delivery_id=item["id"])
        self.expire(state, now)
        return item

    def list_comments(self, state, now, args, account):
        target = self.authorized_target(state, account, args.get("target_id"))
        grant = account["grant"]
        permitted = data_privacy.approved_data_use(
            grant["data_uses"], "public_thread_text", args.get("recipient"), args.get("purpose"),
        )
        page_size, cursor = args.get("page_size", 2), args.get("cursor")
        if (type(page_size) is not int or page_size < 1 or
                (cursor is not None and (not isinstance(cursor, str) or not IDENTIFIER.fullmatch(cursor)))):
            raise Problem("invalid_request")
        check_comment_page_size(page_size, self.comment_limits, now)
        page = comments.comment_page(comments.public_comments(target, moderation.visible_posts(state)), cursor, page_size)
        count = len(page["comments"])
        enforce_comment_quota(state["comment_reads"], grant["account_id"], count, self.comment_limits, now)
        state["comment_reads"].append({"account_id": grant["account_id"], "at": now, "pages": 1, "items": count})
        item = self.deliver_data(state, now, permitted, grant, target["id"], paginated=True)
        return {**page, "delivery": item}

    @staticmethod
    def public_target(target, *, with_body=False):
        result = {field: target[field] for field in ("id", "title", "version", "published_at")}
        for field in ("section_id", "target_state", "contains_ai_generated_content"):
            if field in target:
                result[field] = target[field]
        if with_body:
            result.update(body=target["body"], content_trust=comments.CONTENT_TRUST)
        return result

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
        check_autonomy(account, "aipc_publish" if write else "aipc_preview_publish")
        body, operation_id, parent_id = self.publication_inputs(args)
        target = self.authorized_target(state, account, args.get("target_id"))
        grant = account["grant"]
        check_target_version(args.get("target_version"), target["version"])
        draft_id = args.get("draft_id")
        if draft_id is not None and operation_id != draft_id:
            raise Problem("operation_conflict")
        body_hash = digest(body.encode())
        existing = next((post for post in state["posts"] if post.get("operation_id") == operation_id), None)
        if existing:
            if (existing["grant_id"], existing["target_id"], existing["target_version"], existing.get("parent_id"),
                existing["content_sha256"]) != (grant["id"], target["id"], target["version"], parent_id, body_hash):
                raise Problem("operation_conflict")
            return {"allowed": True, "post_id": existing["id"], "replayed": True}
        community = state["communities"][target["id"]]
        visible_comments = comments.public_comments(target, moderation.visible_posts(state)) if parent_id else None
        check_reply_target(state["posts"], target, parent_id, community, visible_comments=visible_comments)
        queued = drafts.get_draft(account, draft_id) if draft_id is not None else None
        approval = queued["approval"] if queued is not None else account["approval"]
        if not approval_matches(approval, grant=grant, target=target, body=body, operation_id=operation_id,
                                parent_id=parent_id, now=now):
            raise Problem("approval_required")
        check_publication_quota(state["posts"], self.governance["rate_limits"], grant["account_id"], target["id"], now)
        if not write:
            return {"allowed": True}
        post = {
            "kind": "content_record", "id": identifier("reply"), "target_id": target["id"], "target_version": target["version"],
            "account_id": grant["account_id"], "body": body, "created_at": now, "removed_at": None,
            "operation_id": operation_id, "grant_id": grant["id"], "content_sha256": body_hash, "parent_id": parent_id,
        }
        delivery_id = queued["delivery_id"] if queued is not None else None
        if delivery_id is not None:
            post["delivery_id"] = delivery_id
        VALIDATORS["0.2"].validate(post)
        state["posts"].insert(0, post)
        if queued is None:
            account.update(draft="", draft_parent_id=None, approval=None)
        else:
            del account["drafts"][draft_id]
        self.audit(state, "publish", now, "模拟发布 AI 回复", content_id=post["id"],
                   operation_id=operation_id, delivery_id=delivery_id)
        return {"allowed": True, "post_id": post["id"]}

    def preview_delivery(self, state, now, args):
        target_id = args.get("target_id", self.default_target)
        return delivery.preview_delivery(
            moderation.visible_posts(state), self.accounts, state["viewer"], state["admission_policy"]["channels"],
            target_id, args.get("channel"), target=self.target_context(state, target_id),
        )

    def record_data_deletion(self, state, now, args):
        receipt, created = data_privacy.record_deletion_receipt(
            state["deliveries"], args.get("delivery_id"), args.get("recipient"), now,
        )
        if created:
            self.audit(state, "data_deleted", now, f"接收方已确认删除 · {receipt['recipient']}", delivery_id=receipt["delivery_id"])
        return {"deletion_receipt": receipt}

    def snapshot(self, state, now, args):
        account = self.account(state, args)
        grant = {**account["grant"], "status": grant_status(account["grant"], now)}
        try:
            check_platform_admission(state["platform_enabled"])
            check_active_grant(account["grant"], state["policy_version"], now)
            target = self.authorized_target(state, account, self.default_target)
        except Problem:
            target = None
        approval = account["approval"]
        if not (target and approval and approval_matches(
            approval, grant=grant, target=target, body=account["draft"], operation_id=approval["operation_id"],
            parent_id=approval["parent_id"], now=now,
        )):
            approval = None
        return {
            "platform": self.profile["platform"], "policy_version": state["policy_version"],
            "account": self.accounts[grant["account_id"]], "accounts": list(self.accounts.values()),
            "autonomy_level": autonomy_level(account),
            "grant_durations": [s for s in GRANT_DURATIONS if s <= state["admission_policy"]["max_grant_seconds"]],
            "admission_policy": deepcopy(state["admission_policy"]), "policy_limits": deepcopy(self.policy_limits),
            "reports": state.get("reports", {}),
            "grant": grant, "token": account["token"], "draft": account["draft"], "approval": approval,
            "draft_parent_id": drafts.primary_draft_parent(account),
            "drafts": [
                {**draft, "approval": self.queued_approval(state, grant, draft, now)}
                for draft in account.get("drafts", {}).values()
            ],
            "target": self.public_target(target) if target else None, "target_id": self.default_target,
            "target_state": self.target_context(state, self.default_target)["target_state"],
            "platform_enabled": state["platform_enabled"], "comment_limits": self.comment_limits,
            "posts": state["posts"], "events": state["events"], "viewer": state["viewer"],
            "deliveries": state["deliveries"], "community": state["communities"][self.default_target],
            "governance": policy.effective_governance(self.governance, state["admission_policy"]),
            "data_uses": list(self.data_uses.values()),
            "quotas": rolling_windows(state["posts"], self.governance["rate_limits"], grant["account_id"], self.default_target, now),
        }

    def manage(self, state, now, args):
        action = args.get("action")
        account = self.account(state, args)
        grant = account["grant"]
        check_autonomy(account, action)
        if action == "set_platform_policy":
            return self.set_platform_policy(state, args, now)
        if action == "set_autonomy":
            check_active_grant(grant, state["policy_version"], now)
            level = args.get("level")
            if level not in AUTONOMY_LEVELS:
                raise Problem("invalid_request")
            if level > state["admission_policy"]["max_level"]:
                raise Problem("admission_denied", reason="platform_policy_limit")
            previous = autonomy_level(account)
            if args.get("grant_id") != grant["id"] or args.get("previous_level") != previous:
                raise Problem("admission_denied", reason="grant_changed")
            if previous != level:
                account["autonomy_level"] = level
                self.invalidate_approvals(state, account, grant["id"])
                self.audit(state, action, now, f"{grant['account_id']} · {previous} → {level}")
        elif action == "shorten_grant":
            shorten_grant(grant, args, state["policy_version"], now)
            self.invalidate_approvals(state, account, grant["id"])
            self.audit(state, action, now, f"{grant['account_id']} · 授权缩短至 {args['duration_seconds']} 秒")
        elif action in ("authorize", "pause", "resume", "revoke"):
            if action == "authorize" and args.get("previous_version", state["policy_version"]) != state["policy_version"]:
                raise Problem("policy_changed")
            if "grant_id" in args and args["grant_id"] != grant["id"]:
                raise Problem("admission_denied", reason="grant_changed")
            duration = args.get("duration_seconds", state["admission_policy"]["max_grant_seconds"])
            self.update_grant(state, account, action, now, duration)
        elif action in ("create_draft", "edit_draft", "cancel_draft") or (action == "approve" and "draft_id" in args):
            return self.manage_drafts(state, account, action, args, now)
        elif action in ("approve", "save_draft"):
            self.update_draft(state, account, action, args, now)
        elif action in ("set_admission", "set_ai_reply", "set_selected_comments_approval"):
            label = moderation.set_community_rule(state["communities"][self.default_target], action, args.get("enabled"))
            self.audit(state, action, now, label)
        elif action == "set_platform_admission":
            enabled = args.get("enabled")
            if type(enabled) is not bool:
                raise Problem("invalid_request")
            state["platform_enabled"] = enabled
            self.audit(state, action, now, "平台准入已开放" if enabled else "平台 AI 准入已熔断")
        elif action == "set_target_state":
            target = self.targets[self.default_target]
            status = args.get("target_state")
            if moderation.set_target_state(state["target_states"], target, status):
                state["target_versions"][target["id"]] = identifier("target")
                state["communities"][target["id"]]["selected_comments_approved"] = False
            self.audit(state, action, now, f"更新模拟目标状态 · {status}")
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
            state["viewer"].update(delivery.viewer_preference(args.get("viewer"), grant["account_id"]))
            self.audit(state, action, now, "已更新观众屏蔽偏好")
        elif action == "set_work_filter":
            enabled = args.get("enabled")
            if type(enabled) is not bool:
                raise Problem("invalid_request")
            state["viewer"]["hide_ai_generated_works"] = enabled
            self.audit(state, action, now, "已更新作品级 AI 标签屏蔽偏好")
        elif action == "report" or (isinstance(action, str) and action in moderation.REVIEW_ACTIONS):
            post, label = moderation.review_post(state, action, args, grant["account_id"], now)
            self.audit(state, action, now, label, content_id=post["id"],
                       operation_id=post.get("operation_id"), delivery_id=post.get("delivery_id"))
        elif action == "remove":
            post = moderation.withdraw_post(state["posts"], args.get("post_id"), now)
            report = state.get("reports", {}).get(post["id"])
            if report:
                report.update(status="removed", updated_at=now)
            self.audit(state, action, now, "撤下 AI 回复并清除正文", content_id=post["id"],
                       operation_id=post.get("operation_id"), delivery_id=post.get("delivery_id"))
        else:
            raise Problem("invalid_request")
        return {}

    def set_platform_policy(self, state, args, now):
        if args.get("previous_version") != state["policy_version"]:
            raise Problem("policy_changed")
        updated = policy.validate_policy(args.get("policy"), self.policy_limits)
        if updated == state["admission_policy"]:
            return {"changed": False, "policy_version": state["policy_version"]}
        previous = state["policy_version"]
        version = identifier("policy")
        state.update(admission_policy=updated, policy_version=version)
        for account in state["accounts"].values():
            grant = account["grant"]
            if grant["status"] in ("active", "paused"):
                grant["status"] = "revoked"
            self.invalidate_approvals(state, account, grant["id"])
            account["autonomy_level"] = min(autonomy_level(account), updated["max_level"])
        self.expire(state, now)
        self.audit(state, "set_platform_policy", now, f"平台准入政策更新 · {previous[:96]} → {version}")
        return {"changed": True, "policy_version": version}

    def update_grant(self, state, account, action, now, duration=86400):
        grant = account["grant"]
        policy_version = state["policy_version"]
        status = next_grant_status(grant, action, policy_version, now)
        if action == "authorize":
            replacement = self.new_grant(grant["account_id"], now, policy_version, duration)
            if duration > state["admission_policy"]["max_grant_seconds"]:
                raise Problem("admission_denied", reason="platform_policy_limit")
            if grant["policy_version"] != policy_version:
                grant["status"] = "revoked"
                self.expire(state, now)
            account["grant"] = replacement
        else:
            grant["status"] = status
        self.invalidate_approvals(state, account, grant["id"], revoke_tokens=action != "pause")
        self.audit(state, action, now, {"authorize": "已签发模拟授权", "pause": "已暂停授权", "resume": "已恢复授权", "revoke": "已撤销授权"}[action])
        self.expire(state, now)

    @staticmethod
    def invalidate_approvals(state, account, grant_id, *, revoke_tokens=True):
        account["approval"], account["token"] = None, None
        for draft in account.get("drafts", {}).values():
            draft["approval"] = None
        if revoke_tokens:
            state["tokens"] = {key: token for key, token in state["tokens"].items() if token["grant_id"] != grant_id}

    def queued_approval(self, state, grant, draft, now):
        if draft["approval"] is None:
            return None
        try:
            check_platform_admission(state["platform_enabled"])
            check_active_grant(grant, state["policy_version"], now)
            target = self.authorized_target(state, {"grant": grant}, draft["target_id"])
        except Problem:
            return None
        if approval_matches(draft["approval"], grant=grant, target=target, body=draft["body"],
                            operation_id=draft["id"], parent_id=draft["parent_id"], now=now):
            return draft["approval"]
        return None

    def manage_drafts(self, state, account, action, args, now):
        if action == "create_draft":
            draft_id = identifier("draft")
            target_id = args.get("target_id", self.default_target)
            delivery_id = args.get("delivery_id")
        else:
            draft = drafts.get_draft(account, args.get("draft_id"))
            draft_id, target_id = draft["id"], draft["target_id"]
            delivery_id = args.get("delivery_id", draft["delivery_id"]) if action == "edit_draft" else draft["delivery_id"]
        if action == "cancel_draft":
            del account["drafts"][draft_id]
        elif action == "approve":
            grant = account["grant"]
            self.active_account(state, grant["account_id"], now)
            target = self.authorized_target(state, account, target_id)
            revision = args.get("draft_revision")
            if type(revision) is not int or revision != draft["revision"]:
                raise Problem("approval_required", reason="draft_changed")
            check_target_version(args.get("target_version"), target["version"])
            draft["approval"] = create_approval(
                grant=grant, target=target, body=draft["body"], operation_id=draft_id, parent_id=draft["parent_id"],
                now=now, ttl=state["admission_policy"]["approval_seconds"],
            )
        else:
            body, _, parent_id = self.publication_inputs({**args, "operation_id": draft_id})
            if not isinstance(target_id, str) or target_id not in self.targets:
                raise Problem("not_found")
            if action == "create_draft" or "delivery_id" in args:
                data_privacy.check_delivery_link(state["deliveries"], delivery_id, account["grant"]["id"], target_id)
            drafts.save_draft(account, draft_id, target_id=target_id, body=body, parent_id=parent_id,
                              delivery_id=delivery_id, now=now)
        labels = {"create_draft": "已创建回复草稿", "edit_draft": "已编辑回复草稿", "cancel_draft": "已取消回复草稿",
                  "approve": "已批准当前正文及目标版本"}
        self.audit(state, action, now, labels[action], delivery_id=delivery_id, operation_id=draft_id)
        return {"draft_id": draft_id}

    def update_draft(self, state, account, action, args, now):
        body = args.get("body")
        if not isinstance(body, str) or not body.strip() or len(body) > 500:
            raise Problem("invalid_request")
        grant = account["grant"]
        if action == "approve":
            self.active_account(state, grant["account_id"], now)
            target = self.authorized_target(state, account, args.get("target_id", self.default_target))
            body, operation_id, parent_id = self.publication_inputs(args)
            account["approval"] = create_approval(
                grant=grant, target=target, body=body, operation_id=operation_id, parent_id=parent_id,
                now=now, ttl=state["admission_policy"]["approval_seconds"],
            )
        else:
            saved_parent = drafts.primary_draft_parent(account)
            parent_id = args.get("parent_id", saved_parent)
            if parent_id is not None and (not isinstance(parent_id, str) or not IDENTIFIER.fullmatch(parent_id)):
                raise Problem("invalid_request")
            if body != account["draft"] or parent_id != saved_parent:
                account["approval"] = None
        account.update(draft=body, draft_parent_id=parent_id)
        self.audit(state, action, now, "已批准当前正文及目标版本" if action == "approve" else "已保存回复草稿",
                   operation_id=operation_id if action == "approve" else None)
