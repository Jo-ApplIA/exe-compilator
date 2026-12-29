import struct
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import zipfile

MARKER = b"\n--ZIP2EXE-PAYLOAD-V2--\n"

def resource_path(name):
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / name

def zip_files(zip_path):
    with zipfile.ZipFile(zip_path) as zf:
        return [n for n in zf.namelist() if n and not n.endswith("/")]

def validate_entry(entry):
    normalized = entry.replace("\\", "/")
    parts = [p for p in normalized.split("/") if p]
    if not parts or normalized.startswith("/") or ":" in parts[0] or ".." in parts:
        raise ValueError("Le fichier de démarrage doit rester dans le dossier du ZIP.")
    return "/".join(parts)

def guess_entry(names):
    for ext in (".exe", ".html", ".htm", ".bat", ".cmd", ".url"):
        for name in names:
            try:
                candidate = validate_entry(name)
            except ValueError:
                continue
            if candidate.lower().endswith(ext):
                return candidate
    for name in names:
        try:
            return validate_entry(name)
        except ValueError:
            continue
    return ""

def build_exe(zip_path, output_path, entry):
    template = resource_path("launcher_template.exe")
    if not template.exists():
        raise FileNotFoundError("Le modèle launcher_template.exe est absent.")
    entry_bytes = validate_entry(entry).encode("utf-8")
    if len(entry_bytes) > 32767:
        raise ValueError("Le fichier de démarrage est trop long.")
    with open(template, "rb") as src:
        template_bytes = src.read()
    with open(zip_path, "rb") as src:
        zip_bytes = src.read()
    if not zip_bytes.startswith(b"PK"):
        raise ValueError("Le fichier sélectionné n'est pas un ZIP valide.")
    with open(output_path, "wb") as dst:
        dst.write(template_bytes)
        dst.write(MARKER)
        dst.write(struct.pack("<I", len(entry_bytes)))
        dst.write(entry_bytes)
        dst.write(zip_bytes)

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Zip2Exe — Compilateur ZIP → EXE")
        self.geometry("720x430")
        self.minsize(620, 380)
        self.zip_path = tk.StringVar()
        self.entry = tk.StringVar()
        self.output = tk.StringVar()
        frame = ttk.Frame(self, padding=24)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Zip2Exe", font=("", 24, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Transforme une archive ZIP en logiciel Windows portable (.exe).").pack(anchor="w", pady=(0, 20))
        self._row(frame, "1. Fichier ZIP", self.zip_path, self.choose_zip)
        self._row(frame, "2. Fichier de démarrage", self.entry, None)
        self._row(frame, "3. EXE de sortie", self.output, self.choose_output)
        ttk.Button(frame, text="Compiler", command=self.compile).pack(anchor="e", pady=24)
        ttk.Label(frame, text="Le ZIP est embarqué dans l'EXE puis extrait dans un dossier temporaire au lancement.", wraplength=650).pack(anchor="w")

    def _row(self, parent, label, variable, command):
        box = ttk.Frame(parent)
        box.pack(fill="x", pady=7)
        ttk.Label(box, text=label, width=25).pack(side="left")
        ttk.Entry(box, textvariable=variable).pack(side="left", fill="x", expand=True)
        if command:
            ttk.Button(box, text="Choisir…", command=command).pack(side="left", padx=(8, 0))

    def choose_zip(self):
        path = filedialog.askopenfilename(title="Choisir un ZIP", filetypes=[("Archives ZIP", "*.zip")])
        if not path:
            return
        self.zip_path.set(path)
        try:
            self.entry.set(guess_entry(zip_files(path)))
        except Exception as exc:
            messagebox.showerror("ZIP invalide", str(exc))
        if not self.output.get():
            self.output.set(str(Path(path).with_suffix(".exe")))

    def choose_output(self):
        path = filedialog.asksaveasfilename(title="Créer l'EXE", defaultextension=".exe", filetypes=[("Programme Windows", "*.exe")])
        if path:
            self.output.set(path)

    def compile(self):
        try:
            if not self.zip_path.get():
                raise ValueError("Choisis un fichier ZIP.")
            entry = validate_entry(self.entry.get())
            if not self.output.get():
                raise ValueError("Indique le fichier EXE de sortie.")
            build_exe(self.zip_path.get(), self.output.get(), entry)
            messagebox.showinfo("Zip2Exe", f"EXE créé :\n{self.output.get()}")
        except Exception as exc:
            messagebox.showerror("Compilation impossible", str(exc))

if __name__ == "__main__":
    App().mainloop()
