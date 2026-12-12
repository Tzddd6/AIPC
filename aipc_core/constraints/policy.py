"""Bounds for local, platform-wide policy revisions."""

from copy import deepcopy

from ..errors import Problem
from ..validation import VALIDATORS
from .grant import AUTONOMY_LEVELS, GRANT_DURATIONS


POLICY = VALIDATORS["0.2"].evolve(schema={"$ref": "#/$defs/admissionPolicy"})


def defaults(governance):
    return {
        "max_level": AUTONOMY_LEVELS[-1], "max_grant_seconds": GRANT_DURATIONS[-1],
        "approval_seconds": governance["approval"]["ttl_seconds"],
        "channels": list(governance["delivery"]["allowed_channels"]), "hide_pending": False,
    }


def validate_policy(value, limits):
    if (not POLICY.is_valid(value) or type(value["max_grant_seconds"]) is not int
            or type(value["approval_seconds"]) is not int
            or value["approval_seconds"] > limits["approval_seconds"]
            or not set(value["channels"]).issubset(limits["channels"])):
        raise Problem("invalid_request", reason="invalid_policy")
    return {**value, "channels": [c for c in limits["channels"] if c in value["channels"]]}


def effective_governance(governance, policy):
    result = deepcopy(governance)
    result["approval"]["ttl_seconds"] = policy["approval_seconds"]
    result["delivery"]["allowed_channels"] = list(policy["channels"])
    return result
