from __future__ import annotations

import threading
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from config import Settings
from worker import FfmpegWorker, MediaProcessingError, PipelineConfig, PipelineConfigError


class FakeProcess:
    def __init__(self, returncode=None):
        self.returncode = returncode
        self.signals = []

    def poll(self):
        return self.returncode

    def send_signal(self, sig):
        self.signals.append(sig)
        self.returncode = 0

    def terminate(self):
        self.returncode = 0

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.returncode = -9


def test_pipeline_config_loads_and_builds_srt_abr_command(settings):
    config = PipelineConfig.load(settings.pipeline_config)
    worker = FfmpegWorker(settings.ffmpeg_path, settings.pipeline_config, settings.output_root / "logs")
    output = settings.output_root / "hls" / "id"
    command = worker.build_command("srt://127.0.0.1:9000?mode=listener", output, config)
    assert command[0] == str(settings.ffmpeg_path)
    assert command[command.index("-i") + 1].startswith("srt://")
    assert command[command.index("-var_stream_map") + 1] == "v:0,a:0,name:1080p v:1,a:1,name:720p v:2,a:2,name:480p"
    assert command.count("0:a:0") == 3
    assert "-an" not in command
    assert command.count("copy") == 3
    assert command[command.index("-master_pl_name") + 1] == "master.m3u8"
    assert command[-1].endswith("%v/index.m3u8")
    filter_graph = command[command.index("-filter_complex") + 1]
    assert "scale=1920:-2" in filter_graph
    assert "scale=1280:-2" in filter_graph
    assert "scale=854:-2" in filter_graph


def test_pipeline_config_rejects_invalid_or_unknown_setting(settings):
    settings.pipeline_config.write_text("shell_command: unsafe\n", encoding="utf-8")
    with pytest.raises(PipelineConfigError):
        PipelineConfig.load(settings.pipeline_config)
    settings.pipeline_config.write_text("segment_seconds: 0\n", encoding="utf-8")
    with pytest.raises(PipelineConfigError, match="segment_seconds"):
        PipelineConfig.load(settings.pipeline_config)


def test_worker_starts_long_running_ffmpeg_without_shell(settings, monkeypatch, tmp_path):
    captured = {}
    fake = FakeProcess()
    def popen(command, **kwargs):
        captured.update(command=command, kwargs=kwargs)
        return fake
    monkeypatch.setattr("worker.subprocess.Popen", popen)
    worker = FfmpegWorker(settings.ffmpeg_path, settings.pipeline_config, tmp_path / "logs")
    session = worker.start_stream("srt://127.0.0.1:9000?mode=listener", tmp_path / "hls" / "one", "one")
    assert captured["kwargs"]["shell"] is False
    assert captured["kwargs"]["stdin"] is not None
    assert session.master_playlist.name == "master.m3u8"
    assert session.poll() is None
    session.stop()
    assert session.poll() == 0


def test_worker_failure_start_is_logged(settings, monkeypatch, tmp_path):
    def broken(*args, **kwargs):
        raise OSError("private detail")
    monkeypatch.setattr("worker.subprocess.Popen", broken)
    worker = FfmpegWorker(settings.ffmpeg_path, settings.pipeline_config, tmp_path / "logs")
    with pytest.raises(MediaProcessingError, match="could not be started"):
        worker.start_stream("srt://127.0.0.1:9000?mode=listener", tmp_path / "hls" / "one", "one")
    assert "private detail" not in (tmp_path / "logs" / "one.log").read_text(encoding="utf-8")


def test_real_ffmpeg_command_builds(settings):
    config = PipelineConfig.load(settings.pipeline_config)
    worker = FfmpegWorker(settings.ffmpeg_path, settings.pipeline_config, settings.output_root / "logs")
    command = worker.build_command("srt://127.0.0.1:9000?mode=listener", settings.output_root / "hls" / "id", config)
    assert "-filter_complex" in command
    assert "-c" not in command




