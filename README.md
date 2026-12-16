# LumaStream

> This repository contains the design document and sample input video. The application code and configuration will be added separately.

## License and commercial use

Copyright © 2026 Praveen Kumar Karadugattu. All rights reserved.

LumaStream-specific software and documentation in this repository are proprietary and are not offered under an open-source license. No license or permission is granted to use, copy, reproduce, modify, distribute, sublicense, or create derivative works from those materials. Commercial use is expressly prohibited. Access to this private repository, including access granted by invitation, does not grant any right to reuse or commercialize LumaStream materials. Any permitted use requires prior written authorization from the copyright holder. Third-party software and media remain subject to their respective rights and license terms.

A local Python API and FFmpeg worker prototype for receiving an SRT stream and producing adaptive HLS output. Camera and recording metadata are mocked from local JSON fixtures. The application does not launch an input sender or connect to physical cameras or cloud services.

## Requirements

- Windows PowerShell (commands below use PowerShell syntax)
- Python 3.11 or newer must already be installed and callable from PowerShell as `python` or `py`. Confirm with `python --version` or `py -3 --version` before continuing.
- A Windows FFmpeg build with SRT support (see below) and `input_video.mp4` in the project root

The application reads `config/pipeline.yaml` through Python and invokes FFmpeg with explicit command-line options. The sample video is used by a separate sender command below, not by the application.

## Download FFmpeg for Windows

Open the [FFmpeg download page](https://ffmpeg.org/download.html) and follow a Windows build link, such as [Gyan's Windows builds](https://www.gyan.dev/ffmpeg/builds/). Download the latest release essentials archive, extract it, and copy `bin/ffmpeg.exe` into the project root. The essentials build includes the SRT library required by the sender command. Check the executable and SRT support:

```powershell
.\ffmpeg.exe -version
.\ffmpeg.exe -protocols | Select-String srt
```

FFmpeg is third-party software. Review the license and build information included with the downloaded archive before redistributing that build.

## Setup

From the project root:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[test]"
.\ffmpeg.exe -version
```

If `python` is not available but `py` is, use `py -3 -m venv .venv` to create the environment, then continue with the commands above.

If PowerShell blocks virtual-environment activation, use the environment's Python directly instead:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
```

## Run the API

Start the API in a PowerShell terminal. The default playback base URL is loopback, which works when the browser runs on this same machine:

```powershell
$env:LUMASTREAM_PUBLIC_BASE_URL = "http://127.0.0.1:8000"
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir src --host 0.0.0.0 --port 8000
```

The server listens on port `8000`. Keep this terminal open. For playback from a different device on the same LAN, set `LUMASTREAM_PUBLIC_BASE_URL` to this machine's LAN address before starting Uvicorn, for example `http://192.168.1.25:8000`. The HTTP port must be reachable from that device.

Health check:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

## Start a local SRT-to-HLS stream

The API listens for SRT; a separate FFmpeg sender simulates the camera/site network. Use two more PowerShell terminals in the project root.

### 1. Ask the API to start its receiver

```powershell
$body = @{ input_url = "srt://127.0.0.1:9000?mode=listener" } | ConvertTo-Json -Compress
$stream = Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/streams" `
  -ContentType "application/json" `
  -Body $body
$stream | Format-List
$streamId = $stream.stream_id
```

The response includes `stream_id`, `status`, `output_url`, and `local_output_path`. The receiver process is now listening on local SRT port `9000`. The input URL must use `srt://...` and `mode=listener`.

### 2. Run the separate looped sender

In another PowerShell terminal, send the sample video to the listener. This command loops the input and copies the existing encoded stream without re-encoding:

```powershell
.\ffmpeg.exe -hide_banner -stream_loop -1 -re -i .\input_video.mp4 `
  -map 0:v:0 -map 0:a:0? -c copy -f mpegts `
  "srt://127.0.0.1:9000?mode=caller&latency=120000"
```

Leave the sender running. It is a standalone test procedure and is not started or managed by the Python application. For a sender on a different machine, create the stream with `srt://0.0.0.0:9000?mode=listener`, target the receiver machine's LAN IP in the sender URL, and allow inbound SRT traffic on UDP port `9000`. Set `LUMASTREAM_PUBLIC_BASE_URL` to the receiver machine's LAN IP before starting the API so the returned HLS URL is reachable from the viewer device.

### 3. Wait for HLS readiness and play

In the terminal that holds `$streamId`, poll the API until the status is `ready`:

```powershell
do {
  Start-Sleep -Seconds 1
  $state = Invoke-RestMethod "http://127.0.0.1:8000/api/v1/streams/$streamId"
  $state | Select-Object status, output_url, local_output_path
} while ($state.status -eq "processing")
```

Open the returned `output_url`, which points to the HLS master playlist. It is suitable for an HLS-capable browser player (for example, a page using hls.js); this prototype does not include a web player UI. HLS support varies by browser. The returned `local_output_path` points to the same master playlist on disk; it can be opened with a local HLS-capable player such as VLC.

The master playlist refers to variant playlists and segments served under `/media/<stream_id>/...`. The API returns metadata and URLs; it does not proxy the video bytes.

### 4. Stop the stream

Stop the FFmpeg receiver through the API:

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/streams/$streamId/stop"
```

Then press `Ctrl+C` in the sender terminal. Stopping the receiver finalizes the HLS session where FFmpeg can handle the stop signal cleanly. If no sender is started, the receiver remains in `processing` until it receives input or exits.

## API endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Health response |
| `POST` | `/api/v1/streams` | Start an FFmpeg receiver using an SRT listener URL |
| `GET` | `/api/v1/streams/{stream_id}` | Read stream state and output locations |
| `GET` | `/api/v1/streams/{stream_id}/playback` | Get playback URLs after HLS is ready |
| `POST` | `/api/v1/streams/{stream_id}/stop` | Stop the FFmpeg worker |
| `GET` | `/api/v1/cameras` | List mock cameras |
| `GET` | `/api/v1/cameras/{camera_id}` | Read one mock camera |
| `GET` | `/api/v1/cameras/{camera_id}/recordings?from=&to=` | List mock recording intervals and gaps |
| `GET` | `/api/v1/cameras/{camera_id}/playback?at=` | Return a mock playback reference |
| `GET` | `/media/{stream_id=/...` | Serve HLS playlists and segments |

Stream creation request example:

```json
{
  "input_url": "srt://127.0.0.1:9000?mode=listener"
}
```

`input_url` validation only permits an SRT URL in listener mode. FFmpeg's SRT latency comes from `config/pipeline.yaml` unless the URL supplies a latency option. To advertise a URL reachable by another device, set `LUMASTREAM_PUBLIC_BASE_URL` before launching the API.

## Configuration

`config/pipeline.yaml` controls:

- H.264 codec, preset, and pixel format
- HLS segment duration and event playlist behavior
- SRT latency (microseconds)
- Rendition names, widths, and target bitrates

The Python worker validates the configuration and builds the FFmpeg arguments. Change the rendition ladder to match the input and available CPU before using another video source.

Environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `LUMASTREAM_PROJECT_ROOT` | Project root | Override the root used to locate files |
| `LUMASTREAM_FFMPEG_PATH` | `<root>/ffmpeg.exe` | Select an FFmpeg executable |
| `LUMASTREAM_PIPELINE_CONFIG` | `<root>/config/pipeline.yaml` | Select the pipeline YAML |
| `LUMASTREAM_OUTPUT_ROOT` | `<root>/output` | Select the output directory |
| `LUMASTREAM_PUBLIC_BASE_URL` | `http://127.0.0.1:8000` | Base address included in playback URLs |

## Output folders

```text
output/
├── hls/
│   └── <stream_id>/
│       ├── master.m3u8
│       ├── 1080p/
│       │   ├── index.m3u8
│       │   └── segment_*.ts
│       ├── 720p/
│       └── 480p/
└── logs/
    └── <stream_id>.log
```

The event playlist keeps the stream's segments available for playback after it stops. Output is not automatically pruned, so remove old stream folders when they are no longer needed. Stream state is in memory and resets when the API process restarts; HLS output files remain on disk.

## Tests

Run the local suite:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Tests use mocked media workers and local fixtures for deterministic API, validation, lifecycle, and FFmpeg command-construction checks. They do not require a physical camera, external sender, network connection, cloud account, or secrets. The separate SRT sender procedure above is an optional manual end-to-end exercise.

## Scope and next steps

This prototype implements the API, FFmpeg receive/transcode/package worker, local HTTP media serving, and mock camera/recording metadata. Production follow-up could add RTSP camera adapters, managed SRT reconnect and outage backfill, persistent recording metadata, object storage, CDN delivery, stream monitoring, and a browser player UI. The architecture and production outage plan are documented separately and can be added to this repository later.


