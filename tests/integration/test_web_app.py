"""Integration tests for the FastAPI shell that replaced the Tauri host.

Everything here runs against a real app instance with a real (temporary)
database, so the boot sequence, the security middleware, the WebSocket
protocol carry and the media endpoint are all exercised end to end. The Swift
capture helper is the one thing stubbed out: it needs a microphone.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from stenopad.web import app as web_app
from stenopad.web import uploads
from stenopad.web.app import create_app

PORT = 8477
TOKEN = "test-token-abcdefghijklmnop"
BASE_URL = f"http://127.0.0.1:{PORT}"


class FakeHelper:
    """Stands in for the Swift process tap: records calls, emits no audio."""

    def __init__(self, sink: Any, binary: Path | None = None) -> None:
        self.sink = sink
        self.calls: list[tuple[str, Any]] = []

    async def start(self, output_path: Path, input_device_uid: str | None = None) -> None:
        self.calls.append(("start", (output_path, input_device_uid)))
        await self.sink("state", {"state": "recording"})

    async def pause(self) -> None:
        self.calls.append(("pause", None))

    async def resume(self) -> None:
        self.calls.append(("resume", None))

    async def stop(self) -> None:
        self.calls.append(("stop", None))

    async def shutdown(self) -> None:
        self.calls.append(("shutdown", None))


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("STENOPAD_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(web_app.audio_helper, "AudioHelper", FakeHelper)
    with TestClient(create_app(token=TOKEN, port=PORT), base_url=BASE_URL) as test_client:
        yield test_client


def ws_url(token: str = TOKEN) -> str:
    return f"/ws?t={token}"


# --------------------------------------------------------------- HTTP guards


def test_session_requires_a_token(client: TestClient) -> None:
    assert client.get("/api/session").status_code == 401
    assert client.get("/api/session?t=wrong").status_code == 401


def test_session_reports_the_storage_root(client: TestClient) -> None:
    body = client.get(f"/api/session?t={TOKEN}").json()
    assert body["ok"] is True
    assert body["storage"].endswith("data")


def test_foreign_host_header_is_refused(client: TestClient) -> None:
    # DNS rebinding: the attacker's name resolves to us, but still travels in
    # the Host header.
    response = client.get(f"/api/session?t={TOKEN}", headers={"Host": "evil.example"})
    assert response.status_code == 403


def test_foreign_origin_is_refused(client: TestClient) -> None:
    response = client.get(f"/api/session?t={TOKEN}", headers={"Origin": "http://evil.example"})
    assert response.status_code == 403


def test_responses_carry_the_hardening_headers(client: TestClient) -> None:
    response = client.get(f"/api/session?t={TOKEN}")
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-content-type-options"] == "nosniff"


# ---------------------------------------------------------------------- media


def test_media_serves_a_file_under_the_storage_root(client: TestClient, tmp_path: Path) -> None:
    recording = tmp_path / "data" / "audio" / "meeting.wav"
    recording.write_bytes(b"RIFFfake")
    response = client.get(f"/media?path={recording}&t={TOKEN}")
    assert response.status_code == 200
    assert response.content == b"RIFFfake"


def test_media_refuses_a_path_outside_the_storage_root(client: TestClient) -> None:
    assert client.get(f"/media?path=/etc/passwd&t={TOKEN}").status_code == 403


def test_media_404s_for_a_missing_recording(client: TestClient, tmp_path: Path) -> None:
    missing = tmp_path / "data" / "audio" / "nope.wav"
    assert client.get(f"/media?path={missing}&t={TOKEN}").status_code == 404


# ------------------------------------------------------------------ WebSocket


def test_websocket_rejects_a_bad_token(client: TestClient) -> None:
    with pytest.raises(Exception):
        with client.websocket_connect(ws_url("wrong")) as socket:
            socket.receive_text()


def test_websocket_carries_the_sidecar_protocol(client: TestClient) -> None:
    # A ping round-trip proves the whole chain: envelope parsing, the
    # discriminated union, the dispatcher and the per-connection writer.
    with client.websocket_connect(ws_url()) as socket:
        socket.send_text(json.dumps({"type": "ping", "job_id": "j1"}))
        reply = json.loads(socket.receive_text())
    assert reply == {"type": "pong", "job_id": "j1"}


def test_websocket_reports_an_unparseable_request(client: TestClient) -> None:
    with client.websocket_connect(ws_url()) as socket:
        socket.send_text(json.dumps({"type": "no_such_command", "job_id": "j2"}))
        reply = json.loads(socket.receive_text())
    assert reply["type"] == "error"
    assert reply["error_code"] == "VALIDATION_ERROR"
    assert reply["job_id"] == "j2"


def test_recording_start_picks_the_path_and_acks_it(client: TestClient) -> None:
    # The client names a meeting; the server decides where the WAV lands. That
    # is what keeps the traversal guard on /media meaningful. Helper events and
    # the ack race, so pick the ack out rather than assuming it arrives first.
    with client.websocket_connect(ws_url()) as socket:
        socket.send_text(
            json.dumps({"type": "recording_start", "job_id": "r1", "meeting_id": "standup"})
        )
        messages = [json.loads(socket.receive_text()) for _ in range(2)]
    ack = next(m for m in messages if m["type"] == "web_ack")
    assert ack["job_id"] == "r1"
    assert ack["result"]["path"].endswith("/audio/standup.wav")


def test_audio_events_reach_the_socket(client: TestClient) -> None:
    with client.websocket_connect(ws_url()) as socket:
        socket.send_text(json.dumps({"type": "recording_start", "job_id": "r1"}))
        messages = [json.loads(socket.receive_text()) for _ in range(2)]
    kinds = {m["type"] for m in messages}
    assert "web_ack" in kinds
    assert {"type": "audio_event", "event": "state", "data": {"state": "recording"}} in messages


def test_broadcast_relays_to_every_open_tab(client: TestClient) -> None:
    # This is what replaces two Tauri WebviewWindows sharing an event bus: the
    # recording popup emits, the main window hears it.
    with client.websocket_connect(ws_url()) as listener:
        with client.websocket_connect(ws_url()) as sender:
            sender.send_text(
                json.dumps(
                    {
                        "type": "broadcast",
                        "event": "overlay-finish-requested",
                        "payload": {"reason": "user"},
                    }
                )
            )
            sender.receive_text()  # the sender's own ack
        relayed = json.loads(listener.receive_text())
    assert relayed == {
        "type": "app_event",
        "event": "overlay-finish-requested",
        "payload": {"reason": "user"},
    }


# ------------------------------------------------------- browser capture path


def test_capture_mode_reports_native_when_the_helper_exists(client: TestClient) -> None:
    with client.websocket_connect(ws_url()) as socket:
        socket.send_text(json.dumps({"type": "capture_mode", "job_id": "c1"}))
        ack = json.loads(socket.receive_text())
    assert ack["result"]["mode"] == "native"
    assert ack["result"]["binary"].endswith("stenopad-audio-aarch64-apple-darwin")


def test_capture_mode_falls_back_to_the_browser(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_helper() -> Path:
        raise web_app.audio_helper.AudioHelperError("Native audio helper not found")

    monkeypatch.setattr(web_app.audio_helper, "resolve_binary", no_helper)
    with client.websocket_connect(ws_url()) as socket:
        socket.send_text(json.dumps({"type": "capture_mode", "job_id": "c2"}))
        ack = json.loads(socket.receive_text())
    assert ack["result"]["mode"] == "browser"
    assert "not found" in ack["result"]["reason"]


def test_upload_endpoints_require_a_token(client: TestClient) -> None:
    assert client.post("/api/upload/start", json={}).status_code == 401
    assert client.post("/api/upload/chunk?session=x", content=b"a").status_code == 401
    assert client.post("/api/upload/finish?session=x").status_code == 401


def test_upload_round_trip_emits_the_same_events_as_the_helper(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # The Record view must not care which recorder produced the file, so the
    # browser path has to end in the same state + complete events.
    async def fake_transcode(source: Path, destination: Path) -> None:
        _write_silence(destination)

    monkeypatch.setattr(uploads, "transcode_to_wav", fake_transcode)

    with client.websocket_connect(ws_url()) as socket:
        started = client.post(
            f"/api/upload/start?t={TOKEN}", json={"meeting_id": "browser-meeting"}
        ).json()
        session_id = started["session_id"]
        assert json.loads(socket.receive_text())["data"] == {"state": "recording"}

        for chunk in (b"aaa", b"bbb"):
            body = client.post(
                f"/api/upload/chunk?session={session_id}&t={TOKEN}", content=chunk
            ).json()
        assert body["bytes_received"] == 6

        finished = client.post(f"/api/upload/finish?session={session_id}&t={TOKEN}").json()
        events = [json.loads(socket.receive_text()) for _ in range(2)]

    assert finished["path"].endswith("/audio/browser-meeting.wav")
    assert finished["durationSec"] == pytest.approx(1.0)
    assert {"type": "audio_event", "event": "state", "data": {"state": "stopped"}} in events
    complete = next(e for e in events if e["event"] == "complete")
    assert complete["data"]["path"] == finished["path"]


def test_finishing_an_empty_upload_reports_an_error(client: TestClient) -> None:
    with client.websocket_connect(ws_url()) as socket:
        started = client.post(f"/api/upload/start?t={TOKEN}", json={"meeting_id": "empty"}).json()
        socket.receive_text()  # the recording state event
        response = client.post(f"/api/upload/finish?session={started['session_id']}&t={TOKEN}")
        error = json.loads(socket.receive_text())
    assert response.status_code == 400
    assert error["event"] == "error"
    assert error["data"]["code"] == "UPLOAD_FAILED"


def test_abort_discards_the_partial_recording(client: TestClient) -> None:
    started = client.post(f"/api/upload/start?t={TOKEN}", json={"meeting_id": "aborted"}).json()
    client.post(f"/api/upload/chunk?session={started['session_id']}&t={TOKEN}", content=b"x")
    assert client.post(f"/api/upload/abort?session={started['session_id']}&t={TOKEN}").json() == {
        "ok": True
    }
    # The finish that a retrying client might send must not resurrect it.
    assert (
        client.post(f"/api/upload/finish?session={started['session_id']}&t={TOKEN}").status_code
        == 400
    )


def _write_silence(path: Path) -> None:
    import wave

    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(16_000)
        handle.writeframes(b"\x00\x00\x00\x00" * 16_000)


def test_a_client_side_route_reload_serves_the_spa(client: TestClient) -> None:
    """Deep links must survive a reload.

    The Tauri build never round-tripped: the webview loaded index.html once and
    the router took over. A server has to serve the shell for a path it has no
    route for, or every bookmark and every refresh is a 404.
    """
    for path in ("/library", "/meetings/abc"):
        response = client.get(path, headers={"accept": "text/html"})
        assert response.status_code == 200, path
        assert "<script" in response.text


def test_a_missing_asset_is_not_the_spa(client: TestClient) -> None:
    """The fallback is for navigations only — a missing bundle that answers
    200 with HTML shows up as a syntax error somewhere far away."""
    assert client.get("/assets/does-not-exist.js").status_code == 404


def test_the_schema_and_docs_are_not_served(client: TestClient) -> None:
    """The route map is free reconnaissance: it names the upload endpoints and
    /media to any page that can reach us, even though each still needs a token.
    """
    for path in ("/openapi.json", "/docs", "/redoc"):
        assert client.get(path).status_code == 404, path
