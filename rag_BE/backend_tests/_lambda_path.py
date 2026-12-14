"""Lets the local tools import the Lambda modules (ingest_core, retrieval, pipeline) from ../backend_lambda."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend_lambda"))
