# 🎬 YouTube Downloader

Application web complète pour télécharger des vidéos et playlists YouTube au format **MP4** (vidéo) ou **MP3** (audio).

## ✨ Fonctionnalités

- 📥 **Téléchargement MP4 ou MP3** - Choix du format avant téléchargement
- 📋 **Support des playlists** - Télécharge toute une playlist en une fois
- 👁️ **Prévisualisation** - Voir la liste des vidéos avant de télécharger
- 📊 **Suivi en temps réel** - Progression de chaque vidéo via WebSocket
- 🛡️ **Gestion d'erreurs robuste** - Une vidéo en erreur n'arrête pas les autres
- 📱 **Interface moderne** - Design responsive et intuitif

## 🚀 Installation

### Prérequis

- Python 3.9+
- FFmpeg (obligatoire pour la conversion MP3)

### 1. Cloner et installer les dépendances

```bash
git clone https://github.com/Koroshibi/youtubedl-interface.git
cd youtubedl-interface
pip install -r requirements.txt
```

### 2. Installer FFmpeg

**Windows :**
```powershell
# Via Chocolatey
choco install ffmpeg

# Ou via winget
winget install Gyan.FFmpeg
```

**macOS :**
```bash
brew install ffmpeg
```

**Linux :**
```bash
# Ubuntu/Debian
sudo apt update && sudo apt install ffmpeg

# Fedora
sudo dnf install ffmpeg
```

Vérifiez l'installation :
```bash
ffmpeg -version
```

### 3. Lancer l'application

#### Windows (recommandé)

Double-cliquez sur `start.bat` ou exécutez dans PowerShell :
```powershell
.\start.ps1
```

Scripts disponibles :
- **`start.bat`** - Lanceur simple avec détection automatique
- **`start.ps1`** - Lanceur PowerShell avancé (couleurs + détails)
- **`create-shortcut.bat`** - Crée un raccourci sur le bureau

#### Manuel (tous OS)

```bash
python run.py
```

Puis ouvrez : http://localhost:8000

## 📖 Utilisation

### Interface Web

1. **Collez l'URL** YouTube (vidéo ou playlist)
2. **Choisissez le format** :
   - MP4 : Vidéo avec choix de qualité (4K, 1080p, 720p...)
   - MP3 : Audio uniquement avec choix du bitrate
3. **"Voir la liste"** pour prévisualiser avant de télécharger
4. **"Télécharger"** pour lancer le téléchargement

### API REST

#### Prévisualiser une playlist
```bash
curl -X POST http://localhost:8000/api/preview \
  -H "Content-Type: application/json" \
  -d '{"url": "https://www.youtube.com/playlist?list=..."}'
```

#### Démarrer un téléchargement
```bash
curl -X POST http://localhost:8000/api/download \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://www.youtube.com/watch?v=...",
    "format": "mp4",
    "quality": "best[height<=1080]"
  }'
```

#### Suivre un téléchargement
```bash
curl http://localhost:8000/api/jobs/{job_id}
```

### WebSocket - Temps réel

Connectez-vous à `ws://localhost:8000/ws/{job_id}` pour recevoir les mises à jour en temps réel.

## 🪟 Scripts Windows

### `start.bat`
Lanceur batch classique qui :
- ✅ Détecte automatiquement Python
- ✅ Vérifie la présence de FFmpeg
- ✅ Installe les dépendances si nécessaire
- ✅ Ouvre le navigateur automatiquement

### `start.ps1`
Version PowerShell améliorée avec :
- 🎨 Couleurs et emojis
- 🔍 Vérification de la version Python (3.9+ requis)
- 📊 Affichage détaillé des versions
- ⚠️ Avertissements explicites

### `create-shortcut.bat`
Crée un raccourci sur le bureau pour lancer l'app en un clic.

## 🏗️ Architecture

```
youtube-dl-server/
├── app/
│   ├── __init__.py
│   ├── main.py           # API FastAPI
│   ├── models.py         # Modèles Pydantic
│   ├── downloader.py     # Logique yt-dlp
│   ├── templates/
│   │   └── index.html    # Interface web
│   └── static/
│       ├── style.css     # Styles
│       └── app.js        # JavaScript frontend
├── downloads/            # Dossier de téléchargement
├── requirements.txt
├── run.py
└── README.md
```

## ⚙️ Modèles de données

### Statuts des vidéos

| Statut | Description |
|--------|-------------|
| `pending` | En attente |
| `queued` | En file d'attente |
| `downloading` | En cours de téléchargement |
| `converting` | Conversion en cours (MP3) |
| `completed` | Terminé avec succès |
| `error` | Erreur (message détaillé) |
| `skipped` | Ignoré |

## 🔧 Configuration

### Variables d'environnement

| Variable | Défaut | Rôle |
|----------|--------|------|
| `DOWNLOAD_FOLDER` | `downloads` | Racine où sont créés les sous-dossiers de jobs |
| `MAX_CONCURRENT` | `2` | Nombre de vidéos téléchargées en parallèle (tous jobs confondus) |
| `PORT` | `8000` | Port HTTP du serveur |
| `HOST` | `0.0.0.0` | Interface d'écoute |
| `RELOAD` | `1` | Auto-reload uvicorn (mettre `0` en production) |
| `LOG_LEVEL` | `info` | Niveau de log uvicorn |

Les dossiers de téléchargement sont nommés `{DOWNLOAD_FOLDER}/{YYYY-MM-DD} - {titre}` et numérotés en cas de collision (` (2)`, ` (3)`...).

## 🛡️ Gestion des erreurs

Le système est conçu pour être **tolérant aux pannes** :

- ✅ Une vidéo privée/supprimée n'arrête pas les autres
- ✅ Chaque vidéo a son propre statut et message d'erreur
- ✅ Retries automatiques (3 tentatives par vidéo)
- ✅ Logs détaillés pour le débogage

## 📜 Licence

Projet open-source à usage personnel. Respectez les conditions d'utilisation de YouTube.

---

**Note :** Cet outil est destiné à un usage personnel uniquement. Vérifiez les droits d'auteur avant de télécharger du contenu.
