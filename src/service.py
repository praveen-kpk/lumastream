"""Coordinate stream creation, worker lifecycle, status updates, playback, and shutdown."""

from __future__ import annotations

import threading
import time
from uuid import uuid4

from config import Settings
from ports import MediaSession, MediaWorker, StreamRepository
from repositories import utc_now
from schemas import PlaybackResponse, StreamResponse


class StreamService:
    def __init__(self, settings: Settings, repository: StreamRepository, worker: MediaWorker):
        self.settings = settings
        self.repository = repository
        self.worker = worker
        self._sessions: dict[str, MediaSession] = {}
        self._lock = threading.RLock()

    def start(self, input_url: str) -> StreamResponse:
        stream_id = str(uuid4())
        output_dir = self.settings.output_root / "hls" / stream_id
        playlist = output_dir / "master.m3u8"
        stream = StreamResponse(
            stream_id=stream_id, status="processing", input_url=input_url, created_at=utc_now(),
            output_url=f"{self.settings.public_base_url}/media/{stream_id}/master.m3u8",
            local_output_path=str(playlist),
        )
        self.repository.add(stream)
        try:
            session = self.worker.start_stream(input_url, output_dir, stream_id)
        except Exception:
            stream.status = "failed"
            stream.error = "Media processing failed to start. Check the worker log."
            self.repository.update(stream)
            return stream
        with self._lock:
            self._sessions[stream_id] = session
        threading.Thread(target=self._monitor, args=(stream_id, session), daemon=True).start()
        return stream

    def _monitor(self, stream_id: str, session: MediaSession) -> None:
        while True:
            stream = self.repository.get(stream_id)
            if stream is None or stream.status in {"failed", "stopped"}:
                return
            if session.master_playlist.is_file() and stream.status == "processing":
                stream.status = "ready"
                self.repository.update(stream)
            code = session.poll()
            if code is not None:
                if stream.status not in {"stopped", "failed"}:
                    stream.status = "failed" if code != 0 else "stopped"
                    if code != 0:
                        stream.error = "Media processing stopped unexpectedly. Check the worker log."
                    self.repository.update(stream)
                return
            time.sleep(0.2)

    def stop(self, stream_id: str) -> StreamResponse | None:
        stream = self.repository.get(stream_id)
        if stream is None:
            return None
        with self._lock:
            session = self._sessions.get(stream_id)
        if session is not None:
            try:
                session.stop()
            except Exception:
                stream.status = "failed"
                stream.error = "Media processing could not be stopped cleanly."
                self.repository.update(stream)
                return stream
        if stream.status not in {"failed", "stopped"}:
            stream.status = "stopped"
            self.repository.update(stream)
        return stream

    def get(self, stream_id: str) -> StreamResponse | None:
        return self.repository.get(stream_id)

    def playback(self, stream_id: str) -> PlaybackResponse | None:
        stream = self.repository.get(stream_id)
        if stream is None or stream.status not in {"ready", "stopped"}:
            return None
        if not (self.settings.output_root / "hls" / stream_id / "master.m3u8").is_file():
            return None
        return PlaybackResponse(stream_id=stream_id, status=stream.status, output_url=stream.output_url,
                               local_output_path=stream.local_output_path)







