import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

MARKER = b"\n--ZIP2EXE-PAYLOAD-V1--\n"
HEADER_SIZE = 8

def _read_payload():
    with open(os.path.abspath(sys.executable), "rb") as f:
        data = f.read()
    pos = data.rfind(MARKER)
    if pos < 0:
        raise RuntimeError("Payload ZIP introuvable dans cet EXE.")
    start = pos + len(MARKER)
    if len(data) < start + HEADER_SIZE:
        raise RuntimeError("Payload incomplet.")
    meta_len = int.from_bytes(data[start:start + HEADER_SIZE], "little")
    meta_start = start + HEADER_SIZE
    meta_end = meta_start + meta_len
    metadata = json.loads(data[meta_start:meta_end].decode("utf-8"))
    zip_bytes = data[meta_end:]
    if not zip_bytes.startswith(b"PK"):
        raise RuntimeError("Archive ZIP invalide.")
    return metadata, zip_bytes

def _safe_extract(zip_bytes, destination):
    archive_path = os.path.join(destination, "__payload.zip")
    with open(archive_path, "wb") as f:
        f.write(zip_bytes)
    try:
        with zipfile.ZipFile(archive_path) as zf:
            root = os.path.realpath(destination)
            for info in zf.infolist():
                name = info.filename.replace("\\", "/")
                if not name or name.startswith("/") or ":" in name.split("/")[0]:
                    raise RuntimeError(f"Chemin ZIP dangereux: {info.filename}")
                target = os.path.realpath(os.path.join(destination, name))
                if os.path.commonpath((root, target)) != root:
                    raise RuntimeError(f"Chemin ZIP dangereux: {info.filename}")
            zf.extractall(destination)
    finally:
        try:
            os.remove(archive_path)
        except OSError:
            pass

def _launch(extracted, metadata):
    entry = metadata.get("entry", "")
    if not entry:
        raise RuntimeError("Aucun fichier de démarrage n'a été défini.")
    root = os.path.realpath(extracted)
    target = os.path.realpath(os.path.join(root, entry))
    if os.path.commonpath((root, target)) != root:
        raise RuntimeError("Point d'entrée invalide.")
    if not os.path.exists(target):
        raise RuntimeError(f"Fichier de démarrage introuvable: {entry}")
    ext = os.path.splitext(target)[1].lower()
    if ext == ".exe":
        subprocess.Popen([target], cwd=os.path.dirname(target))
    elif ext in {".bat", ".cmd"}:
        subprocess.Popen(target, cwd=os.path.dirname(target), shell=True)
    else:
        os.startfile(target)

def main():
    metadata, zip_bytes = _read_payload()
    workdir = tempfile.mkdtemp(prefix="zip2exe-")
    try:
        _safe_extract(zip_bytes, workdir)
        _launch(workdir, metadata)
    except Exception as exc:
        try:
            import tkinter.messagebox as messagebox
            messagebox.showerror("Zip2Exe", str(exc))
        except Exception:
            print(f"Zip2Exe: {exc}", file=sys.stderr)
        shutil.rmtree(workdir, ignore_errors=True)
        raise

if __name__ == "__main__":
    main()
