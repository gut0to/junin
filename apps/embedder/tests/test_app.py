from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from junin_embedder import app as mod

TOKEN = "token-de-servico-ficticio-123456"


class FakeEngine:
    model_id = "modelo-ficticio"

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[list[str]] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        if self.fail:
            raise RuntimeError("boom")
        return [[float(len(t)), 1.0, 0.0] for t in texts]


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("WA_SERVICE_TOKEN", TOKEN)
    return TestClient(mod.app)


def post(client: TestClient, body: object, token: str | None = TOKEN):  # type: ignore[no-untyped-def]
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.post("/v1/embeddings", json=body, headers=headers)


def with_engine(engine: FakeEngine) -> None:
    mod.app.dependency_overrides[mod.get_engine] = lambda: engine


def test_embeds_openai_compatible(client: TestClient) -> None:
    with_engine(FakeEngine())
    try:
        r = post(client, {"input": ["pagar boleto", "reunião amanhã"]})
    finally:
        mod.app.dependency_overrides.clear()
    assert r.status_code == 200
    body = r.json()
    assert [d["index"] for d in body["data"]] == [0, 1]
    assert body["data"][0]["embedding"] == [12.0, 1.0, 0.0]
    assert body["model"] == "modelo-ficticio" and body["usage"]["prompt_tokens"] > 0


def test_rejects_missing_or_wrong_token(client: TestClient) -> None:
    assert post(client, {"input": ["x"]}, token=None).status_code == 401
    assert post(client, {"input": ["x"]}, token="errado").status_code == 401


def test_unconfigured_token_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WA_SERVICE_TOKEN", "")
    assert post(TestClient(mod.app), {"input": ["x"]}).status_code == 503


def test_limits(client: TestClient) -> None:
    engine = FakeEngine()
    with_engine(engine)
    try:
        assert post(client, {"input": []}).status_code == 422
        assert post(client, {"input": ["a"] * (mod.MAX_INPUTS + 1)}).status_code == 422
        assert post(client, {"input": ["  "]}).status_code == 422
        assert post(client, {"input": ["x"], "model": "outro"}).status_code == 422
        assert post(client, {"input": ["y" * (mod.MAX_CHARS + 50)]}).status_code == 200
        assert len(engine.calls[-1][0]) == mod.MAX_CHARS
    finally:
        mod.app.dependency_overrides.clear()


def test_engine_failure_returns_code_only(client: TestClient) -> None:
    with_engine(FakeEngine(fail=True))
    try:
        r = post(client, {"input": ["texto sensível"]})
    finally:
        mod.app.dependency_overrides.clear()
    assert r.status_code == 500 and r.json() == {"detail": "embedding_failed"}


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
