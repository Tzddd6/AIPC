"""Validate wire documents, grant subsets and original Skill bytes."""

from datetime import datetime
from hashlib import sha256
from hmac import compare_digest
import json
from pathlib import Path
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker


ROOT = Path(__file__).resolve().parent.parent
FORMATS = FormatChecker()
SCHEMAS = {
    version: json.loads((ROOT / "schemas" / f"aipc-v{version}.schema.json").read_text(encoding="utf-8"))
    for version in ("0.1", "0.2")
}
VALIDATORS = {version: Draft202012Validator(schema, format_checker=FORMATS) for version, schema in SCHEMAS.items()}
CHANNELS = tuple(SCHEMAS["0.2"]["$defs"]["channel"]["enum"])


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def verify_skill(original: bytes, expected: str) -> None:
    if not isinstance(expected, str) or not compare_digest(digest(original), expected):
        raise ValueError("Skill SHA-256 digest mismatch")


def origin(value):
    url = urlsplit(value)
    if url.scheme != "https" or not url.hostname or url.username is not None or url.password is not None:
        raise ValueError("Expected an HTTPS origin")
    return url.scheme, url.hostname, url.port if url.port is not None else 443


def index_unique(records, fields):
    index = {}
    for record in records:
        key = tuple(record[field] for field in fields)
        if key in index:
            raise ValueError(f"Duplicate record for {fields}")
        index[key] = record
    return index


def validate_profile(profile, skill_bytes):
    VALIDATORS["0.1"].validate(profile)
    if profile["kind"] != "platform_profile":
        raise ValueError("Expected platform_profile")
    expected = origin(profile["platform"])
    urls = [profile["policy_url"], profile["enrollment_url"], profile["skill"]["url"]]
    urls.extend(item["url"] for item in profile["connectors"])
    if any(origin(url) != expected for url in urls):
        raise ValueError("Platform, policy, Skill and connector URLs must be same-origin")
    index_unique(profile["connectors"], ("id",))
    index_unique(profile["actions"], ("resource", "action"))
    index_unique(profile["data_uses"], ("resource", "data_category", "recipient", "purpose"))
    verify_skill(skill_bytes, profile["skill"]["sha256"])


def validate_grant(profile, grant, skill_bytes):
    validate_profile(profile, skill_bytes)
    VALIDATORS["0.1"].validate(grant)
    if (grant["kind"] != "permission_grant" or origin(grant["platform"]) != origin(profile["platform"])
            or grant["policy_version"] != profile["policy_version"]):
        raise ValueError("Grant must match platform origin and policy version")
    if datetime.fromisoformat(grant["issued_at"]) >= datetime.fromisoformat(grant["expires_at"]):
        raise ValueError("Grant expiry must follow issuance")
    for bucket, fields, cap in (
        ("actions", ("resource", "action"), "per_minute"),
        ("data_uses", ("resource", "data_category", "recipient", "purpose"), "retention_seconds"),
    ):
        baseline = index_unique(profile[bucket], fields)
        for key, value in index_unique(grant[bucket], fields).items():
            if key not in baseline or value[cap] > baseline[key][cap]:
                raise ValueError(f"Grant exceeds platform {bucket}")


def load_manifest(path: Path) -> dict:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    VALIDATORS["0.2"].validate(manifest)
    if manifest["kind"] != "connector_manifest":
        raise ValueError("Expected connector manifest")
    verify_skill((path.parent / manifest["skill"]["path"]).read_bytes(), manifest["skill"]["sha256"])
    return manifest
