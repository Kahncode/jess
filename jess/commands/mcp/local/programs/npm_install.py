"""
The packages of `package-lock.json`, downloaded and put in `packages/`, each only when its hash is the lock's.

In a sandbox run of its own, which holds the project's two files alone. No code of a package runs.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def main(index: str) -> None:
    # Apart from what goes back
    with tempfile.TemporaryDirectory() as cache:
        ours = {
            "npm_config_cache": cache,
            "npm_config_registry": f"{index}/",
            "npm_config_userconfig": os.devnull,
            "npm_config_ignore_scripts": "true",
            "npm_config_update_notifier": "false",
            "NODE_OPTIONS": "--max-old-space-size=700",
        }
        if trusted := os.environ.get("SSL_CERT_FILE"):
            ours["NODE_EXTRA_CA_CERTS"] = trusted
        command = ["npm", "ci", "--omit=dev", "--no-audit", "--no-fund", "--no-bin-links"]
        done = subprocess.run(command, env=os.environ | ours, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        sys.exit(f"error: {done.stderr}")
    Path("packages").mkdir()
    shutil.move("node_modules", "packages/node_modules")


if __name__ == "__main__":
    main(sys.argv[1])
