import json
import zipfile
import pytest
import compiler

def test_guess_entry_prefers_exe():
    assert compiler.guess_entry(["readme.txt", "site.html", "MonApp.exe"]) == "MonApp.exe"

def test_guess_entry_falls_back_to_first_safe_file():
    assert compiler.guess_entry(["../escape.exe", "data.bin"]) == "data.bin"

def test_validate_entry_rejects_traversal():
    with pytest.raises(ValueError):
        compiler.validate_entry("../outside.exe")
    with pytest.raises(ValueError):
        compiler.validate_entry("/outside.exe")
    with pytest.raises(ValueError):
        compiler.validate_entry("C:/outside.exe")

def test_build_exe_embeds_zip(tmp_path, monkeypatch):
    template = tmp_path / "launcher_template.exe"
    template.write_bytes(b"MZ-TEST")
    source = tmp_path / "app.zip"
    with zipfile.ZipFile(source, "w") as zf:
        zf.writestr("app.exe", b"fake")
    monkeypatch.setattr(compiler, "resource_path", lambda name: template)
    output = tmp_path / "app-out.exe"
    compiler.build_exe(source, output, "app.exe")
    data = output.read_bytes()
    assert data.startswith(b"MZ-TEST")
    assert compiler.MARKER in data
    assert data.rfind(b"PK") > data.find(compiler.MARKER)

def test_metadata_is_valid(tmp_path, monkeypatch):
    template = tmp_path / "launcher_template.exe"
    template.write_bytes(b"MZ")
    source = tmp_path / "app.zip"
    with zipfile.ZipFile(source, "w") as zf:
        zf.writestr("main.exe", b"x")
    monkeypatch.setattr(compiler, "resource_path", lambda name: template)
    output = tmp_path / "out.exe"
    compiler.build_exe(source, output, "main.exe")
    data = output.read_bytes()
    pos = data.rfind(compiler.MARKER) + len(compiler.MARKER)
    length = int.from_bytes(data[pos:pos + 4], "little")
    entry = data[pos + 4:pos + 4 + length].decode("utf-8")
    assert entry == "main.exe"

def test_entry_path_is_normalized(tmp_path, monkeypatch):
    template = tmp_path / "launcher_template.exe"
    template.write_bytes(b"MZ")
    source = tmp_path / "app.zip"
    with zipfile.ZipFile(source, "w") as zf:
        zf.writestr("folder/app.exe", b"x")
    monkeypatch.setattr(compiler, "resource_path", lambda name: template)
    output = tmp_path / "out.exe"
    compiler.build_exe(source, output, "folder\\app.exe")
    data = output.read_bytes()
    pos = data.rfind(compiler.MARKER) + len(compiler.MARKER)
    length = int.from_bytes(data[pos:pos + 4], "little")
    assert data[pos + 4:pos + 4 + length] == b"folder/app.exe"
