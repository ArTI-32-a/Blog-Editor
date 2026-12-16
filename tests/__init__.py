"""Run the same top-level module imports as python src/app.py."""
from pathlib import Path
import sys

src = str(Path(__file__).resolve().parents[1] / 'src')
if src not in sys.path:
    sys.path.insert(0, src)
