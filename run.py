#!/usr/bin/env python3
"""入口。python3 run.py tools|check|plan|3d|prompts|build|new ..."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sketch2room.cli import main
if __name__ == "__main__":
    raise SystemExit(main())
