@echo off
chcp 65001 >nul
title Créer un raccourci YouTube Downloader

set SCRIPT_PATH=%~dp0start.bat
set DESKTOP=%USERPROFILE%\Desktop
set SHORTCUT=%DESKTOP%\YouTube Downloader.lnk

echo Création du raccourci sur le bureau...
echo.

:: Créer le raccourci avec PowerShell
powershell -Command "$WshShell = New-Object -ComObject WScript.Shell; $Shortcut = $WshShell.CreateShortcut('%SHORTCUT%'); $Shortcut.TargetPath = '%SCRIPT_PATH%'; $Shortcut.WorkingDirectory = '%~dp0'; $Shortcut.IconLocation = 'shell32.dll,14'; $Shortcut.Description = 'Lancer YouTube Downloader Server'; $Shortcut.Save()"

if exist "%SHORTCUT%" (
    echo ✅ Raccourci créé sur le bureau !
    echo    Nom : YouTube Downloader
    echo    Chemin : %SHORTCUT%
) else (
    echo ❌ Échec de la création du raccourci
)

echo.
pause
