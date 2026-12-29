#define UNICODE
#define _UNICODE
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

static const unsigned char PAYLOAD_MARKER[] = "\n--ZIP2EXE-PAYLOAD-V3--\n";
static const unsigned char PAYLOAD_FOOTER[] = "\n--ZIP2EXE-FOOTER-V3--\n";
static const size_t PAYLOAD_MARKER_LEN = sizeof(PAYLOAD_MARKER) - 1;
static const size_t PAYLOAD_FOOTER_LEN = sizeof(PAYLOAD_FOOTER) - 1;
static const char EXTRACT_SCRIPT[] =
    "param([Parameter(Mandatory=$true)][string]$ArchivePath, [Parameter(Mandatory=$true)][string]$DestinationPath)\r\n"
    "$ErrorActionPreference = 'Stop'\r\n"
    "try {\r\n"
    "  $destination = [IO.Path]::GetFullPath($DestinationPath)\r\n"
    "  $root = $destination.TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar\r\n"
    "  $archive = [IO.Compression.ZipFile]::OpenRead($ArchivePath)\r\n"
    "  try {\r\n"
    "    if ($archive.Entries.Count -gt 50000) { throw 'Trop de fichiers dans cette archive.' }\r\n"
    "    [int64]$total = 0\r\n"
    "    foreach ($item in $archive.Entries) {\r\n"
    "      $name = $item.FullName.Replace('\\', '/')\r\n"
    "      if ([string]::IsNullOrWhiteSpace($name) -or $name.StartsWith('/') -or $name.Contains(':') -or ($name.Split('/') -contains '..') -or ($name.Split('/') -contains '.')) { throw 'Chemin dangereux dans le ZIP.' }\r\n"
    "      if ($name.IndexOfAny([char[]]'<>:\"|?*') -ge 0) { throw 'Nom de fichier incompatible avec Windows.' }\r\n"
    "      $unixType = ($item.ExternalAttributes -shr 16) -band 0xF000\r\n"
    "      if ($unixType -eq 0xA000) { throw 'Les liens symboliques ne sont pas acceptes.' }\r\n"
    "      $relative = $name.Replace('/', [IO.Path]::DirectorySeparatorChar)\r\n"
    "      $target = [IO.Path]::GetFullPath([IO.Path]::Combine($destination, $relative))\r\n"
    "      if (-not $target.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) { throw 'Le ZIP tente de sortir du dossier temporaire.' }\r\n"
    "      if (-not $item.FullName.EndsWith('/')) {\r\n"
    "        if ($item.Length -gt 2147483648) { throw 'Un fichier depasse la limite de 2 Gio.' }\r\n"
    "        $total += $item.Length\r\n"
    "        if ($total -gt 4294967296) { throw 'L archive depasse la limite de 4 Gio de donnees extraites.' }\r\n"
    "        if ($item.Length -gt 1000000 -and $item.Length / [Math]::Max([int64]1, $item.CompressedLength) -gt 1000) { throw 'Taux de compression anormalement eleve.' }\r\n"
    "      }\r\n"
    "    }\r\n"
    "  } finally { $archive.Dispose() }\r\n"
    "  Expand-Archive -LiteralPath $ArchivePath -DestinationPath $destination -Force\r\n"
    "} catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }\r\n";

static int show_error(const wchar_t *message) {
    MessageBoxW(NULL, message, L"Zip2Exe", MB_ICONERROR | MB_OK);
    return 1;
}

static int map_self(unsigned char **view, size_t *view_size, HANDLE *file, HANDLE *mapping) {
    wchar_t exe_path[MAX_PATH];
    DWORD path_len = GetModuleFileNameW(NULL, exe_path, ARRAYSIZE(exe_path));
    if (!path_len || path_len >= ARRAYSIZE(exe_path)) return 0;

    *file = CreateFileW(exe_path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (*file == INVALID_HANDLE_VALUE) return 0;

    LARGE_INTEGER file_size;
    if (!GetFileSizeEx(*file, &file_size) || file_size.QuadPart <= 0 ||
        (uint64_t)file_size.QuadPart > (uint64_t)SIZE_MAX) {
        CloseHandle(*file);
        *file = INVALID_HANDLE_VALUE;
        return 0;
    }

    *view_size = (size_t)file_size.QuadPart;
    *mapping = CreateFileMappingW(*file, NULL, PAGE_READONLY, 0, 0, NULL);
    if (!*mapping) {
        CloseHandle(*file);
        *file = INVALID_HANDLE_VALUE;
        return 0;
    }

    *view = (unsigned char *)MapViewOfFile(*mapping, FILE_MAP_READ, 0, 0, 0);
    if (!*view) {
        CloseHandle(*mapping);
        CloseHandle(*file);
        *mapping = NULL;
        *file = INVALID_HANDLE_VALUE;
        return 0;
    }
    return 1;
}

static wchar_t *utf8_to_wide(const unsigned char *data, DWORD length) {
    if (!data || !length || memchr(data, 0, length) != NULL) return NULL;
    int count = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, (LPCCH)data, (int)length, NULL, 0);
    if (count <= 0) return NULL;
    wchar_t *result = (wchar_t *)calloc((size_t)count + 1, sizeof(wchar_t));
    if (!result) return NULL;
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, (LPCCH)data, (int)length, result, count)) {
        free(result);
        return NULL;
    }
    return result;
}

static int safe_relative_entry(const wchar_t *entry) {
    if (!entry || !entry[0] || entry[0] == L'\\' || entry[0] == L'/') return 0;
    if (entry[1] == L':') return 0;

    const wchar_t *part = entry;
    for (const wchar_t *cursor = entry;; ++cursor) {
        if (*cursor == L':' || *cursor == L'<' || *cursor == L'>' ||
            *cursor == L'"' || *cursor == L'|' || *cursor == L'?' ||
            *cursor == L'*' || *cursor < 32) return 0;

        if (*cursor == L'\\' || *cursor == L'/' || *cursor == L'\0') {
            size_t length = (size_t)(cursor - part);
            if (length == 0 || (length == 1 && part[0] == L'.') ||
                (length == 2 && part[0] == L'.' && part[1] == L'.')) return 0;
            if (part[length - 1] == L'.' || part[length - 1] == L' ') return 0;
            part = cursor + 1;
            if (*cursor == L'\0') break;
        }
    }
    return 1;
}

static int write_all(HANDLE handle, const unsigned char *data, size_t size) {
    while (size) {
        DWORD amount = size > (1u << 20) ? (1u << 20) : (DWORD)size;
        DWORD written = 0;
        if (!WriteFile(handle, data, amount, &written, NULL) || written != amount) return 0;
        data += written;
        size -= written;
    }
    return 1;
}

static int write_text_file(const wchar_t *path, const char *text, size_t length) {
    HANDLE handle = CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_TEMPORARY, NULL);
    if (handle == INVALID_HANDLE_VALUE) return 0;
    int ok = write_all(handle, (const unsigned char *)text, length);
    CloseHandle(handle);
    return ok;
}

static void remove_tree(const wchar_t *directory) {
    wchar_t pattern[MAX_PATH];
    if (_snwprintf_s(pattern, ARRAYSIZE(pattern), _TRUNCATE, L"%ls\\*", directory) < 0) return;

    WIN32_FIND_DATAW item;
    HANDLE search = FindFirstFileW(pattern, &item);
    if (search != INVALID_HANDLE_VALUE) {
        do {
            if (wcscmp(item.cFileName, L".") == 0 || wcscmp(item.cFileName, L"..") == 0) continue;
            wchar_t child[MAX_PATH];
            if (_snwprintf_s(child, ARRAYSIZE(child), _TRUNCATE, L"%ls\\%ls", directory, item.cFileName) < 0) continue;

            if (item.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) {
                if (item.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) {
                    RemoveDirectoryW(child);
                } else {
                    remove_tree(child);
                }
            } else {
                SetFileAttributesW(child, FILE_ATTRIBUTE_NORMAL);
                DeleteFileW(child);
            }
        } while (FindNextFileW(search, &item));
        FindClose(search);
    }
    RemoveDirectoryW(directory);
}

static int create_temp_directory(wchar_t *directory, size_t capacity) {
    wchar_t temp_base[MAX_PATH];
    DWORD length = GetTempPathW(ARRAYSIZE(temp_base), temp_base);
    if (!length || length >= ARRAYSIZE(temp_base)) return 0;
    if (!GetTempFileNameW(temp_base, L"Z2E", 0, directory)) return 0;
    if (!DeleteFileW(directory) || !CreateDirectoryW(directory, NULL)) {
        DeleteFileW(directory);
        return 0;
    }
    (void)capacity;
    return 1;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command_line, int show_command) {
    (void)instance;
    (void)previous;
    (void)command_line;
    (void)show_command;

    unsigned char *image = NULL;
    size_t image_size = 0;
    HANDLE image_file = INVALID_HANDLE_VALUE;
    HANDLE image_mapping = NULL;

    if (!map_self(&image, &image_size, &image_file, &image_mapping)) {
        return show_error(L"Impossible de lire le fichier EXE.");
    }

    const size_t footer_size = PAYLOAD_FOOTER_LEN + sizeof(uint64_t);
    if (image_size < footer_size) {
        UnmapViewOfFile(image);
        CloseHandle(image_mapping);
        CloseHandle(image_file);
        return show_error(L"Signature de fin du contenu introuvable.");
    }

    const size_t footer_offset = image_size - footer_size;
    if (memcmp(image + footer_offset, PAYLOAD_FOOTER, PAYLOAD_FOOTER_LEN) != 0) {
        UnmapViewOfFile(image);
        CloseHandle(image_mapping);
        CloseHandle(image_file);
        return show_error(L"Le contenu ZIP de cet EXE est invalide.");
    }

    uint64_t payload_length = 0;
    memcpy(&payload_length, image + footer_offset + PAYLOAD_FOOTER_LEN, sizeof(payload_length));
    if (payload_length > (uint64_t)SIZE_MAX || payload_length > (uint64_t)footer_offset) {
        UnmapViewOfFile(image);
        CloseHandle(image_mapping);
        CloseHandle(image_file);
        return show_error(L"Taille du contenu embarque invalide.");
    }

    const size_t payload_start = footer_offset - (size_t)payload_length;
    if (payload_length < PAYLOAD_MARKER_LEN + sizeof(uint32_t) ||
        memcmp(image + payload_start, PAYLOAD_MARKER, PAYLOAD_MARKER_LEN) != 0) {
        UnmapViewOfFile(image);
        CloseHandle(image_mapping);
        CloseHandle(image_file);
        return show_error(L"Signature du contenu embarque invalide.");
    }

    size_t offset = payload_start + PAYLOAD_MARKER_LEN;
    if (footer_offset - offset < sizeof(uint32_t)) {
        UnmapViewOfFile(image);
        CloseHandle(image_mapping);
        CloseHandle(image_file);
        return show_error(L"Le contenu embarque est incomplet.");
    }

    uint32_t entry_length = 0;
    memcpy(&entry_length, image + offset, sizeof(entry_length));
    offset += sizeof(entry_length);
    if (!entry_length || entry_length > 32767 ||
        entry_length > footer_offset - offset ||
        footer_offset - offset - entry_length < 22) {
        UnmapViewOfFile(image);
        CloseHandle(image_mapping);
        CloseHandle(image_file);
        return show_error(L"Le fichier de demarrage ou le ZIP est invalide.");
    }

    wchar_t *entry = utf8_to_wide(image + offset, entry_length);
    if (!entry || !safe_relative_entry(entry)) {
        free(entry);
        UnmapViewOfFile(image);
        CloseHandle(image_mapping);
        CloseHandle(image_file);
        return show_error(L"Le chemin du fichier de demarrage est invalide.");
    }
    offset += entry_length;

    const size_t zip_length = footer_offset - offset;
    if (zip_length < 22 || image[offset] != 'P' || image[offset + 1] != 'K') {
        free(entry);
        UnmapViewOfFile(image);
        CloseHandle(image_mapping);
        CloseHandle(image_file);
        return show_error(L"Le contenu embarque n'est pas une archive ZIP.");
    }

    wchar_t temp_directory[MAX_PATH] = {0};
    wchar_t runtime_directory[MAX_PATH] = {0};
    wchar_t app_directory[MAX_PATH] = {0};
    wchar_t zip_path[MAX_PATH] = {0};
    wchar_t script_path[MAX_PATH] = {0};
    if (!create_temp_directory(temp_directory, ARRAYSIZE(temp_directory))) {
        free(entry);
        UnmapViewOfFile(image);
        CloseHandle(image_mapping);
        CloseHandle(image_file);
        return show_error(L"Impossible de creer un dossier temporaire.");
    }

    if (_snwprintf_s(runtime_directory, ARRAYSIZE(runtime_directory), _TRUNCATE, L"%ls\\runtime", temp_directory) < 0 ||
        _snwprintf_s(app_directory, ARRAYSIZE(app_directory), _TRUNCATE, L"%ls\\app", temp_directory) < 0 ||
        !CreateDirectoryW(runtime_directory, NULL) || !CreateDirectoryW(app_directory, NULL) ||
        _snwprintf_s(zip_path, ARRAYSIZE(zip_path), _TRUNCATE, L"%ls\\payload.zip", runtime_directory) < 0 ||
        _snwprintf_s(script_path, ARRAYSIZE(script_path), _TRUNCATE, L"%ls\\extract.ps1", runtime_directory) < 0) {
        free(entry);
        UnmapViewOfFile(image);
        CloseHandle(image_mapping);
        CloseHandle(image_file);
        remove_tree(temp_directory);
        return show_error(L"Impossible de preparer les dossiers temporaires.");
    }

    HANDLE zip_handle = CreateFileW(zip_path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_TEMPORARY, NULL);
    if (zip_handle == INVALID_HANDLE_VALUE || !write_all(zip_handle, image + offset, zip_length)) {
        if (zip_handle != INVALID_HANDLE_VALUE) CloseHandle(zip_handle);
        free(entry);
        UnmapViewOfFile(image);
        CloseHandle(image_mapping);
        CloseHandle(image_file);
        remove_tree(temp_directory);
        return show_error(L"Impossible de preparer le contenu ZIP.");
    }
    CloseHandle(zip_handle);

    if (!write_text_file(script_path, EXTRACT_SCRIPT, sizeof(EXTRACT_SCRIPT) - 1)) {
        free(entry);
        UnmapViewOfFile(image);
        CloseHandle(image_mapping);
        CloseHandle(image_file);
        remove_tree(temp_directory);
        return show_error(L"Impossible de preparer l'extraction.");
    }

    UnmapViewOfFile(image);
    CloseHandle(image_mapping);
    CloseHandle(image_file);

    wchar_t system_directory[MAX_PATH];
    wchar_t powershell_path[MAX_PATH];
    UINT system_length = GetSystemDirectoryW(system_directory, ARRAYSIZE(system_directory));
    if (!system_length || system_length >= ARRAYSIZE(system_directory) ||
        _snwprintf_s(powershell_path, ARRAYSIZE(powershell_path), _TRUNCATE,
                     L"%ls\\WindowsPowerShell\\v1.0\\powershell.exe", system_directory) < 0) {
        free(entry);
        remove_tree(temp_directory);
        return show_error(L"PowerShell Windows est introuvable.");
    }

    wchar_t parameters[MAX_PATH * 4];
    if (_snwprintf_s(parameters, ARRAYSIZE(parameters), _TRUNCATE,
                     L"-NoProfile -NonInteractive -ExecutionPolicy Bypass -File \"%ls\" -ArchivePath \"%ls\" -DestinationPath \"%ls\"",
                     script_path, zip_path, app_directory) < 0) {
        free(entry);
        remove_tree(temp_directory);
        return show_error(L"Parametres d'extraction trop longs.");
    }

    SHELLEXECUTEINFOW extract = {0};
    extract.cbSize = sizeof(extract);
    extract.fMask = SEE_MASK_NOCLOSEPROCESS;
    extract.lpFile = powershell_path;
    extract.lpParameters = parameters;
    extract.nShow = SW_HIDE;

    if (!ShellExecuteExW(&extract) || !extract.hProcess) {
        free(entry);
        remove_tree(temp_directory);
        return show_error(L"Impossible de lancer l'extraction Windows.");
    }

    WaitForSingleObject(extract.hProcess, INFINITE);
    DWORD extract_exit = 1;
    GetExitCodeProcess(extract.hProcess, &extract_exit);
    CloseHandle(extract.hProcess);
    if (extract_exit != 0) {
        free(entry);
        remove_tree(temp_directory);
        return show_error(L"Extraction impossible : archive invalide ou contenant un chemin dangereux.");
    }

    for (wchar_t *cursor = entry; *cursor; ++cursor) {
        if (*cursor == L'/') *cursor = L'\\';
    }

    wchar_t target[MAX_PATH];
    if (_snwprintf_s(target, ARRAYSIZE(target), _TRUNCATE, L"%ls\\%ls", temp_directory, entry) < 0) {
        free(entry);
        remove_tree(temp_directory);
        return show_error(L"Chemin du fichier de demarrage trop long.");
    }
    free(entry);

    DWORD attributes = GetFileAttributesW(target);
    if (attributes == INVALID_FILE_ATTRIBUTES || (attributes & FILE_ATTRIBUTE_DIRECTORY)) {
        remove_tree(temp_directory);
        return show_error(L"Le fichier de demarrage choisi est absent du ZIP.");
    }

    SHELLEXECUTEINFOW launch = {0};
    launch.cbSize = sizeof(launch);
    launch.fMask = SEE_MASK_NOCLOSEPROCESS;
    launch.lpVerb = L"open";
    launch.lpFile = target;
    launch.lpDirectory = app_directory;
    launch.nShow = SW_SHOWNORMAL;

    if (!ShellExecuteExW(&launch)) {
        remove_tree(temp_directory);
        return show_error(L"Windows n'a pas pu ouvrir le fichier de demarrage.");
    }

    const wchar_t *extension = wcsrchr(target, L'.');
    int wait_for_cleanup = extension &&
        (_wcsicmp(extension, L".exe") == 0 ||
         _wcsicmp(extension, L".bat") == 0 ||
         _wcsicmp(extension, L".cmd") == 0);

    if (wait_for_cleanup && launch.hProcess) {
        WaitForSingleObject(launch.hProcess, INFINITE);
        CloseHandle(launch.hProcess);
        remove_tree(temp_directory);
    } else if (launch.hProcess) {
        CloseHandle(launch.hProcess);
    }

    return 0;
}
