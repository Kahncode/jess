"""Settings load from the YAML file CONFIG_YAML_PATH names: point it at the test config before pytest imports anything."""

import os
from pathlib import Path

os.environ.setdefault("CONFIG_YAML_PATH", str(Path(__file__).parent / "tests" / "config.yaml"))
