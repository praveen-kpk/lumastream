"""Define API request and response models and validate stream and playback inputs."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


StreamStatus = Literal["processing", "ready", "failed", "stopped"]


class StreamCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input_url: str

    @field_validator("input_url")
    @classmethod
    def validate_srt_listener(cls, value: str) -> str:
        try:
            parsed = urlsplit(value)
            port = parsed.port
        except ValueError as exc:
            raise ValueError("input_url must be a valid SRT listener URL") from exc
        query = parse_qs(parsed.query, strict_parsing=False)
        if (parsed.scheme != "srt" or not parsed.hostname or not port or not 1 <= port <= 65535
                or query.get("mode", [None])[-1] != "listener"):
            raise ValueError("input_url must use srt://host:port?mode=listener")
        if set(query) - {"mode", "latency", "rcvlatency", "peerlatency"}:
            raise ValueError("input_url contains unsupported SRT options")
        return value


class StreamResponse(BaseModel):
    stream_id: str
    status: StreamStatus
    input_url: str
    created_at: datetime
    output_url: str
    local_output_path: str
    error: str | None = None


class PlaybackResponse(BaseModel):
    stream_id: str
    status: Literal["ready", "stopped"]
    output_url: str
    local_output_path: str


class CameraResponse(BaseModel):
    camera_id: str
    name: str
    status: Literal["online", "offline", "recovering"]
    transport: str
    site_id: str


class RecordingIntervalResponse(BaseModel):
    start: datetime
    end: datetime
    kind: Literal["recording", "gap"]


class RecordingListResponse(BaseModel):
    camera_id: str
    intervals: list[RecordingIntervalResponse] = Field(default_factory=list)
