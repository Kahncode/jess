"""The generated design files stay in step with `web/design/`, and its colors stay readable."""

import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "design_system.py"
sys.path.insert(0, str(SCRIPT.parent))

from design_system import contrast, contrast_failures


def test_generated_files_are_current() -> None:
    result = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


def test_contrast_matches_wcag_extremes() -> None:
    assert round(contrast("#000000", "#ffffff"), 2) == 21
    assert contrast("#9c5a3c", "#9c5a3c") == 1


def test_a_low_contrast_pair_is_reported_for_its_theme_only() -> None:
    tokens = {
        "color": {"a": {"light": "#000000", "dark": "#777777"}, "b": {"light": "#ffffff", "dark": "#888888"}},
        "contrast": [{"what": "Text", "front": "a", "back": "b", "min": 4.5}],
    }
    failures = contrast_failures(tokens)
    assert len(failures) == 1
    assert failures[0].startswith("Text (dark)")
