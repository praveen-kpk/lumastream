from __future__ import annotations

from urllib.parse import urlsplit
import time


def test_health_and_camera_list(api_client):
    assert api_client.get("/health").json() == {"status": "ok"}
    response = api_client.get("/api/v1/cameras")
    assert response.status_code == 200
    assert [camera["camera_id"] for camera in response.json()] == ["front-door", "loading-dock", "lobby"]
    assert response.json()[1]["status"] == "offline"


def test_get_camera_and_unknown_camera(api_client):
    assert api_client.get("/api/v1/cameras/front-door").json()["name"] == "Front Door"
    missing = api_client.get("/api/v1/cameras/missing")
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "camera_not_found"


def test_recording_list_and_playback_gaps(api_client):
    response = api_client.get("/api/v1/cameras/front-door/recordings", params={"from":"2026-12-01T10:00:00Z","to":"2026-12-01T11:00:00Z"})
    assert response.status_code == 200
    assert [x["kind"] for x in response.json()["intervals"]] == ["recording", "gap", "recording"]
    assert api_client.get("/api/v1/cameras/front-door/recordings", params={"from":"2026-12-01T11:00:00Z","to":"2026-12-01T10:00:00Z"}).status_code == 422
    assert api_client.get("/api/v1/cameras/front-door/playback", params={"at":"2026-12-01T10:10:00Z"}).status_code == 200
    gap = api_client.get("/api/v1/cameras/front-door/playback", params={"at":"2026-12-01T10:31:00Z"})
    assert gap.status_code == 404 and gap.json()["detail"]["code"] == "recording_unavailable"


def test_start_stream_returns_http_url_and_local_playlist(api_client):
    input_url = "srt://127.0.0.1:9000?mode=listener&latency=120000"
    started = api_client.post("/api/v1/streams", json={"input_url": input_url})
    assert started.status_code == 202
    stream_id = started.json()["stream_id"]
    state = wait_for_state(api_client, stream_id, "ready")
    assert state["input_url"] == input_url
    assert state["output_url"] == f"http://127.0.0.1:8000/media/{stream_id}/master.m3u8"
    assert state["local_output_path"].endswith(f"{stream_id}\\master.m3u8") or state["local_output_path"].endswith(f"{stream_id}/master.m3u8")
    assert api_client.worker.calls[0][0] == input_url
    playback = api_client.get(f"/api/v1/streams/{stream_id}/playback")
    assert playback.status_code == 200
    media_path = urlsplit(playback.json()["output_url"]).path
    assert api_client.get(media_path).text.startswith("#EXTM3U")
    stop = api_client.post(f"/api/v1/streams/{stream_id}/stop")
    assert stop.status_code == 200 and stop.json()["status"] == "stopped"


def test_input_url_requires_srt_listener(api_client):
    assert api_client.post("/api/v1/streams", json={}).status_code == 422
    assert api_client.post("/api/v1/streams", json={"input_url":"file:///secret.ts"}).status_code == 422
    assert api_client.post("/api/v1/streams", json={"input_url":"srt://127.0.0.1:9000?mode=caller"}).status_code == 422
    assert api_client.post("/api/v1/streams", json={"input_url":"srt://127.0.0.1:9000?mode=listener&passphrase=secret"}).status_code == 422


def test_worker_start_error_is_stable(settings):
    from fastapi.testclient import TestClient
    from fakes import FakeWorker
    from main import create_app
    from repositories import InMemoryStreamRepository, MockCameraCatalog
    from service import StreamService
    worker = FakeWorker(should_fail=True)
    service = StreamService(settings, InMemoryStreamRepository(), worker)
    catalog = MockCameraCatalog(settings.camera_fixture, settings.recording_fixture)
    with TestClient(create_app(settings, catalog, service)) as client:
        started = client.post("/api/v1/streams", json={"input_url":"srt://127.0.0.1:9000?mode=listener"})
        assert started.json()["status"] == "failed"
        assert "private FFmpeg" not in started.json()["error"]
        assert client.get(f"/api/v1/streams/{started.json()['stream_id']}/playback").status_code == 409


def test_unknown_stream_returns_404(api_client):
    response = api_client.get("/api/v1/streams/not-a-stream")
    assert response.status_code == 404

def wait_for_state(client, stream_id, state, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/streams/{stream_id}")
        if response.json()["status"] == state:
            return response.json()
        time.sleep(0.02)
    raise AssertionError(f"stream did not reach {state}: {response.json()}")


