from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from config import Settings
from fakes import FakeWorker
from main import create_app
from repositories import InMemoryStreamRepository, MockCameraCatalog
from service import StreamService


@pytest.fixture
def fixture_root(tmp_path: Path) -> Path:
    root = tmp_path / "lumastream"
    (root / "config").mkdir(parents=True)
    (root / "fixtures").mkdir()
    (root / "output").mkdir()
    (root / "ffmpeg.exe").write_bytes(b"fake-ffmpeg")
    source_root = Path(__file__).resolve().parents[1]
    shutil.copyfile(source_root / "config" / "pipeline.yaml", root / "config" / "pipeline.yaml")
    shutil.copyfile(source_root / "fixtures" / "cameras.json", root / "fixtures" / "cameras.json")
    shutil.copyfile(source_root / "fixtures" / "recordings.json", root / "fixtures" / "recordings.json")
    return root


@pytest.fixture
def settings(fixture_root: Path) -> Settings:
    return Settings(
        project_root=fixture_root,
        ffmpeg_path=fixture_root / "ffmpeg.exe",
        pipeline_config=fixture_root / "config" / "pipeline.yaml",
        output_root=fixture_root / "output",
        camera_fixture=fixture_root / "fixtures" / "cameras.json",
        recording_fixture=fixture_root / "fixtures" / "recordings.json",
        public_base_url="http://127.0.0.1:8000",
    )


@pytest.fixture
def api_client(settings: Settings):
    catalog = MockCameraCatalog(settings.camera_fixture, settings.recording_fixture)
    worker = FakeWorker()
    service = StreamService(settings, InMemoryStreamRepository(), worker)
    with TestClient(create_app(settings, catalog, service)) as client:
        client.worker = worker
        yield client


def wait_for_state(client, stream_id, state, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/streams/{stream_id}")
        if response.json()["status"] == state:
            return response.json()
        time.sleep(0.02)
    raise AssertionError(f"stream did not reach {state}")

