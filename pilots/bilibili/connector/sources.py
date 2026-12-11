"""Local simulation source and offline projection of official archive fixtures."""

from datetime import datetime, timezone

from aipc_core.adapters import demo_engine
from aipc_core.errors import Problem


class SimulationBilibiliSource:
    def __init__(self, directory):
        self.directory = directory

    def engine(self):
        return demo_engine(self.directory)


class OfficialSandboxBilibiliSource:
    """Offline mapping only. A live, approved transport has yet to be implemented."""

    enabled = False

    @staticmethod
    def _data(response, now, retry_after):
        if not isinstance(response, dict) or type(response.get("code")) is not int:
            raise Problem("authorization_unavailable", reason="upstream_response_invalid")
        code = response["code"]
        if code == 127001:
            raise Problem("invalid_token", reason="upstream_token_invalid")
        if code in (127007, 127011, 127304):
            raise Problem("admission_denied", reason="upstream_scope_denied")
        if code in (127009, 127306):
            delay = retry_after if type(retry_after) is int and retry_after > 0 else 60
            raise Problem("rate_limited", now=now, limit_id="bilibili-upstream", retry_at=now + delay)
        if code:
            raise Problem("authorization_unavailable", reason="upstream_failure")
        if not isinstance(response.get("data"), dict):
            raise Problem("authorization_unavailable", reason="upstream_response_invalid")
        return response["data"]

    def archive_metadata(self, detail, *, now, listing=None, retry_after=None):
        archive = self._data(detail, now, retry_after)
        resource_id = archive.get("resource_id")
        if not isinstance(resource_id, str) or not resource_id:
            raise Problem("authorization_unavailable", reason="upstream_response_invalid")
        title = archive.get("title")
        if title is None and listing is not None:
            items = self._data(listing, now, retry_after).get("list")
            if not isinstance(items, list):
                raise Problem("authorization_unavailable", reason="upstream_response_invalid")
            matched = next((item for item in items if isinstance(item, dict) and item.get("resource_id") == resource_id), {})
            title = matched.get("title")
        published = archive.get("ptime")
        try:
            published_at = (datetime.fromtimestamp(published, timezone.utc).isoformat().replace("+00:00", "Z")
                            if type(published) is int and published > 0 else None)
        except (OverflowError, OSError, ValueError):
            raise Problem("authorization_unavailable", reason="upstream_response_invalid") from None
        section = archive.get("tid")
        return {"id": resource_id, "title": title if isinstance(title, str) else None,
                "published_at": published_at, "section_id": section if type(section) is int else None,
                "visibility": "unknown"}
