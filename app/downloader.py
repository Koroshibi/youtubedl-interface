"""Service de téléchargement utilisant yt-dlp."""
import asyncio
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Awaitable, Callable, List, Optional

import yt_dlp

from app.models import (
    DownloadFormat,
    PlaylistPreview,
    VideoDownloadItem,
    VideoInfo,
    VideoStatus,
)

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str, float, VideoStatus], Awaitable[None]]


class DownloadCancelled(Exception):
    """Levée depuis le progress hook lorsqu'une annulation est demandée."""


class DownloadManager:
    """Gestionnaire de téléchargements avec file d'attente."""

    def __init__(self, max_concurrent: int = 2):
        self._semaphore = asyncio.Semaphore(max_concurrent)

    async def get_playlist_info(self, url: str) -> PlaylistPreview:
        """Récupère les informations d'une playlist sans télécharger."""
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": False,
            "playlistend": 1000,
        }

        def _extract():
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                return ydl.extract_info(url, download=False)

        info = await asyncio.to_thread(_extract)
        if info is None:
            raise ValueError("Impossible d'extraire les informations de l'URL")

        entries = info.get("entries") if "entries" in info else [info]
        videos: List[VideoInfo] = []
        for i, entry in enumerate(entries or []):
            if not entry:
                continue
            videos.append(
                VideoInfo(
                    id=f"video_{i}",
                    url=entry.get("webpage_url") or entry.get("url") or url,
                    title=entry.get("title") or "Titre inconnu",
                    duration=entry.get("duration"),
                    thumbnail=entry.get("thumbnail"),
                    uploader=entry.get("uploader"),
                )
            )

        is_playlist = "entries" in info
        return PlaylistPreview(
            playlist_title=info.get("title") if is_playlist else None,
            playlist_uploader=info.get("uploader") if is_playlist else None,
            total_videos=len(videos),
            videos=videos,
        )

    def _build_ydl_options(
        self,
        item: VideoDownloadItem,
        download_folder: str,
        progress_hook: Callable[[dict], None],
    ) -> dict:
        """Crée les options yt-dlp selon le format demandé."""
        output_template = os.path.join(
            download_folder, "%(uploader)s - %(title)s.%(ext)s"
        )

        ydl_opts: dict = {
            "outtmpl": output_template,
            "quiet": True,
            "no_warnings": True,
            "progress_hooks": [progress_hook],
            "ignoreerrors": False,  # géré au niveau de la tâche
            "retries": 3,
            "fragment_retries": 3,
            "noplaylist": True,
        }

        if item.format == DownloadFormat.MP3.value:
            ydl_opts.update(
                {
                    "format": "bestaudio/best",
                    "postprocessors": [
                        {
                            "key": "FFmpegExtractAudio",
                            "preferredcodec": "mp3",
                            "preferredquality": item.quality or "0",
                        }
                    ],
                }
            )
        else:
            quality = item.quality or "best"
            # Formats préférant MP4/M4A pour éviter une recompression coûteuse.
            if quality == "best":
                ydl_opts["format"] = (
                    "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/best"
                )
            elif quality == "worst":
                ydl_opts["format"] = "worst"
            else:
                ydl_opts["format"] = quality
            ydl_opts["merge_output_format"] = "mp4"

        return ydl_opts

    async def download_single_video(
        self,
        item: VideoDownloadItem,
        download_folder: str,
        progress_callback: Optional[ProgressCallback] = None,
        cancel_event: Optional[asyncio.Event] = None,
    ) -> VideoDownloadItem:
        """Télécharge une seule vidéo avec gestion d'erreur robuste."""
        if cancel_event and cancel_event.is_set():
            item.status = VideoStatus.CANCELLED
            item.error_message = "Annulé avant le démarrage"
            item.completed_at = datetime.now()
            if progress_callback:
                await progress_callback(item.id, 0.0, VideoStatus.CANCELLED)
            return item

        item.status = VideoStatus.DOWNLOADING
        item.started_at = datetime.now()
        item.error_message = None
        item.progress = 0.0

        loop = asyncio.get_running_loop()

        def progress_hook(d: dict) -> None:
            if cancel_event and cancel_event.is_set():
                raise DownloadCancelled()
            if not progress_callback:
                return
            status = d.get("status")
            if status == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                progress = (d.get("downloaded_bytes", 0) / total * 100) if total else 0
                self._dispatch_progress(
                    loop, progress_callback, item.id, progress, VideoStatus.DOWNLOADING
                )
            elif status == "finished":
                next_status = (
                    VideoStatus.CONVERTING
                    if item.format == DownloadFormat.MP3.value
                    else VideoStatus.DOWNLOADING
                )
                self._dispatch_progress(
                    loop, progress_callback, item.id, 100.0, next_status
                )

        try:
            ydl_opts = self._build_ydl_options(item, download_folder, progress_hook)

            def _download():
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    return ydl.extract_info(item.url, download=True)

            info = await asyncio.to_thread(_download)

            if info is None:
                item.status = VideoStatus.ERROR
                item.error_message = "Vidéo indisponible ou privée"
            else:
                file_path = self._extract_file_path(info)
                if file_path and os.path.exists(file_path):
                    item.file_path = file_path
                    item.file_size = self._format_size(os.path.getsize(file_path))
                item.status = VideoStatus.COMPLETED
                item.progress = 100.0

        except DownloadCancelled:
            item.status = VideoStatus.CANCELLED
            item.error_message = "Annulé"
            self._cleanup_partial(download_folder, item)
            logger.info("Téléchargement annulé : %s", item.url)
        except yt_dlp.utils.DownloadError as e:
            # yt-dlp encapsule parfois notre DownloadCancelled.
            if cancel_event and cancel_event.is_set():
                item.status = VideoStatus.CANCELLED
                item.error_message = "Annulé"
                self._cleanup_partial(download_folder, item)
            else:
                item.status = VideoStatus.ERROR
                item.error_message = str(e)
                logger.warning("DownloadError sur %s: %s", item.url, e)
        except Exception as e:
            item.status = VideoStatus.ERROR
            item.error_message = f"Erreur inattendue: {e}"
            logger.exception("Erreur inattendue sur %s", item.url)
        finally:
            item.completed_at = datetime.now()

        if progress_callback:
            await progress_callback(item.id, item.progress, item.status)

        return item

    @staticmethod
    def _cleanup_partial(download_folder: str, item: VideoDownloadItem) -> None:
        """Supprime les fichiers .part laissés par yt-dlp lors d'une annulation."""
        try:
            for path in Path(download_folder).glob("*.part"):
                path.unlink(missing_ok=True)
        except Exception:
            logger.debug("Cleanup .part en échec pour %s", item.id, exc_info=True)

    @staticmethod
    def _dispatch_progress(
        loop: asyncio.AbstractEventLoop,
        callback: ProgressCallback,
        video_id: str,
        progress: float,
        status: VideoStatus,
    ) -> None:
        """Programme la coroutine de callback depuis un thread worker."""
        try:
            asyncio.run_coroutine_threadsafe(
                callback(video_id, progress, status), loop
            )
        except RuntimeError:
            # Event loop fermé : on ignore silencieusement.
            pass

    @staticmethod
    def _extract_file_path(info: dict) -> Optional[str]:
        """Récupère le chemin du fichier final depuis l'info yt-dlp."""
        downloads = info.get("requested_downloads")
        if downloads:
            return downloads[0].get("filepath")
        return info.get("filepath")

    @staticmethod
    def _format_size(size_bytes: int) -> str:
        """Formate la taille en bytes en chaîne lisible."""
        size = float(size_bytes)
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024:
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} TB"

    async def download_items(
        self,
        items: List[VideoDownloadItem],
        download_folder: str,
        progress_callback: Optional[ProgressCallback] = None,
        cancel_event: Optional[asyncio.Event] = None,
    ) -> List[VideoDownloadItem]:
        """Télécharge une liste d'items en parallèle limité par sémaphore."""
        Path(download_folder).mkdir(parents=True, exist_ok=True)

        async def _run(item: VideoDownloadItem) -> VideoDownloadItem:
            async with self._semaphore:
                return await self.download_single_video(
                    item, download_folder, progress_callback, cancel_event
                )

        results = await asyncio.gather(
            *(_run(item) for item in items), return_exceptions=True
        )

        final: List[VideoDownloadItem] = []
        for item, result in zip(items, results):
            if isinstance(result, Exception):
                item.status = VideoStatus.ERROR
                item.error_message = f"Erreur inattendue: {result}"
                item.completed_at = datetime.now()
                logger.exception("Tâche en exception", exc_info=result)
                final.append(item)
            else:
                final.append(result)
        return final

    async def retry_items(
        self,
        items: List[VideoDownloadItem],
        download_folder: str,
        progress_callback: Optional[ProgressCallback] = None,
        cancel_event: Optional[asyncio.Event] = None,
    ) -> List[VideoDownloadItem]:
        """Réinitialise puis re-télécharge les items fournis."""
        for item in items:
            item.status = VideoStatus.QUEUED
            item.progress = 0.0
            item.error_message = None
            item.completed_at = None
            item.file_path = None
            item.file_size = None
        return await self.download_items(
            items, download_folder, progress_callback, cancel_event
        )


def _read_max_concurrent() -> int:
    raw = os.environ.get("MAX_CONCURRENT", "2")
    try:
        value = int(raw)
        return max(1, value)
    except ValueError:
        return 2


download_manager = DownloadManager(max_concurrent=_read_max_concurrent())
