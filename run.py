#!/usr/bin/env python3
"""Удобный запуск без установки: python3 run.py [--once|--simulate red|...]."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vitals.__main__ import main  # noqa: E402

if __name__ == "__main__":
    main()
