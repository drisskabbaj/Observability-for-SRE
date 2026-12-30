"""Keep image, package and CI versions aligned with versions.yml."""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = "# Generated from versions.yml by make sync-versions.\n"
IMAGE_FILES = ["app/Dockerfile", "compose.yml", "compose.zabbix.yml", "docs/recovery.md"]
WORKFLOW = ".github/workflows/ci.yml"


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def requirements(packages):
    return "".join(f"{name}=={version}\n" for name, version in packages.items())


def expected_files(versions):
    files = {name: read(name) for name in [*IMAGE_FILES, WORKFLOW]}

    def replace(names, pattern, value):
        found = 0
        for name in names:
            files[name], count = re.subn(pattern, lambda m: m[1] + value, files[name], flags=re.M)
            found += count
        if not found:
            sys.exit(f"No match for {pattern} in {', '.join(names)}")

    for image, tag in versions["images"].items():
        replace(IMAGE_FILES, rf"((?:^FROM |image: | ){re.escape(image)}:)[\w.-]+", tag)

    python = ".".join(versions["images"]["python"].split(".")[:2])
    replace([WORKFLOW], r"(python-version: ).+$", f'"{python}"')
    replace([WORKFLOW], r"(runs-on: ).+$", versions["runner"])
    for action, ref in versions["actions"].items():
        replace([WORKFLOW], rf"(uses: {re.escape(action)}@).+$", ref)

    files["app/requirements.txt"] = HEADER + requirements(versions["app_packages"])
    files["tests/requirements.txt"] = (
        HEADER + "-r ../app/requirements.txt\n" + requirements(versions["test_packages"])
    )
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "sync"])
    command = parser.parse_args().command
    # JSON-compatible YAML can be read without installing a YAML package.
    versions = json.loads(read("versions.yml").removeprefix("---\n"))
    files = expected_files(versions)
    stale = [name for name, text in files.items() if read(name) != text]
    if command == "check" and stale:
        sys.exit(f"Versions differ in {', '.join(stale)}. Run make sync-versions.")
    if command == "sync":
        for name in stale:
            (ROOT / name).write_text(files[name], encoding="utf-8", newline="\n")
            print(f"Updated {name}")


if __name__ == "__main__":
    main()
