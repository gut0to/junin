"""One-off model download (compose service `transcriber-model`), so the transcriber runs offline."""

from __future__ import annotations

import os


def main() -> None:
    from faster_whisper import WhisperModel

    WhisperModel(
        os.environ.get("WHISPER_MODEL", "small"),
        device="cpu",
        compute_type=os.environ.get("WHISPER_COMPUTE_TYPE", "int8"),
        download_root=os.environ.get("WHISPER_DOWNLOAD_ROOT") or None,
    )
    print("modelo disponível")


if __name__ == "__main__":
    main()
