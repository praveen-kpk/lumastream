"""Define the FastAPI application and its health, stream, camera, recording, and media routes."""

from __future__ import annotations

from datetime import datetime
from fastapi import FastAPI, HTTPException, Query, status
from fastapi.staticfiles import StaticFiles

from config import Settings
from ports import CameraCatalog
from repositories import InMemoryStreamRepository, MockCameraCatalog
from schemas import (
    CameraResponse,
    PlaybackResponse,
    RecordingListResponse,
    StreamCreateRequest,
    StreamResponse,
)
from service import StreamService
from worker import FfmpegWorker


def create_app(
    settings: Settings | None = None,
    camera_catalog: CameraCatalog | None = None,
    stream_service: StreamService | None = None,
) -> FastAPI:
    settings = settings or Settings.from_environment()
    settings.output_root.mkdir(parents=True, exist_ok=True)
    (settings.output_root / "hls").mkdir(parents=True, exist_ok=True)
    (settings.output_root / "logs").mkdir(parents=True, exist_ok=True)
    camera_catalog = camera_catalog or MockCameraCatalog(settings.camera_fixture, settings.recording_fixture)
    if stream_service is None:
        repository = InMemoryStreamRepository()
        worker = FfmpegWorker(settings.ffmpeg_path, settings.pipeline_config, settings.output_root / "logs")
        stream_service = StreamService(settings, repository, worker)

    app = FastAPI(
        title="LumaStream Video Streaming API",
        version="0.1.0",
        description="Local API and FFmpeg HLS prototype. Camera and recording data are mocked.",
    )
    app.state.settings = settings
    app.state.camera_catalog = camera_catalog
    app.state.stream_service = stream_service
    app.mount("/media", StaticFiles(directory=settings.output_root / "hls"), name="media")

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/cameras", response_model=list[CameraResponse], tags=["cameras"])
    def list_cameras() -> list[CameraResponse]:
        return camera_catalog.list_cameras()

    @app.get("/api/v1/cameras/{camera_id}", response_model=CameraResponse, tags=["cameras"])
    def get_camera(camera_id: str) -> CameraResponse:
        camera = camera_catalog.get_camera(camera_id)
        if camera is None:
            raise HTTPException(status_code=404, detail={"code": "camera_not_found", "message": "Camera was not found."})
        return camera

    @app.get("/api/v1/cameras/{camera_id}/recordings", response_model=RecordingListResponse, tags=["recordings"])
    def list_recordings(
        camera_id: str,
        start: datetime = Query(alias="from"),
        end: datetime = Query(alias="to"),
    ) -> RecordingListResponse:
        if start.tzinfo is None or end.tzinfo is None:
            raise HTTPException(status_code=422, detail={"code": "timezone_required", "message": "Use ISO-8601 timestamps with a timezone."})
        if start >= end:
            raise HTTPException(status_code=422, detail={"code": "invalid_time_range", "message": "'from' must be earlier than 'to'."})
        intervals = camera_catalog.list_intervals(camera_id, start, end)
        if intervals is None:
            raise HTTPException(status_code=404, detail={"code": "camera_not_found", "message": "Camera was not found."})
        return RecordingListResponse(camera_id=camera_id, intervals=intervals)

    @app.get("/api/v1/cameras/{camera_id}/playback", tags=["recordings"])
    def camera_playback(camera_id: str, at: datetime) -> dict[str, str]:
        if at.tzinfo is None:
            raise HTTPException(status_code=422, detail={"code": "timezone_required", "message": "Use an ISO-8601 timestamp with a timezone."})
        reference = camera_catalog.playback_at(camera_id, at)
        if reference is None:
            raise HTTPException(status_code=404, detail={"code": "camera_not_found", "message": "Camera was not found."})
        if not reference:
            raise HTTPException(status_code=404, detail={"code": "recording_unavailable", "message": "No recording exists at the requested time; the time may be outside retention or inside a gap."})
        return {"camera_id": camera_id, "at": at.isoformat(), "playback_reference": reference}

    @app.post(
        "/api/v1/streams",
        response_model=StreamResponse,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["streams"],
    )
    def start_stream(request: StreamCreateRequest) -> StreamResponse:
        return stream_service.start(request.input_url)
    @app.get("/api/v1/streams/{stream_id}", response_model=StreamResponse, tags=["streams"])
    def get_stream(stream_id: str) -> StreamResponse:
        stream = stream_service.get(stream_id)
        if stream is None:
            raise HTTPException(status_code=404, detail={"code": "stream_not_found", "message": "Stream was not found."})
        return stream

    @app.post("/api/v1/streams/{stream_id}/stop", response_model=StreamResponse, tags=["streams"])
    def stop_stream(stream_id: str) -> StreamResponse:
        stream = stream_service.stop(stream_id)
        if stream is None:
            raise HTTPException(status_code=404, detail={"code": "stream_not_found", "message": "Stream was not found."})
        return stream
    @app.get("/api/v1/streams/{stream_id}/playback", response_model=PlaybackResponse, tags=["streams"])
    def get_stream_playback(stream_id: str) -> PlaybackResponse:
        stream = stream_service.get(stream_id)
        if stream is None:
            raise HTTPException(status_code=404, detail={"code": "stream_not_found", "message": "Stream was not found."})
        if stream.status == "failed":
            raise HTTPException(status_code=409, detail={"code": "stream_failed", "message": stream.error})
        if stream.status not in {"ready", "stopped"}:
            raise HTTPException(status_code=409, detail={"code": "stream_not_ready", "message": "Playback is available after the first HLS playlist is created."})
        playback = stream_service.playback(stream_id)
        if playback is None:
            raise HTTPException(status_code=409, detail={"code": "playlist_unavailable", "message": "The HLS playlist is not available."})
        return playback

    return app


app = create_app()




