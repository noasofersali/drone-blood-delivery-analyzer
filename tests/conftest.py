"""Shared test setup: the project folder on the import path, and the paths to the example files."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

EXAMPLES = ROOT / "example_data"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
