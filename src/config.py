"""Load environment and YAML settings, then resolve project, FFmpeg, and output paths."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True, slots=True)
class Settings:
    project_root: Path = PROJECT_ROOT
    ffmpeg_path: Path = PROJECT_ROOT / "ffmpeg.exe"
    pipeline_config: Path = PROJECT_ROOT / "config" / "pipeline.yaml"
    output_root: Path = PROJECT_ROOT / "output"
    camera_fixture: Path = PROJECT_ROOT / "fixtures" / "cameras.json"
    recording_fixture: Path = PROJECT_ROOT / "fixtures" / "recordings.json"
    public_base_url: str = "http://127.0.0.1:8000"

    @classmethod
    def from_environment(cls) -> "Settings":
        root = Path(os.getenv("LUMASTREAM_PROJECT_ROOT", str(PROJECT_ROOT))).resolve()
        return cls(
            project_root=root,
            ffmpeg_path=Path(os.getenv("LUMASTREAM_FFMPEG_PATH", str(root / "ffmpeg.exe"))).resolve(),
            pipeline_config=Path(os.getenv("LUMASTREAM_PIPELINE_CONFIG", str(root / "config" / "pipeline.yaml"))).resolve(),
            output_root=Path(os.getenv("LUMASTREAM_OUTPUT_ROOT", str(root / "output"))).resolve(),
            camera_fixture=Path(os.getenv("LUMASTREAM_CAMERA_FIXTURE", str(root / "fixtures" / "cameras.json"))).resolve(),
            recording_fixture=Path(os.getenv("LUMASTREAM_RECORDING_FIXTURE", str(root / "fixtures" / "recordings.json"))).resolve(),
            public_base_url=os.getenv("LUMASTREAM_PUBLIC_BASE_URL", "http://127.0.0.1:8000").rstrip("/"),
        )

