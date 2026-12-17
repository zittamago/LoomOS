#!/usr/bin/env python3
"""Tier3c holdout runner: Tier3 wiring, Tier3c definitions."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import tier3c_holdout
import run_tier3

if __name__ == "__main__":
    raise SystemExit(run_tier3.main(tier3c_holdout))
