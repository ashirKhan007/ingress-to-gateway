"""Checks that gates/new/converted.yaml holds what the converter writes (stdin). The converter shuffles its objects."""
import sys
from pathlib import Path

import yaml

fresh, kept = (sorted(map(str, yaml.safe_load_all(text))) for text in (sys.stdin.read(), Path("gates/new/converted.yaml").read_text()))
sys.exit(None if fresh == kept else "gates/new/converted.yaml is not what the converter writes")
