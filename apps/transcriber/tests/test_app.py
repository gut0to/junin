from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from junin_transcriber import app as mod

TOKEN = "token-de-servico-ficticio-123456"


class FakeEngine:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.paths: list[str] = []

    def transcribe(self, path: str) -> str:
        self.paths.append(path)
        if self.fail:
            raise RuntimeError("boom")
        return "Cadê o pagamento da parcela A?"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("WA_SERVICE_TOKEN", TOKEN)
    return TestClient(mod.app)


def post(client: TestClient, data: bytes = b"OggS" + b"\0" * 64, token: str | None = TOKEN, mime: str = "audio/ogg"):  # type: ignore[no-untyped-def]
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.post("/transcribe", files={"file": ("a.ogg", data, mime)}, headers=headers)


def test_transcribes_with_valid_token(client: TestClient) -> None:
    engine = FakeEngine()
    mod.app.dependency_overrides[mod.get_engine] = lambda: engine
    try:
        r = post(client)
    finally:
        mod.app.dependency_overrides.clear()
    assert r.status_code == 200 and r.json() == {"text": "Cadê o pagamento da parcela A?"}
    import os

    assert engine.paths and not os.path.exists(engine.paths[0])  # temp file removed


def test_rejects_missing_or_wrong_token(client: TestClient) -> None:
    assert post(client, token=None).status_code == 401
    assert post(client, token="errado").status_code == 401


def test_unconfigured_token_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WA_SERVICE_TOKEN", "")
    assert post(TestClient(mod.app)).status_code == 503


def test_limits_and_types(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    mod.app.dependency_overrides[mod.get_engine] = FakeEngine
    monkeypatch.setattr(mod, "MAX_BYTES", 10)
    try:
        assert post(client, data=b"x" * 11).status_code == 413
        assert post(client, mime="text/plain").status_code == 415
        assert post(client, data=b"").status_code == 422
    finally:
        mod.app.dependency_overrides.clear()


def test_engine_failure_returns_code_only(client: TestClient) -> None:
    mod.app.dependency_overrides[mod.get_engine] = lambda: FakeEngine(fail=True)
    try:
        r = post(client)
    finally:
        mod.app.dependency_overrides.clear()
    assert r.status_code == 500 and r.json() == {"detail": "transcription_failed"}


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
