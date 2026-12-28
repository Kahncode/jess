"""The library's tests, in the sandbox, and what each script takes and gives. Leaves `result.json`."""

import json
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

_DESCRIBE = """
import importlib, json, sys
sys.path[:0] = [".", "packages"]
found = {}
for name in sys.argv[1:]:
    module = importlib.import_module(f"library.scripts.{name}")
    found[name] = {
        "takes": module.Given.model_json_schema(),
        "gives": module.Answer.model_json_schema(mode="serialization"),
    }
json.dump(found, open("described.json", "w"))
"""
_REPORT = Path("tests.xml")


def _ran(*command: str) -> subprocess.CompletedProcess[str]:
    # A plugin a package brings isn't loaded: the tests are run in one way
    environment = os.environ | {"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
    return subprocess.run(
        [sys.executable, "-I", "-B", *command],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        check=False,
    )


def _tested(tests: list[str]) -> list[str]:
    if not tests:
        return []
    options = ("--quiet", "--tb=short", "-p", "no:cacheprovider", "--junit-xml", str(_REPORT))
    done = _ran("-m", "pytest", *options, *tests)
    if done.returncode != 0 or not _REPORT.is_file():
        return [done.stdout or f"The tests ended with the exit code {done.returncode}"]
    # A test that is skipped, or expected to fail, shows nothing: neither does a file without any
    passed: set[str] = set()
    for case in ET.parse(_REPORT).iter("testcase"):  # noqa: S314 - the run's own
        if len(case.findall("skipped")):
            return [f"{case.get('classname')}: the test {case.get('name')} doesn't run"]
        # "library.scripts.total_test", and the names of the classes it is in, if any
        passed.add(f"{case.get('classname')}.")
    return [f"{path}: none of its tests ran" for path in tests if not _any_of(path, passed)]


def _any_of(path: str, passed: set[str]) -> bool:
    module = f"{path.removesuffix('.py').replace('/', '.')}."
    return any(each.startswith(module) for each in passed)


def _described(scripts: list[str]) -> tuple[list[str], dict[str, object]]:
    if not scripts:
        return [], {}
    done = _ran("-c", _DESCRIBE, *scripts)
    if done.returncode != 0:
        return [f"What the scripts take and give can't be read:\n{done.stdout}"], {}
    return [], json.loads(Path("described.json").read_text(encoding="utf-8"))


def main(asked: dict[str, list[str]]) -> None:
    problems = _tested(asked["tests"])
    unread, scripts = ([], {}) if problems else _described(asked["scripts"])
    result = json.dumps({"problems": [*problems, *unread], "scripts": scripts})
    # Alone comes back
    for each in Path().iterdir():
        shutil.rmtree(each, ignore_errors=True) if each.is_dir() else each.unlink()
    Path("result.json").write_text(result, encoding="utf-8")


if __name__ == "__main__":
    main(json.loads(sys.argv[1]))
