@echo off
chcp 65001 >nul
title YouTube Downloader Server
color 0A

echo ============================================
echo    🎬 YouTube Downloader Server
echo ============================================
echo.

:: Vérifier Python
python --version >nul 2>&1
if errorlevel 1 (
    echo ❌ Python n'est pas installé ou n'est pas dans le PATH
    echo    Téléchargez Python 3.9+ depuis https://python.org
    pause
    exit /b 1
)

echo ✅ Python détecté
for /f "tokens=*" %%a in ('python --version') do (echo    %%a)
echo.

:: Vérifier FFmpeg
ffmpeg -version >nul 2>&1
if errorlevel 1 (
    echo ⚠️  FFmpeg n'est pas détecté !
    echo    La conversion MP3 nécessite FFmpeg.
    echo.
    echo    Installation rapide :
    echo    - winget install Gyan.FFmpeg
    echo    - ou: https://www.gyan.dev/ffmpeg/builds/
    echo.
    choice /C YN /M "Continuer sans FFmpeg"
    if errorlevel 2 exit /b 1
) else (
    echo ✅ FFmpeg détecté
    for /f "tokens=*" %%a in ('ffmpeg -version ^| findstr "ffmpeg version"') do (echo    %%a)
)
echo.

:: Installer les dépendances si nécessaire
echo 📦 Vérification des dépendances...
python -c "import fastapi" >nul 2>&1
if errorlevel 1 (
    echo    Installation des dépendances...
    pip install -r requirements.txt
    if errorlevel 1 (
        echo ❌ Erreur lors de l'installation des dépendances
        pause
        exit /b 1
    )
)
echo ✅ Dépendances OK
echo.

:: Créer le dossier downloads si inexistant
if not exist "downloads" mkdir downloads

echo ============================================
echo 🚀 Lancement du serveur...
echo 📍 URL : http://localhost:8000
echo 📚 API  : http://localhost:8000/docs
echo ============================================
echo.
echo Appuyez sur Ctrl+C pour arrêter
echo.

:: Ouvrir le navigateur après 3 secondes
timeout /t 3 /nobreak >nul
start http://localhost:8000

:: Lancer le serveur
python run.py

:: Si le serveur s'arrête
if errorlevel 1 (
    echo.
    echo ❌ Le serveur a rencontré une erreur
    pause
)
