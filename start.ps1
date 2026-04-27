#Requires -Version 5.1
<#
.SYNOPSIS
    Lanceur YouTube Downloader pour Windows
.DESCRIPTION
    Vérifie les prérequis et lance l'application YouTube Downloader
#>

$Host.UI.RawUI.WindowTitle = "YouTube Downloader Server"

# Couleurs
$Green = "Green"
$Yellow = "Yellow"
$Red = "Red"
$Cyan = "Cyan"

function Write-Status($Message, $Type = "Info") {
    $symbol = switch ($Type) {
        "Success" { "✅" }
        "Warning" { "⚠️" }
        "Error"   { "❌" }
        "Info"    { "ℹ️" }
        default   { "•" }
    }
    $color = switch ($Type) {
        "Success" { $Green }
        "Warning" { $Yellow }
        "Error"   { $Red }
        default   { $Cyan }
    }
    Write-Host "$symbol $Message" -ForegroundColor $color
}

function Show-Header {
    Clear-Host
    Write-Host "============================================" -ForegroundColor $Cyan
    Write-Host "    🎬 YouTube Downloader Server" -ForegroundColor $Cyan
    Write-Host "============================================" -ForegroundColor $Cyan
    Write-Host ""
}

function Test-Python {
    try {
        $version = python --version 2>&1
        if ($version -match "Python (\d+)\.(\d+)") {
            $major = [int]$matches[1]
            $minor = [int]$matches[2]
            if ($major -ge 3 -and $minor -ge 9) {
                Write-Status "Python $version" "Success"
                return $true
            } else {
                Write-Status "Python $version (3.9+ requis)" "Warning"
                return $false
            }
        }
    } catch {
        Write-Status "Python non trouvé" "Error"
        return $false
    }
    return $false
}

function Test-FFmpeg {
    try {
        $version = ffmpeg -version 2>&1 | Select-Object -First 1
        Write-Status $version "Success"
        return $true
    } catch {
        Write-Status "FFmpeg non détecté" "Warning"
        Write-Host ""
        Write-Host "   La conversion MP3 nécessite FFmpeg." -ForegroundColor $Yellow
        Write-Host "   Installation :" -ForegroundColor $Yellow
        Write-Host "     winget install Gyan.FFmpeg" -ForegroundColor $Cyan
        Write-Host "     https://www.gyan.dev/ffmpeg/builds/" -ForegroundColor $Cyan
        Write-Host ""
        return $false
    }
}

function Install-Dependencies {
    Write-Status "Vérification des dépendances..." "Info"
    
    try {
        python -c "import fastapi, uvicorn, yt_dlp, pydantic" 2>$null
        Write-Status "Toutes les dépendances sont installées" "Success"
        return $true
    } catch {
        Write-Status "Installation des dépendances..." "Info"
        pip install -r requirements.txt
        if ($LASTEXITCODE -eq 0) {
            Write-Status "Dépendances installées" "Success"
            return $true
        } else {
            Write-Status "Échec de l'installation" "Error"
            return $false
        }
    }
}

function Start-Server {
    # Créer le dossier downloads
    if (-not (Test-Path "downloads")) {
        New-Item -ItemType Directory -Name "downloads" | Out-Null
    }

    Write-Host ""
    Write-Host "============================================" -ForegroundColor $Green
    Write-Host " 🚀 Démarrage du serveur..." -ForegroundColor $Green
    Write-Host " 📍 http://localhost:8000" -ForegroundColor $Cyan
    Write-Host " 📚 http://localhost:8000/docs" -ForegroundColor $Cyan
    Write-Host "============================================" -ForegroundColor $Green
    Write-Host ""
    Write-Host " Appuyez sur Ctrl+C pour arrêter" -ForegroundColor $Yellow
    Write-Host ""

    # Ouvrir le navigateur après un délai
    Start-Job {
        Start-Sleep -Seconds 3
        Start-Process "http://localhost:8000"
    } | Out-Null

    # Lancer le serveur
    try {
        python run.py
    } catch {
        Write-Status "Le serveur s'est arrêté avec une erreur" "Error"
        Write-Host $_ -ForegroundColor $Red
        pause
    }
}

# ============ MAIN ============
Show-Header

# Vérifier Python
if (-not (Test-Python)) {
    Write-Host ""
    Write-Status "Téléchargez Python 3.9+ depuis https://python.org" "Info"
    pause
    exit 1
}

Write-Host ""

# Vérifier FFmpeg
$hasFFmpeg = Test-FFmpeg
if (-not $hasFFmpeg) {
    Write-Host ""
    $continue = Read-Host "Continuer sans FFmpeg ? (O/N)"
    if ($continue -ne "O" -and $continue -ne "o") {
        exit 1
    }
}

Write-Host ""

# Installer les dépendances
if (-not (Install-Dependencies)) {
    pause
    exit 1
}

Write-Host ""

# Démarrer le serveur
Start-Server
