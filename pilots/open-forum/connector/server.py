"""AIPC reference adapter for a fictional self-hosted forum."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from aipc_core.adapters import demo_engine, run, server_for


if __name__ == "__main__":
    engine = demo_engine(Path(__file__).resolve().parent)
    run(engine, server_for(engine))
