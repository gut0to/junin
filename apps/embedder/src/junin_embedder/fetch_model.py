"""One-off model download (compose service `embedder-model`), so the embedder runs offline."""

from __future__ import annotations

import os

from junin_embedder.app import DEFAULT_MODEL


def main() -> None:
    from fastembed import TextEmbedding

    model = TextEmbedding(os.environ.get("EMBEDDER_MODEL", DEFAULT_MODEL), cache_dir=os.environ.get("EMBEDDER_CACHE_DIR") or None)
    dim = len(next(iter(model.embed(["teste de carregamento"]))))
    print(f"modelo disponível ({dim} dimensões)")


if __name__ == "__main__":
    main()
