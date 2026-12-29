from __future__ import annotations

import os
import shutil
import stat
import struct
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path, PurePosixPath
from tkinter import filedialog, messagebox, ttk
import unicodedata
import zipfile

MARKER = b"\n--ZIP2EXE-PAYLOAD-V3--\n"
FOOTER = b"\n--ZIP2EXE-FOOTER-V3--\n"
COPY_BUFFER_SIZE = 1024 * 1024
MAX_FILES = 50_000
MAX_ENTRY_SIZE = 2 * 1024**3
MAX_TOTAL_SIZE = 4 * 1024**3
MAX_COMPRESSION_RATIO = 1_000
SUPPORTED_COMPRESSION = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def resource_path(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / name


def validate_entry(entry: str) -> str:
    """Return a normalized, safe Windows-relative path."""
    if not isinstance(entry, str) or not entry:
        raise ValueError("Choisis un fichier de démarrage.")

    normalized = entry.replace("\\", "/")
    if normalized.startswith("/") or normalized.startswith("//"):
        raise ValueError("Le fichier de démarrage doit rester dans le ZIP.")

    parts = normalized.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("Le chemin de démarrage contient un élément interdit.")
    if ":" in parts[0]:
        raise ValueError("Les chemins avec lecteur ou flux alternatif sont interdits.")

    for part in parts:
        if part[-1:] in {" ", "."}:
            raise ValueError("Les noms Windows ne peuvent pas finir par un point ou un espace.")
        if any(ord(char) < 32 or char in '<>:"|?*' for char in part):
            raise ValueError("Le chemin contient un caractère interdit par Windows.")
        basename = part.split(".", 1)[0].upper()
        if basename in WINDOWS_RESERVED_NAMES:
            raise ValueError(f"Nom Windows réservé : {part}")

    return "/".join(parts)


def inspect_zip(zip_path: str | os.PathLike, verify_crc: bool = False):
    """Validate ZIP paths, entries, compression and expansion limits."""
    path = Path(zip_path)
    if not path.is_file():
        raise FileNotFoundError("Le fichier ZIP est introuvable.")

    try:
        archive = zipfile.ZipFile(path, "r")
    except (OSError, zipfile.BadZipFile) as exc:
        raise ValueError(f"Archive ZIP illisible : {exc}") from exc

    with archive as zf:
        infos = zf.infolist()
        if not infos:
            raise ValueError("L'archive ZIP est vide.")
        if len(infos) > MAX_FILES:
            raise ValueError(f"L'archive contient trop d'éléments (maximum {MAX_FILES:,}).")

        seen: set[str] = set()
        files: list[str] = []
        total_size = 0

        for info in infos:
            raw_name = info.filename
            is_dir = info.is_dir()
            safe_name = raw_name[:-1] if is_dir and raw_name.endswith("/") else raw_name
            normalized = validate_entry(safe_name)
            key = unicodedata.normalize("NFC", normalized).casefold()
            if key in seen:
                raise ValueError(f"Chemin dupliqué ou ambigu dans le ZIP : {raw_name}")
            seen.add(key)

            mode = (info.external_attr >> 16) & 0xFFFF
            if info.create_system == 3 and stat.S_ISLNK(mode):
                raise ValueError(f"Les liens symboliques ne sont pas acceptés : {raw_name}")
            if info.flag_bits & 0x1:
                raise ValueError(f"Fichier ZIP chiffré non pris en charge : {raw_name}")
            if info.compress_type not in SUPPORTED_COMPRESSION:
                raise ValueError(f"Compression non prise en charge : {raw_name}")

            if is_dir:
                continue

            if info.file_size < 0 or info.compress_size < 0:
                raise ValueError(f"Taille ZIP invalide : {raw_name}")
            if info.file_size > MAX_ENTRY_SIZE:
                raise ValueError(f"Fichier trop volumineux dans le ZIP : {raw_name}")
            total_size += info.file_size
            if total_size > MAX_TOTAL_SIZE:
                raise ValueError("Le contenu décompressé dépasse la limite de 4 Gio.")
            if info.file_size > 1_000_000:
                ratio = info.file_size / max(info.compress_size, 1)
                if ratio > MAX_COMPRESSION_RATIO:
                    raise ValueError(f"Taux de compression anormalement élevé : {raw_name}")
            files.append(normalized)

        if not files:
            raise ValueError("L'archive ne contient aucun fichier.")

        if verify_crc:
            damaged = zf.testzip()
            if damaged:
                raise ValueError(f"Archive endommagée (contrôle CRC) : {damaged}")

        return files, total_size


def zip_files(zip_path: str | os.PathLike) -> list[str]:
    return inspect_zip(zip_path, verify_crc=False)[0]


def guess_entry(names: list[str]) -> str:
    extensions = (".exe", ".html", ".htm", ".bat", ".cmd", ".url")
    for extension in extensions:
        for name in names:
            try:
                candidate = validate_entry(name)
            except ValueError:
                continue
            if candidate.lower().endswith(extension):
                return candidate
    for name in names:
        try:
            return validate_entry(name)
        except ValueError:
            continue
    return ""


def _same_path(first: Path, second: Path) -> bool:
    try:
        return os.path.samefile(first, second)
    except (FileNotFoundError, OSError):
        return os.path.normcase(os.path.abspath(first)) == os.path.normcase(os.path.abspath(second))


def build_exe(zip_path: str | os.PathLike, output_path: str | os.PathLike, entry: str) -> Path:
    source = Path(zip_path).expanduser().resolve()
    output = Path(output_path).expanduser().resolve()
    template = resource_path("launcher_template.exe")

    if not template.is_file():
        raise FileNotFoundError("Le modèle Windows launcher_template.exe est absent.")
    with template.open("rb") as stream:
        if stream.read(2) != b"MZ":
            raise ValueError("Le modèle launcher_template.exe n'est pas un exécutable Windows valide.")
    if source.suffix.lower() != ".zip":
        raise ValueError("Le fichier source doit avoir l'extension .zip.")
    if output.suffix.lower() != ".exe":
        raise ValueError("Le fichier de sortie doit avoir l'extension .exe.")
    if _same_path(source, output) or _same_path(template, output):
        raise ValueError("Le fichier de sortie ne peut pas remplacer le ZIP ou le modèle.")

    safe_entry = validate_entry(entry)
    files, _ = inspect_zip(source, verify_crc=True)
    file_lookup = {name.casefold() for name in files}
    if safe_entry.casefold() not in file_lookup:
        raise ValueError("Le fichier de démarrage choisi n'existe pas dans l'archive ZIP.")

    entry_bytes = safe_entry.encode("utf-8")
    if len(entry_bytes) > 32767:
        raise ValueError("Le chemin du fichier de démarrage est trop long.")

    output.parent.mkdir(parents=True, exist_ok=True)
    temp_name: str | None = None
    try:
        descriptor, temp_name = tempfile.mkstemp(
            prefix=f".{output.stem}.",
            suffix=".tmp",
            dir=output.parent,
        )
        with os.fdopen(descriptor, "wb") as destination:
            with template.open("rb") as source_template:
                shutil.copyfileobj(source_template, destination, COPY_BUFFER_SIZE)
            destination.write(MARKER)
            destination.write(struct.pack("<I", len(entry_bytes)))
            destination.write(entry_bytes)
            zip_size = source.stat().st_size
            with source.open("rb") as source_zip:
                shutil.copyfileobj(source_zip, destination, COPY_BUFFER_SIZE)
                if source_zip.tell() != zip_size:
                    raise OSError("Le ZIP a été modifié pendant la compilation.")
            payload_size = len(MARKER) + 4 + len(entry_bytes) + zip_size
            destination.write(FOOTER)
            destination.write(struct.pack("<Q", payload_size))
            destination.flush()
            os.fsync(destination.fileno())
        os.replace(temp_name, output)
        temp_name = None
        return output
    finally:
        if temp_name:
            try:
                os.remove(temp_name)
            except OSError:
                pass


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Zip2Exe — Compilateur ZIP → EXE")
        self.geometry("760x470")
        self.minsize(650, 420)
        self.zip_path = tk.StringVar()
        self.entry = tk.StringVar()
        self.output = tk.StringVar()
        self.status = tk.StringVar(value="Choisis une archive ZIP pour commencer.")

        frame = ttk.Frame(self, padding=26)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Zip2Exe", font=("", 25, "bold")).pack(anchor="w")
        ttk.Label(
            frame,
            text="Emballe une application ou un site dans un exécutable Windows autonome.",
            wraplength=680,
        ).pack(anchor="w", pady=(2, 22))

        self._row(frame, "1. Archive ZIP", self.zip_path, self.choose_zip)
        self.entry_combo = self._combo_row(frame, "2. Fichier à démarrer", self.entry)
        self._row(frame, "3. Exécutable de sortie", self.output, self.choose_output)

        actions = ttk.Frame(frame)
        actions.pack(fill="x", pady=(24, 12))
        self.progress = ttk.Progressbar(actions, mode="indeterminate", length=180)
        self.progress.pack(side="left", fill="x", expand=True, padx=(0, 14))
        self.compile_button = ttk.Button(actions, text="Compiler en .EXE", command=self.compile)
        self.compile_button.pack(side="right")

        ttk.Label(frame, textvariable=self.status, wraplength=680).pack(anchor="w", pady=(4, 12))
        ttk.Label(
            frame,
            text=(
                "Le ZIP est intégré à un lanceur Windows. Au démarrage, son contenu est "
                "extrait dans un dossier temporaire puis le fichier choisi est ouvert."
            ),
            wraplength=680,
        ).pack(anchor="w")

    def _row(self, parent, label, variable, command):
        box = ttk.Frame(parent)
        box.pack(fill="x", pady=8)
        ttk.Label(box, text=label, width=25).pack(side="left")
        ttk.Entry(box, textvariable=variable).pack(side="left", fill="x", expand=True)
        ttk.Button(box, text="Parcourir…", command=command).pack(side="left", padx=(8, 0))

    def _combo_row(self, parent, label, variable):
        box = ttk.Frame(parent)
        box.pack(fill="x", pady=8)
        ttk.Label(box, text=label, width=25).pack(side="left")
        combo = ttk.Combobox(box, textvariable=variable)
        combo.pack(side="left", fill="x", expand=True)
        return combo

    def choose_zip(self):
        path = filedialog.askopenfilename(
            title="Choisir une archive ZIP",
            filetypes=[("Archives ZIP", "*.zip")],
        )
        if not path:
            return
        try:
            files, total_size = inspect_zip(path)
            self.zip_path.set(path)
            self.entry_combo["values"] = files
            self.entry.set(guess_entry(files))
            if not self.output.get():
                self.output.set(str(Path(path).with_suffix(".exe")))
            self.status.set(
                f"{len(files):,} fichier(s) détecté(s) · "
                f"{total_size / (1024 * 1024):.1f} Mio à extraire."
            )
        except Exception as exc:
            messagebox.showerror("ZIP invalide", str(exc))
            self.status.set("L'archive sélectionnée n'a pas pu être utilisée.")

    def choose_output(self):
        path = filedialog.asksaveasfilename(
            title="Enregistrer l'exécutable",
            defaultextension=".exe",
            filetypes=[("Programme Windows", "*.exe")],
        )
        if path:
            self.output.set(path)

    def compile(self):
        if not self.zip_path.get() or not self.output.get():
            messagebox.showwarning("Informations manquantes", "Choisis le ZIP et le fichier EXE de sortie.")
            return
        try:
            entry = validate_entry(self.entry.get())
        except ValueError as exc:
            messagebox.showwarning("Fichier de démarrage", str(exc))
            return

        self.compile_button.configure(state="disabled")
        self.progress.start(12)
        self.status.set("Vérification de l'archive et création de l'exécutable…")
        threading.Thread(
            target=self._compile_worker,
            args=(self.zip_path.get(), self.output.get(), entry),
            daemon=True,
        ).start()

    def _compile_worker(self, source: str, output: str, entry: str):
        try:
            result = build_exe(source, output, entry)
            self.after(0, self._compile_finished, str(result), None)
        except Exception as exc:
            self.after(0, self._compile_finished, None, str(exc))

    def _compile_finished(self, output: str | None, error: str | None):
        self.progress.stop()
        self.compile_button.configure(state="normal")
        if error:
            self.status.set("Échec de la création de l'EXE.")
            messagebox.showerror("Compilation impossible", error)
            return
        self.status.set(f"Terminé : {output}")
        messagebox.showinfo("Zip2Exe", f"Ton exécutable est prêt :\n{output}")


if __name__ == "__main__":
    App().mainloop()
