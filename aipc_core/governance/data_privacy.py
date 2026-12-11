"""Approved data deliveries, retention deadlines and deletion receipts."""

from ..constraints.grant import grant_status
from ..errors import Problem
from ..validation import VALIDATORS


def approved_data_use(rules, data_category, recipient, purpose):
    permitted = next((rule for rule in rules if (rule["data_category"], rule["recipient"], rule["purpose"])
                      == (data_category, recipient, purpose)), None)
    if permitted is None:
        raise Problem("admission_denied", reason="data_use_denied")
    return permitted


def create_delivery(delivery_id, permitted, grant, target_id, now):
    delivery = {
        **permitted, "kind": "data_delivery", "id": delivery_id,
        "grant_id": grant["id"], "account_id": grant["account_id"],
        "target_id": target_id, "delivered_at": now, "expires_at": now + permitted["retention_seconds"],
        "deletion_requested_at": None, "deletion_reason": None, "deletion_receipt": None,
    }
    VALIDATORS["0.2"].validate(delivery)
    return delivery


def check_delivery_link(deliveries, delivery_id, grant_id, target_id):
    if delivery_id is None:
        return
    if not isinstance(delivery_id, str) or not any(
        (item["id"], item["grant_id"], item["target_id"]) == (delivery_id, grant_id, target_id) for item in deliveries
    ):
        raise Problem("admission_denied", reason="delivery_out_of_scope")


def request_due_deletions(deliveries, accounts, now):
    for delivery in deliveries:
        if delivery["deletion_requested_at"] is not None:
            continue
        grant = accounts[delivery["account_id"]]["grant"]
        if grant["id"] != delivery["grant_id"] or grant["status"] == "revoked":
            reason = "grant_revoked"
        elif grant_status(grant, now) == "expired":
            reason = "grant_expired"
        elif now >= delivery["expires_at"]:
            reason = "retention_expired"
        else:
            continue
        delivery["deletion_requested_at"], delivery["deletion_reason"] = now, reason
        yield delivery


def record_deletion_receipt(deliveries, delivery_id, recipient, now):
    delivery = next((item for item in deliveries if item["id"] == delivery_id), None)
    if not delivery or delivery["recipient"] != recipient or delivery["deletion_requested_at"] is None:
        raise Problem("admission_denied", reason="deletion_not_requested")
    if delivery["deletion_receipt"] is not None:
        return delivery["deletion_receipt"], False
    receipt = {
        "kind": "deletion_receipt", "delivery_id": delivery["id"], "recipient": delivery["recipient"], "deleted_at": now,
    }
    VALIDATORS["0.2"].validate(receipt)
    delivery["deletion_receipt"] = receipt
    return receipt, True
