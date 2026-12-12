"""Create a local simulation from the tested Open Forum pilot."""

import argparse
import json
from pathlib import Path
import re
from shutil import copyfile
from tempfile import TemporaryDirectory

from aipc_core.registry import PILOTS, PLATFORM_ID
from aipc_core.validation import VALIDATORS, digest, load_manifest


TEMPLATE = PILOTS / "open-forum"


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def create_connector(platform: str, pilots: Path = PILOTS) -> Path:
    if not PLATFORM_ID.fullmatch(platform) or platform.endswith("-") or "--" in platform:
        raise ValueError("Use 1–48 lowercase letters, digits and single hyphens, starting with a letter.")
    destination = pilots / platform
    if destination.exists():
        raise FileExistsError(f"Refusing to overwrite {destination}")

    # Replace the original namespaces in one pass, including nested parent IDs.
    def render(path):
        text = (TEMPLATE / path).read_text(encoding="utf-8")
        text = re.sub(r"open-forum|\bforum(?=-)", platform, text)
        return text.replace("Open Forum", platform).replace("开源示例论坛", platform)

    with TemporaryDirectory(dir=pilots) as staging:
        root = Path(staging) / platform
        connector = root / "connector"
        connector.mkdir(parents=True)
        copyfile(TEMPLATE / "connector/server.py", connector / "server.py")
        for filename in ("profile.json", "targets.json"):
            data = json.loads(render("connector/" + filename))
            if filename == "profile.json":
                VALIDATORS["0.2"].validate(data)
            write_json(connector / filename, data)

        skill = root / "skills" / platform / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text(render("skills/open-forum/SKILL.md"), encoding="utf-8", newline="\n")
        manifest = json.loads(render("connector/connector.json"))
        manifest["skill"]["sha256"] = digest(skill.read_bytes())
        write_json(connector / "connector.json", manifest)
        load_manifest(connector / "connector.json")
        root.rename(destination)
    return destination / "connector" / "connector.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", help="New platform ID, e.g. garden-club")
    args = parser.parse_args()
    try:
        path = create_connector(args.platform)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Created {path.relative_to(PILOTS.parent).as_posix()}")


if __name__ == "__main__":
    main()
