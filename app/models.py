"""Modèles de données pour l'API."""
from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class DownloadFormat(str, Enum):
    """Formats de téléchargement disponibles."""
    MP4 = "mp4"
    MP3 = "mp3"


class VideoQuality(str, Enum):
    """Qualités vidéo disponibles (sélecteur yt-dlp)."""
    BEST = "best"
    BEST_4K = "bv*[height<=2160]+ba/best[height<=2160]"
    BEST_1080 = "bv*[height<=1080]+ba/best[height<=1080]"
    BEST_720 = "bv*[height<=720]+ba/best[height<=720]"
    BEST_480 = "bv*[height<=480]+ba/best[height<=480]"
    WORST = "worst"


class AudioQuality(str, Enum):
    """Qualités audio disponibles (kbps, 0 = meilleure)."""
    BEST = "0"
    HIGH = "192"
    MEDIUM = "128"
    LOW = "96"


class VideoStatus(str, Enum):
    """Statuts possibles d'une vidéo."""
    PENDING = "pending"
    FETCHING_INFO = "fetching_info"
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    CONVERTING = "converting"
    COMPLETED = "completed"
    ERROR = "error"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class VideoInfo(BaseModel):
    """Informations sur une vidéo."""
    id: str
    url: str
    title: Optional[str] = None
    duration: Optional[int] = None
    thumbnail: Optional[str] = None
    uploader: Optional[str] = None
    format: Optional[str] = None
    quality: Optional[str] = None


class VideoDownloadItem(VideoInfo):
    """Item de téléchargement avec statut."""
    status: VideoStatus = VideoStatus.PENDING
    progress: float = 0.0
    error_message: Optional[str] = None
    file_path: Optional[str] = None
    file_size: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class DownloadRequest(BaseModel):
    """Requête de téléchargement."""
    url: str = Field(..., min_length=1)
    format: DownloadFormat = DownloadFormat.MP4
    quality: Optional[str] = "best"
    audio_quality: Optional[str] = "0"
    download_folder: Optional[str] = None


class DownloadStatus(BaseModel):
    """Statut d'un job de téléchargement."""
    job_id: str
    url: str
    format: DownloadFormat
    title: Optional[str] = None
    download_folder: Optional[str] = None
    total_videos: int
    completed_videos: int = 0
    failed_videos: int = 0
    cancelled_videos: int = 0
    videos: List[VideoDownloadItem]
    is_active: bool = False
    cancel_requested: bool = False
    started_at: datetime = Field(default_factory=datetime.now)
    completed_at: Optional[datetime] = None


class PlaylistPreview(BaseModel):
    """Aperçu d'une playlist avant téléchargement."""
    playlist_title: Optional[str] = None
    playlist_uploader: Optional[str] = None
    total_videos: int
    videos: List[VideoInfo]


class PreviewRequest(BaseModel):
    """Requête d'aperçu d'une playlist/vidéo."""
    url: str = Field(..., min_length=1)


class JobResponse(BaseModel):
    """Réponse contenant l'identifiant d'un job."""
    job_id: str
    message: str


class RetryRequest(BaseModel):
    """Requête de retry pour une ou plusieurs vidéos."""
    video_ids: Optional[List[str]] = None
