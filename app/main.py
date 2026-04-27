"""Application FastAPI principale."""
import asyncio
import logging
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Set

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.downloader import download_manager
from app.models import (
    DownloadFormat,
    DownloadRequest,
    DownloadStatus,
    JobResponse,
    PlaylistPreview,
    PreviewRequest,
    RetryRequest,
    VideoDownloadItem,
    VideoStatus,
)

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DOWNLOAD_ROOT = os.environ.get("DOWNLOAD_FOLDER", "downloads")
URL_PATTERN = re.compile(r"^https?://", re.IGNORECASE)
INVALID_FS_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

app = FastAPI(
    title="YouTube Downloader",
    description="Téléchargeur de vidéos YouTube (MP4/MP3) avec gestion de playlists",
    version="1.2.0",
)

app.mount(
    "/static",
    StaticFiles(directory=str(BASE_DIR / "static")),
    name="static",
)
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

active_jobs: Dict[str, DownloadStatus] = {}
websocket_connections: Dict[str, Set[WebSocket]] = {}
cancel_events: Dict[str, asyncio.Event] = {}


# ---------- Helpers ----------------------------------------------------------


def _validate_url(url: str) -> str:
    url = url.strip()
    if not URL_PATTERN.match(url):
        raise HTTPException(status_code=400, detail="URL invalide (http/https requis)")
    return url


def _sanitize_folder_name(name: str, fallback: str) -> str:
    """Nettoie un nom pour qu'il soit utilisable comme nom de dossier."""
    cleaned = INVALID_FS_CHARS.sub(" ", name or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned:
        cleaned = fallback
    return cleaned[:80].rstrip(" .") or fallback


def _ensure_unique_folder(path: Path) -> Path:
    """Si le dossier existe déjà, ajoute un suffixe `(2)`, `(3)`, etc."""
    if not path.exists():
        return path
    parent, base = path.parent, path.name
    for n in range(2, 1000):
        candidate = parent / f"{base} ({n})"
        if not candidate.exists():
            return candidate
    return parent / f"{base} ({uuid.uuid4().hex[:6]})"


def _build_download_folder(
    job_id: str,
    preview: PlaylistPreview,
    override: str | None,
) -> Path:
    """Construit un dossier basé sur le titre playlist/vidéo, daté et unique."""
    if override:
        return Path(override)

    if preview.playlist_title:
        base = preview.playlist_title
    elif preview.videos:
        base = preview.videos[0].title or job_id
    else:
        base = job_id

    today = datetime.now().strftime("%Y-%m-%d")
    folder_name = f"{today} - {_sanitize_folder_name(base, fallback=job_id)}"
    return _ensure_unique_folder(Path(DEFAULT_DOWNLOAD_ROOT) / folder_name)


def _selected_quality(request: DownloadRequest) -> str:
    if request.format == DownloadFormat.MP4:
        return request.quality or "best"
    return request.audio_quality or "0"


def _get_job(job_id: str) -> DownloadStatus:
    job = active_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job non trouvé")
    return job


async def _broadcast(job_id: str, payload: dict) -> None:
    sockets = websocket_connections.get(job_id)
    if not sockets:
        return
    dead: List[WebSocket] = []
    for ws in list(sockets):
        try:
            await ws.send_json(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        sockets.discard(ws)


def _make_progress_callback(job_id: str, job: DownloadStatus):
    async def callback(video_id: str, progress: float, status: VideoStatus) -> None:
        for video in job.videos:
            if video.id == video_id:
                video.progress = progress
                video.status = status
                if status == VideoStatus.ERROR and not video.error_message:
                    video.error_message = "Erreur inconnue"
                break
        await _broadcast(
            job_id,
            {
                "type": "progress",
                "job_id": job_id,
                "video_id": video_id,
                "progress": progress,
                "status": status.value,
            },
        )

    return callback


def _refresh_counters(job: DownloadStatus) -> None:
    job.completed_videos = sum(
        1 for v in job.videos if v.status == VideoStatus.COMPLETED
    )
    job.failed_videos = sum(1 for v in job.videos if v.status == VideoStatus.ERROR)
    job.cancelled_videos = sum(
        1 for v in job.videos if v.status == VideoStatus.CANCELLED
    )


# ---------- Routes -----------------------------------------------------------


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/api/preview", response_model=PlaylistPreview)
async def preview_playlist(payload: PreviewRequest):
    url = _validate_url(payload.url)
    try:
        return await download_manager.get_playlist_info(url)
    except Exception as e:
        logger.warning("Échec preview pour %s: %s", url, e)
        raise HTTPException(status_code=400, detail=f"Erreur lors de l'analyse: {e}")


@app.post("/api/download", response_model=JobResponse)
async def start_download(request: DownloadRequest):
    url = _validate_url(request.url)
    job_id = uuid.uuid4().hex[:8]
    quality = _selected_quality(request)

    try:
        preview = await download_manager.get_playlist_info(url)
    except Exception as e:
        logger.warning("Échec extract pour %s: %s", url, e)
        raise HTTPException(status_code=400, detail=f"Erreur lors de l'analyse: {e}")

    if preview.total_videos == 0:
        raise HTTPException(status_code=400, detail="Aucune vidéo trouvée à cette URL")

    download_folder = _build_download_folder(job_id, preview, request.download_folder)
    job_title = preview.playlist_title or (
        preview.videos[0].title if preview.videos else None
    )

    videos = [
        VideoDownloadItem(
            id=f"{job_id}_video_{i}",
            url=v.url,
            title=v.title,
            duration=v.duration,
            thumbnail=v.thumbnail,
            uploader=v.uploader,
            format=request.format.value,
            quality=quality,
            status=VideoStatus.QUEUED,
        )
        for i, v in enumerate(preview.videos)
    ]

    job = DownloadStatus(
        job_id=job_id,
        url=url,
        format=request.format,
        title=job_title,
        download_folder=str(download_folder),
        total_videos=len(videos),
        videos=videos,
        is_active=True,
        started_at=datetime.now(),
    )
    active_jobs[job_id] = job
    cancel_events[job_id] = asyncio.Event()

    asyncio.create_task(_run_job(job_id, videos, str(download_folder)))

    return JobResponse(
        job_id=job_id,
        message=f"Téléchargement démarré pour {len(videos)} vidéo(s)",
    )


async def _run_job(
    job_id: str,
    items: List[VideoDownloadItem],
    download_folder: str,
) -> None:
    job = active_jobs[job_id]
    cancel_event = cancel_events.get(job_id)
    callback = _make_progress_callback(job_id, job)
    try:
        await download_manager.download_items(
            items, download_folder, callback, cancel_event
        )
    except Exception as e:
        logger.exception("Échec du job %s", job_id)
        await _broadcast(job_id, {"type": "error", "job_id": job_id, "error": str(e)})
    finally:
        _refresh_counters(job)
        job.is_active = False
        job.completed_at = datetime.now()
        await _broadcast(
            job_id,
            {
                "type": "completed",
                "job_id": job_id,
                "job": job.model_dump(mode="json"),
            },
        )


@app.get("/api/jobs", response_model=List[DownloadStatus])
async def list_jobs():
    return list(active_jobs.values())


@app.get("/api/jobs/{job_id}", response_model=DownloadStatus)
async def get_job_status(job_id: str):
    return _get_job(job_id)


@app.delete("/api/jobs/{job_id}")
async def delete_job(job_id: str):
    job = _get_job(job_id)
    if job.is_active:
        raise HTTPException(status_code=409, detail="Job encore actif")
    active_jobs.pop(job_id, None)
    websocket_connections.pop(job_id, None)
    cancel_events.pop(job_id, None)
    return {"message": "Job supprimé"}


@app.post("/api/jobs/{job_id}/cancel", response_model=DownloadStatus)
async def cancel_job(job_id: str):
    """Demande l'annulation d'un job en cours."""
    job = _get_job(job_id)
    if not job.is_active:
        raise HTTPException(status_code=409, detail="Job déjà terminé")

    event = cancel_events.get(job_id)
    if event is None:
        raise HTTPException(status_code=409, detail="Annulation indisponible")

    event.set()
    job.cancel_requested = True

    # Marque immédiatement les vidéos en attente comme annulées.
    for video in job.videos:
        if video.status in (VideoStatus.PENDING, VideoStatus.QUEUED):
            video.status = VideoStatus.CANCELLED
            video.error_message = "Annulé"
            video.completed_at = datetime.now()

    _refresh_counters(job)
    await _broadcast(
        job_id,
        {
            "type": "status",
            "job": job.model_dump(mode="json"),
        },
    )
    return job


@app.post("/api/jobs/{job_id}/retry", response_model=DownloadStatus)
async def retry_failed_videos(job_id: str, retry_request: RetryRequest):
    return await _retry_job(job_id, retry_request.video_ids)


@app.post("/api/jobs/{job_id}/videos/{video_id}/retry", response_model=DownloadStatus)
async def retry_single_video(job_id: str, video_id: str):
    return await _retry_job(job_id, [video_id])


async def _retry_job(job_id: str, video_ids: List[str] | None) -> DownloadStatus:
    job = _get_job(job_id)
    if job.is_active:
        raise HTTPException(status_code=409, detail="Job déjà actif")

    retryable = {VideoStatus.ERROR, VideoStatus.CANCELLED}
    if video_ids:
        wanted = set(video_ids)
        targets = [v for v in job.videos if v.id in wanted]
        if not targets:
            raise HTTPException(status_code=404, detail="Vidéo(s) introuvable(s)")
    else:
        targets = [v for v in job.videos if v.status in retryable]

    targets = [v for v in targets if v.status in retryable]
    if not targets:
        raise HTTPException(
            status_code=400,
            detail="Aucune vidéo en erreur ou annulée à re-télécharger",
        )

    job.is_active = True
    job.cancel_requested = False
    job.completed_at = None

    for v in targets:
        v.status = VideoStatus.QUEUED
        v.progress = 0.0
        v.error_message = None

    cancel_events[job_id] = asyncio.Event()
    download_folder = job.download_folder or str(
        Path(DEFAULT_DOWNLOAD_ROOT) / job_id
    )
    asyncio.create_task(_run_job(job_id, targets, download_folder))
    return job


# ---------- WebSocket --------------------------------------------------------


@app.websocket("/ws/{job_id}")
async def websocket_endpoint(websocket: WebSocket, job_id: str):
    await websocket.accept()
    sockets = websocket_connections.setdefault(job_id, set())
    sockets.add(websocket)

    try:
        if job_id in active_jobs:
            await websocket.send_json(
                {
                    "type": "status",
                    "job": active_jobs[job_id].model_dump(mode="json"),
                }
            )

        while True:
            data = await websocket.receive_json()
            if data.get("action") == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("Erreur WebSocket job=%s", job_id)
    finally:
        sockets = websocket_connections.get(job_id)
        if sockets is not None:
            sockets.discard(websocket)
            if not sockets:
                websocket_connections.pop(job_id, None)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
