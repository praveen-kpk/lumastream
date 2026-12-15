"""Provide in-memory stream state and a fixture-backed camera and recording catalog."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

from schemas import CameraResponse, RecordingIntervalResponse, StreamResponse


class MockCameraCatalog:
    """Read-only camera and recording fixtures; replaceable by a production adapter."""

    def __init__(self, cameras_path: Path, recordings_path: Path):
        self._cameras = {
            item["camera_id"]: CameraResponse.model_validate(item)
            for item in json.loads(cameras_path.read_text(encoding="utf-8"))
        }
        self._recordings = json.loads(recordings_path.read_text(encoding="utf-8"))

    def list_cameras(self) -> list[CameraResponse]:
        return list(self._cameras.values())

    def get_camera(self, camera_id: str) -> CameraResponse | None:
        return self._cameras.get(camera_id)

    def list_intervals(self, camera_id: str, start: datetime, end: datetime) -> list[RecordingIntervalResponse] | None:
        if camera_id not in self._cameras:
            return None
        intervals = []
        for raw in self._recordings.get(camera_id, []):
            item = RecordingIntervalResponse.model_validate(raw)
            if item.end > start and item.start < end:
                intervals.append(item)
        return intervals

    def playback_at(self, camera_id: str, at: datetime) -> str | None:
        if camera_id not in self._cameras:
            return None
        for raw in self._recordings.get(camera_id, []):
            item = RecordingIntervalResponse.model_validate(raw)
            if item.start <= at < item.end and item.kind == "recording":
                return f"mock://recordings/{camera_id}/{item.start.isoformat()}"
        return ""


class InMemoryStreamRepository:
    def __init__(self) -> None:
        self._items: dict[str, StreamResponse] = {}
        self._lock = RLock()

    def add(self, stream: StreamResponse) -> None:
        with self._lock:
            if stream.stream_id in self._items:
                raise ValueError("Stream ID already exists")
            self._items[stream.stream_id] = stream

    def get(self, stream_id: str) -> StreamResponse | None:
        with self._lock:
            item = self._items.get(stream_id)
            return item.model_copy(deep=True) if item else None

    def update(self, stream: StreamResponse) -> None:
        with self._lock:
            if stream.stream_id not in self._items:
                raise KeyError(stream.stream_id)
            self._items[stream.stream_id] = stream.model_copy(deep=True)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
