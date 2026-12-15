from __future__ import annotations

from pathlib import Path


class FakeSession:
    def __init__(self, master_playlist: Path):
        self.master_playlist = master_playlist
        self.stopped = False

    def poll(self):
        return 0 if self.stopped else None

    def stop(self):
        self.stopped = True
        for path in self.master_playlist.parent.glob("*/index.m3u8"):
            path.write_text("#EXTM3U\n#EXT-X-ENDLIST\n", encoding="utf-8")


class FakeWorker:
    def __init__(self, should_fail: bool = False):
        self.should_fail = should_fail
        self.calls: list[tuple[str, Path, str]] = []
        self.sessions: list[FakeSession] = []

    def start_stream(self, input_url: str, output_dir: Path, stream_id: str):
        self.calls.append((input_url, output_dir, stream_id))
        if self.should_fail:
            raise RuntimeError("private FFmpeg command detail")
        output_dir.mkdir(parents=True, exist_ok=False)
        for rendition in ("1080p", "720p", "480p"):
            folder = output_dir / rendition
            folder.mkdir()
            (folder / "index.m3u8").write_text("#EXTM3U\n#EXTINF:2.0,\nsegment_000.ts\n", encoding="utf-8")
        playlist = output_dir / "master.m3u8"
        playlist.write_text("#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=4000000\n1080p/index.m3u8\n", encoding="utf-8")
        session = FakeSession(playlist)
        self.sessions.append(session)
        return session

