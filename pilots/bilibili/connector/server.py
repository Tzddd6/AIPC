"""Entry point for the local Bilibili simulation connector."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from aipc_core.adapters import run
from pilots.bilibili.connector.legacy import (
    DEMO_REPLY, DEMO_TARGET, OPEN_CHANNELS, PROFILE, PUBLISH_LIMITS, ContentState, Count, DeliveryChannel,
    GrantState, ViewerPreference,
    aipc_preview_delivery, aipc_preview_publish, aipc_read_target, aipc_status, create_server,
    get_bilibili_pilot_status, preview_bilibili_demo_delivery, preview_bilibili_demo_publish,
    read_bilibili_demo_submission,
)
from pilots.bilibili.connector.sources import SimulationBilibiliSource


if __name__ == "__main__":
    engine = SimulationBilibiliSource(Path(__file__).resolve().parent).engine()
    run(engine, create_server(engine))
