"""Transport-neutral problem details."""

from math import ceil


STATUSES = {
    "invalid_request": 400, "invalid_token": 401, "admission_denied": 403,
    "policy_changed": 403, "approval_required": 403, "ai_reply_denied": 403,
    "not_found": 404, "operation_conflict": 409, "rate_limited": 429,
    "authorization_unavailable": 503,
}


class Problem(Exception):
    def __init__(self, code, *, now=None, **details):
        super().__init__(code)
        self.code = code
        self.status = STATUSES[code]
        self.details = details
        self.headers = {}
        if now is not None and "retry_at" in details:
            self.headers["Retry-After"] = str(max(1, ceil(details["retry_at"] - now)))

    def document(self):
        return {
            "type": f"urn:aipc:problem:{self.code}",
            "title": self.code.replace("_", " ").capitalize(),
            "status": self.status,
            "code": self.code,
            **self.details,
        }
