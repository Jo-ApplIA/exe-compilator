# Zip2Exe

Compilateur Windows qui transforme une archive .zip en .exe portable.

## Fonctionnement

1. Sélectionner un ZIP.
2. Zip2Exe détecte automatiquement un fichier de démarrage (.exe, .html, .htm, .bat, .cmd ou .url).
3. Choisir le nom de l'EXE.
4. Le ZIP est embarqué dans un lanceur Windows natif.
5. À l'ouverture de l'EXE final, le contenu est extrait dans un dossier temporaire puis le fichier choisi est lancé.

Ce projet fait de l'empaquetage ZIP vers EXE, pas de la compilation du code contenu dans le ZIP.

## Build Windows

Avec Python 3.12 et un environnement Visual Studio Developer PowerShell / MSVC :

    powershell -ExecutionPolicy Bypass -File .\build.ps1

Le script compile le lanceur natif puis construit l'interface Zip2Exe avec PyInstaller.

## Tests

    python -m pip install -r requirements-dev.txt
    pytest -q

## GitHub Actions

Chaque PR vers main lance les tests et le build Windows. Chaque build produit un artefact Zip2Exe-Windows. Un tag v* publie aussi Zip2Exe.exe dans une Release GitHub.

## Sécurité

Le lanceur extrait le ZIP dans un dossier temporaire dédié. Le fichier de démarrage est stocké dans le payload et le ZIP n'est pas réécrit dans le dépôt.
