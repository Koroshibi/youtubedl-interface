#!/usr/bin/env python3
"""Lanceur de l'application YouTube Downloader."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    import uvicorn

    port = int(os.environ.get("PORT", 8000))
    host = os.environ.get("HOST", "0.0.0.0")
    reload_flag = os.environ.get("RELOAD", "1") == "1"

    print("=" * 60)
    print("YouTube Downloader Server")
    print("=" * 60)
    print(f"Serveur disponible sur : http://localhost:{port}")
    print(f"Documentation API      : http://localhost:{port}/docs")
    print("FFmpeg requis pour la conversion MP3.")
    print("=" * 60)

    uvicorn.run(
        "app.main:app",
        host=host,
        port=port,
        reload=reload_flag,
        log_level=os.environ.get("LOG_LEVEL", "info"),
    )


if __name__ == "__main__":
    main()
