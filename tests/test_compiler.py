import json
import stat
import zipfile

import pytest

import compiler


def write_zip(path, files, compression=zipfile.ZIP_DEFLATED):
    with zipfile.ZipFile(path, "w", compression=compression) as archive:
        for name, value in files.items():
            archive.writestr(name, value)


def test_validate_entry_normalizes_separators():
    assert compiler.validate_entry(r"folder\app.exe") == "folder/app.exe"


@pytest.mark.parametrize(
    "unsafe",
    ["", "../outside.exe", "folder/../../outside.exe", "/outside.exe",
     r"\\server\\share.exe", "C:/outside.exe", "folder:stream.exe",
     "CON", "folder/NUL.txt", "bad?.exe", "trailing./app.exe",
     "space /app.exe", "folder//app.exe"],
)
def test_validate_entry_rejects_unsafe_paths(unsafe):
    with pytest.raises(ValueError):
        compiler.validate_entry(unsafe)


def test_guess_entry_prefers_executable():
    names = ["readme.txt", "site.html", "MonApp.exe"]
    assert compiler.guess_entry(names) == "MonApp.exe"


def test_guess_entry_skips_unsafe_entries():
    assert compiler.guess_entry(["../escape.exe", "data.bin"]) == "data.bin"


def test_inspect_zip_returns_files_and_total_size(tmp_path):
    source = tmp_path / "app.zip"
    write_zip(source, {"folder/main.exe": b"binary", "readme.txt": b"hello"})
    files, total_size = compiler.inspect_zip(source)
    assert files == ["folder/main.exe", "readme.txt"]
    assert total_size == 11


def test_inspect_zip_rejects_traversal(tmp_path):
    source = tmp_path / "unsafe.zip"
    write_zip(source, {"../escape.exe": b"bad"})
    with pytest.raises(ValueError, match="chemin|Chemin|Windows"):
        compiler.inspect_zip(source)


def test_inspect_zip_rejects_case_insensitive_duplicates(tmp_path):
    source = tmp_path / "duplicates.zip"
    write_zip(source, {"App.exe": b"first", "app.exe": b"second"})
    with pytest.raises(ValueError, match="dupliqué|ambiguous"):
        compiler.inspect_zip(source)


def test_inspect_zip_rejects_symlink_entries(tmp_path):
    source = tmp_path / "symlink.zip"
    info = zipfile.ZipInfo("shortcut")
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr(info, "target")
    with pytest.raises(ValueError, match="symboliques"):
        compiler.inspect_zip(source)


def test_inspect_zip_rejects_unsupported_compression(tmp_path):
    source = tmp_path / "bzip.zip"
    write_zip(source, {"app.exe": b"data"}, compression=zipfile.ZIP_BZIP2)
    with pytest.raises(ValueError, match="Compression"):
        compiler.inspect_zip(source)


def test_inspect_zip_detects_crc_corruption(tmp_path):
    source = tmp_path / "damaged.zip"
    write_zip(source, {"app.exe": b"PAYLOAD-CHECK"}, compression=zipfile.ZIP_STORED)
    raw = source.read_bytes()
    source.write_bytes(raw.replace(b"PAYLOAD-CHECK", b"PAYLOAD-CHUCK"))
    with pytest.raises(ValueError, match="CRC"):
        compiler.inspect_zip(source, verify_crc=True)


def test_build_exe_streams_zip_and_embeds_entry(tmp_path, monkeypatch):
    template = tmp_path / "launcher_template.exe"
    template.write_bytes(b"MZ-TEST")
    source = tmp_path / "app.zip"
    write_zip(source, {"folder/app.exe": b"fake executable"})
    monkeypatch.setattr(compiler, "resource_path", lambda name: template)
    output = tmp_path / "app-out.exe"

    result = compiler.build_exe(source, output, r"folder\app.exe")

    assert result == output
    data = output.read_bytes()
    assert data.startswith(b"MZ-TEST")
    footer_position = len(data) - len(compiler.FOOTER) - 8
    assert data[footer_position:footer_position + len(compiler.FOOTER)] == compiler.FOOTER
    payload_length = int.from_bytes(data[-8:], "little")
    payload_start = footer_position - payload_length
    assert data[payload_start:payload_start + len(compiler.MARKER)] == compiler.MARKER
    position = payload_start + len(compiler.MARKER)
    entry_length = int.from_bytes(data[position:position + 4], "little")
    entry = data[position + 4:position + 4 + entry_length]
    assert entry == b"folder/app.exe"
    assert data[position + 4 + entry_length:footer_position].startswith(b"PK")


def test_footer_finds_payload_when_zip_contains_marker(tmp_path, monkeypatch):
    template = tmp_path / "launcher_template.exe"
    template.write_bytes(b"MZ-TEST")
    source = tmp_path / "marker.zip"
    write_zip(source, {"app.exe": b"before" + compiler.MARKER + b"after"}, compression=zipfile.ZIP_STORED)
    monkeypatch.setattr(compiler, "resource_path", lambda name: template)
    output = tmp_path / "marker.exe"

    compiler.build_exe(source, output, "app.exe")
    data = output.read_bytes()
    footer_position = len(data) - len(compiler.FOOTER) - 8
    payload_length = int.from_bytes(data[-8:], "little")
    payload_start = footer_position - payload_length

    assert data.find(compiler.MARKER, payload_start + len(compiler.MARKER), footer_position) != -1
    assert data[payload_start:payload_start + len(compiler.MARKER)] == compiler.MARKER
    assert payload_start + payload_length == footer_position

def test_build_exe_rejects_missing_entry(tmp_path, monkeypatch):
    template = tmp_path / "launcher_template.exe"
    template.write_bytes(b"MZ-TEST")
    source = tmp_path / "app.zip"
    write_zip(source, {"app.exe": b"data"})
    monkeypatch.setattr(compiler, "resource_path", lambda name: template)
    with pytest.raises(ValueError, match="n'existe pas"):
        compiler.build_exe(source, tmp_path / "out.exe", "missing.exe")


def test_build_exe_keeps_previous_output_if_validation_fails(tmp_path, monkeypatch):
    template = tmp_path / "launcher_template.exe"
    template.write_bytes(b"MZ-TEST")
    source = tmp_path / "app.zip"
    write_zip(source, {"../bad.exe": b"unsafe"})
    output = tmp_path / "existing.exe"
    output.write_bytes(b"KEEP-ME")
    monkeypatch.setattr(compiler, "resource_path", lambda name: template)

    with pytest.raises(ValueError):
        compiler.build_exe(source, output, "../bad.exe")

    assert output.read_bytes() == b"KEEP-ME"


def test_build_exe_rejects_non_exe_output(tmp_path, monkeypatch):
    template = tmp_path / "launcher_template.exe"
    template.write_bytes(b"MZ-TEST")
    source = tmp_path / "app.zip"
    write_zip(source, {"app.exe": b"data"})
    monkeypatch.setattr(compiler, "resource_path", lambda name: template)
    with pytest.raises(ValueError, match="extension"):
        compiler.build_exe(source, tmp_path / "output.bin", "app.exe")


def test_build_exe_rejects_invalid_launcher_template(tmp_path, monkeypatch):
    template = tmp_path / "launcher_template.exe"
    template.write_bytes(b"not-an-executable")
    source = tmp_path / "app.zip"
    write_zip(source, {"app.exe": b"data"})
    monkeypatch.setattr(compiler, "resource_path", lambda name: template)
    with pytest.raises(ValueError, match="valide"):
        compiler.build_exe(source, tmp_path / "output.exe", "app.exe")
