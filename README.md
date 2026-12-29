# Zip2Exe

Zip2Exe est une application Windows qui emballe une archive **.zip** dans un exécutable **.exe** autonome.

## Utilisation

1. Lance `Zip2Exe.exe` sur Windows.
2. Sélectionne une archive ZIP.
3. Vérifie ou choisis le fichier de démarrage détecté automatiquement.
4. Choisis l'emplacement du nouvel EXE.
5. Clique sur **Compiler en .EXE**.

Le traitement se déroule en arrière-plan pour garder l'interface réactive. L'archive est contrôlée, puis copiée en flux dans le nouvel exécutable sans charger tout le ZIP en mémoire.

## Ce que contient l'EXE généré

L'EXE contient un petit lanceur Windows natif et l'archive ZIP ajoutée à la fin du fichier. À l'ouverture, le lanceur extrait les fichiers dans un dossier temporaire, contrôle les chemins de l'archive, puis ouvre le fichier de démarrage sélectionné.

Formats de démarrage usuels : `.exe`, `.html`, `.htm`, `.bat`, `.cmd`, `.url` et autres fichiers associés à une application Windows.

**Important :** Zip2Exe réalise un empaquetage ZIP vers EXE. Il ne compile pas le code source présent dans l'archive et ne convertit pas une application Linux/macOS en application Windows.

## Contrôles et limites

- Contrôle CRC des fichiers ZIP avant création de l'EXE.
- Refus des chemins absolus, chemins avec `..`, noms Windows réservés, doublons ambigus et liens symboliques.
- Refus des archives chiffrées et des méthodes de compression autres que ZIP/Deflate.
- Limite de 50 000 entrées, 2 Gio par fichier et 4 Gio de données décompressées au total.
- Contrôle des taux de compression anormalement élevés.
- Création atomique : un échec ne remplace pas l'EXE précédent.
- Le lanceur utilise une extraction temporaire et supprime le dossier après la fermeture d'une application EXE/BAT/CMD. Pour les fichiers ouverts avec une application externe, le dossier temporaire est conservé afin de ne pas interrompre leur utilisation.

N'exécute que des archives provenant de sources fiables. Zip2Exe ne remplace pas un antivirus et ne signe pas les exécutables générés.

## Construire depuis les sources

Prérequis :
- Windows x64
- Python 3.12
- Visual Studio Build Tools avec le compilateur C/C++ MSVC

Depuis une **Developer PowerShell for VS** :

    powershell -ExecutionPolicy Bypass -File .\build.ps1

L'exécutable est généré dans `dist/Zip2Exe.exe`.

## Tests

    python -m pip install -r requirements-dev.txt
    python -m pytest -q

## Builds GitHub

Chaque pull request et chaque push sur `main` lance les tests puis compile le lanceur natif et l'application Windows. L'artefact `Zip2Exe-Windows` est conservé pendant 14 jours.

Un tag commençant par `v` déclenche aussi la publication de `Zip2Exe.exe` dans une GitHub Release.
