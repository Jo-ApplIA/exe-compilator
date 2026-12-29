# Zip2Exe

Compilateur Windows qui transforme une archive .zip en .exe portable.

## Fonctionnement

1. Sélectionner un ZIP.
2. Zip2Exe détecte automatiquement un fichier de démarrage (.exe, .html, .htm, .bat, .cmd ou .url).
3. Choisir le nom de l'EXE.
4. Le ZIP est embarqué dans un lanceur Windows.
5. À l'ouverture de l'EXE final, le contenu est extrait dans un dossier temporaire puis le fichier choisi est lancé.

Ce projet fait de l'empaquetage ZIP vers EXE, pas de la compilation du code contenu dans le ZIP.

## Build Windows

Avec Python 3.12, exécuter :

    powershell -ExecutionPolicy Bypass -File .\build.ps1

## Tests

    python -m pip install -r requirements-dev.txt
    pytest -q

## GitHub Actions

Chaque build produit un artefact Zip2Exe-Windows. Un tag v* publie aussi Zip2Exe.exe dans une Release GitHub.

## Sécurité

Le lanceur refuse les chemins ZIP absolus ou sortant du dossier d'extraction. Le ZIP est extrait dans un dossier temporaire dédié.
