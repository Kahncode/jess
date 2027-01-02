"""
The end-to-end journeys: the production stack against a fake Google, OpenRouter and push service, driven in a browser. Linux or macOS, Docker.

    uv run scripts/e2e.py                          # build the images, start a new stack, run every journey, remove it
    uv run scripts/e2e.py -- --project phone task  # only the journeys of web/e2e/task.spec.ts, on the phone
    uv run scripts/e2e.py --keep                   # leave the stack running, to look at it or run a journey again

What follows `--` goes to Playwright. The stack is its own Compose project, in .tmp/e2e, which each run empties first:
it never touches the one of scripts/stack.py. A journey that fails leaves its trace and screenshot in web/test-results/,
with the containers' logs, and a report in web/playwright-report/. How to add a journey: docs/guides/end-to-end.md.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys

import stack

ROOT = stack.REPO / ".tmp" / "e2e"
OVERRIDE = stack.REPO / "tests" / "e2e" / "compose.yaml"
WEB = stack.REPO / "web"
RESULTS = WEB / "test-results"
PROJECT = "jess-e2e"
# Beside the development stack's, so both can run
APP_PORT, ADMIN_PORT, GOOGLE_PORT, MODELS_PORT, PUSH_PORT = 18080, 18081, 18090, 18091, 18092
ADDRESS = f"http://localhost:{APP_PORT}"


def prepare(image: str) -> list[str]:
    """Prepare the stack's folder. Returns the start of its Compose commands."""
    env_file = stack.prepare(ROOT, image, ADDRESS)
    ports = {
        "JESS_APP_PORT": APP_PORT,
        "JESS_ADMIN_PORT": ADMIN_PORT,
        "JESS_E2E_GOOGLE_PORT": GOOGLE_PORT,
        "JESS_E2E_MODELS_PORT": MODELS_PORT,
        "JESS_E2E_PUSH_PORT": PUSH_PORT,
    }
    with env_file.open("a", encoding="utf-8") as env:
        env.writelines(f"{name}={port}\n" for name, port in ports.items())
    return [*stack.compose(env_file), "--file", str(OVERRIDE), "--project-name", PROJECT]


def remove(compose: list[str], image: str) -> None:
    """Remove the stack and what its folder holds. PostgreSQL's files are its own user's: a container deletes them."""
    stack.run([*compose, "down", "--volumes", "--remove-orphans"])
    delete = ["--entrypoint", "find", image, "/e2e", "-mindepth", "1", "-delete"]
    stack.run(["docker", "run", "--rm", "--network", "none", "--user", "0:0", "--volume", f"{ROOT}:/e2e", *delete])


def journeys(compose: list[str], arguments: list[str]) -> int:
    # From web/, where corepack finds the pnpm version to use
    playwright = [shutil.which("pnpm") or "pnpm", "exec", "playwright"]
    # Does nothing when this version's browser is there
    install = subprocess.run([*playwright, "install", "chromium"], cwd=WEB, check=False)  # noqa: S603 - our own command
    if install.returncode != 0:
        return install.returncode
    # The journeys run commands in the containers, such as the one that prints a setup code (web/e2e/stack.ts)
    told = {
        "JESS_E2E_COMPOSE": json.dumps(compose),
        "JESS_E2E_ADDRESS": ADDRESS,
        "JESS_E2E_GOOGLE": f"http://localhost:{GOOGLE_PORT}",
        "JESS_E2E_MODELS": f"http://localhost:{MODELS_PORT}",
        "JESS_E2E_PUSH": f"http://localhost:{PUSH_PORT}",
    }
    command = [*playwright, "test", "--config", "e2e/playwright.config.ts", *arguments]
    return subprocess.run(command, cwd=WEB, env=os.environ | told, check=False).returncode  # noqa: S603 - our own command


def save_logs(compose: list[str]) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    with (RESULTS / "containers.log").open("w", encoding="utf-8") as log:
        command = [*compose, "logs", "--no-color", "--timestamps"]
        subprocess.run(command, cwd=stack.REPO, stdout=log, stderr=subprocess.STDOUT, check=False)  # noqa: S603 - our own command


def main(argv: list[str] | None = None) -> int:
    if sys.platform == "win32":
        print("error: the stack runs on Linux or macOS, as on a server", file=sys.stderr)
        return 1
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--image", default=stack.DEFAULT_IMAGE, help="the image's tag (default: %(default)s)")
    parser.add_argument("--no-build", action="store_true", help="use the images as they are, without building them")
    parser.add_argument("--keep", action="store_true", help="leave the stack running at the end")
    parser.add_argument("playwright", nargs="*", help="after `--`: what Playwright's `test` command takes")
    args = parser.parse_args(argv)
    if not args.no_build and (code := stack.build(args.image)) != 0:
        return code
    compose = prepare(args.image)
    remove(compose, args.image)
    compose = prepare(args.image)
    code = 1
    try:
        code = stack.run([*compose, "up", "--detach", "--wait", "--wait-timeout", "180"])
        code = code or journeys(compose, args.playwright)
    finally:
        if code != 0:
            save_logs(compose)
        if args.keep:
            print(f"Jess runs at {ADDRESS}. The next run removes it.")
        else:
            remove(compose, args.image)
    return code


if __name__ == "__main__":
    sys.exit(main())
