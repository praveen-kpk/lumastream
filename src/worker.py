"""Build and manage FFmpeg processes that receive SRT streams and produce local HLS output."""

from __future__ import annotations

import re
import signal
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import yaml


class PipelineConfigError(ValueError):
    pass


class MediaProcessingError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Rendition:
    name: str
    width: int
    bitrate: str


@dataclass(frozen=True, slots=True)
class PipelineConfig:
    video_codec: str = "libx264"
    preset: str = "ultrafast"
    pixel_format: str = "yuv420p"
    segment_seconds: int = 2
    playlist_type: str = "event"
    srt_latency_us: int = 120000
    renditions: tuple[Rendition, ...] = (
        Rendition("1080p", 1920, "4000k"), Rendition("720p", 1280, "2500k"), Rendition("480p", 854, "1200k")
    )

    @classmethod
    def load(cls, path: Path) -> "PipelineConfig":
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}
        except (OSError, yaml.YAMLError) as exc:
            raise PipelineConfigError("Pipeline configuration could not be read") from exc
        allowed = {"video_codec", "preset", "pixel_format", "segment_seconds", "playlist_type", "srt_latency_us", "renditions"}
        if not isinstance(raw, dict) or set(raw) - allowed:
            raise PipelineConfigError("Pipeline configuration has an invalid shape or unknown settings")
        try:
            renditions = tuple(Rendition(**item) for item in raw.pop("renditions", [{"name":"1080p","width":1920,"bitrate":"4000k"},{"name":"720p","width":1280,"bitrate":"2500k"},{"name":"480p","width":854,"bitrate":"1200k"}]))
            config = cls(**raw, renditions=renditions)
        except (TypeError, ValueError) as exc:
            raise PipelineConfigError("Pipeline configuration contains invalid fields") from exc
        if config.video_codec != "libx264" or not re.fullmatch(r"[A-Za-z0-9_-]+", config.preset) or config.pixel_format != "yuv420p":
            raise PipelineConfigError("Unsupported video encoding setting")
        if type(config.segment_seconds) is not int or not 1 <= config.segment_seconds <= 10:
            raise PipelineConfigError("segment_seconds must be an integer between 1 and 10")
        if config.playlist_type != "event":
            raise PipelineConfigError("playlist_type must be event for retained session playback")
        if type(config.srt_latency_us) is not int or not 20000 <= config.srt_latency_us <= 2000000:
            raise PipelineConfigError("srt_latency_us must be between 20000 and 2000000")
        if not 1 <= len(config.renditions) <= 5:
            raise PipelineConfigError("renditions must contain between 1 and 5 entries")
        for item in config.renditions:
            if not re.fullmatch(r"[a-zA-Z0-9_-]+", item.name) or type(item.width) is not int or not 160 <= item.width <= 3840 or not re.fullmatch(r"[1-9][0-9]{2,4}k", item.bitrate):
                raise PipelineConfigError("Invalid rendition configuration")
        return config


class FfmpegSession:
    def __init__(self, process: subprocess.Popen, master_playlist: Path, log_path: Path, log_file, input_url: str):
        self.process = process
        self.master_playlist = master_playlist
        self._log_path = log_path
        self._log_file = log_file
        self._input_url = input_url
        self._lock = threading.Lock()

    def poll(self) -> int | None:
        code = self.process.poll()
        if code is not None:
            self._finalize_log()
        return code

    def _finalize_log(self) -> None:
        with self._lock:
            if self._log_file.closed:
                return
            self._log_file.flush()
            self._log_file.close()
            try:
                text = self._log_path.read_text(encoding="utf-8", errors="replace")
                self._log_path.write_text(text.replace(self._input_url, "<SRT input URL>"), encoding="utf-8")
            except OSError:
                pass

    def stop(self) -> None:
        if self.process.poll() is None:
            try:
                if hasattr(signal, "CTRL_BREAK_EVENT"):
                    self.process.send_signal(signal.CTRL_BREAK_EVENT)
                else:
                    self.process.terminate()
                self.process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                self.process.kill()
                self.process.wait(timeout=5)
        self._finalize_log()


class FfmpegWorker:
    def __init__(self, ffmpeg_path: Path, pipeline_config: Path, log_root: Path):
        self.ffmpeg_path = ffmpeg_path
        self.pipeline_config = pipeline_config
        self.log_root = log_root

    def build_command(self, input_url: str, output_dir: Path, config: PipelineConfig) -> list[str]:
        filters = []
        maps = []
        parts = urlsplit(input_url)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        query.setdefault("latency", str(config.srt_latency_us))
        ffmpeg_input = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
        args = [str(self.ffmpeg_path), "-hide_banner", "-nostdin", "-y", "-i", ffmpeg_input]
        branches = "".join(f"[v{i}]" for i in range(len(config.renditions)))
        filters.append(f"[0:v:0]split={len(config.renditions)}{branches}")
        for i, rendition in enumerate(config.renditions):
            # Rendition.width is the target width; derive height to preserve aspect ratio.
            filters.append(f"[v{i}]scale={rendition.width}:-2[out{i}]")
            maps.extend(["-map", f"[out{i}]"])
        for _ in config.renditions:
            maps.extend(["-map", "0:a:0"])
        args += ["-filter_complex", ";".join(filters)] + maps
        for i, rendition in enumerate(config.renditions):
            args += [f"-c:v:{i}", config.video_codec, f"-preset:v:{i}", config.preset,
                     f"-pix_fmt:v:{i}", config.pixel_format, f"-b:v:{i}", rendition.bitrate,
                     f"-g:v:{i}", str(30 * config.segment_seconds), f"-sc_threshold:v:{i}", "0"]
        for i, _ in enumerate(config.renditions):
            args += [f"-c:a:{i}", "copy"]
        args += ["-f", "hls", "-hls_time", str(config.segment_seconds), "-hls_list_size", "0",
                 "-hls_playlist_type", config.playlist_type, "-hls_flags", "independent_segments",
                 "-var_stream_map", " ".join(f"v:{i},a:{i},name:{r.name}" for i, r in enumerate(config.renditions)),
                 "-master_pl_name", "master.m3u8", "-hls_segment_filename", (output_dir / "%v" / "segment_%03d.ts").as_posix(),
                 (output_dir / "%v" / "index.m3u8").as_posix()]
        return args

    def start_stream(self, input_url: str, output_dir: Path, stream_id: str) -> FfmpegSession:
        self.log_root.mkdir(parents=True, exist_ok=True)
        if not self.ffmpeg_path.is_file():
            raise FileNotFoundError("FFmpeg executable was not found")
        config = PipelineConfig.load(self.pipeline_config)
        output_dir.mkdir(parents=True, exist_ok=False)
        log_path = self.log_root / f"{stream_id}.log"
        log_file = log_path.open("w", encoding="utf-8", errors="replace")
        try:
            process = subprocess.Popen(self.build_command(input_url, output_dir, config), stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=log_file, shell=False,
                                       creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        except OSError as exc:
            log_file.close()
            log_path.write_text("Unable to start FFmpeg.\n", encoding="utf-8")
            raise MediaProcessingError("FFmpeg could not be started") from exc
        return FfmpegSession(process, output_dir / "master.m3u8", log_path, log_file, input_url)



