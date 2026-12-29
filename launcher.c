#define UNICODE
#define _UNICODE
#include <windows.h>
#include <shellapi.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const unsigned char MARKER[] = "\n--ZIP2EXE-PAYLOAD-V2--\n";
static const size_t MARKER_LEN = sizeof(MARKER) - 1;

static int fail(const wchar_t *message) {
    MessageBoxW(NULL, message, L"Zip2Exe", MB_ICONERROR | MB_OK);
    return 1;
}

static wchar_t *utf8_to_wide(const unsigned char *data, DWORD len) {
    int count = MultiByteToWideChar(CP_UTF8, 0, (LPCCH)data, (int)len, NULL, 0);
    if (count <= 0) return NULL;
    wchar_t *out = (wchar_t *)calloc((size_t)count + 1, sizeof(wchar_t));
    if (!out) return NULL;
    MultiByteToWideChar(CP_UTF8, 0, (LPCCH)data, (int)len, out, count);
    return out;
}

static int read_file(unsigned char **out, size_t *size) {
    wchar_t exe[MAX_PATH];
    DWORD n = GetModuleFileNameW(NULL, exe, MAX_PATH);
    if (!n || n >= MAX_PATH) return 0;
    HANDLE h = CreateFileW(exe, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (h == INVALID_HANDLE_VALUE) return 0;
    LARGE_INTEGER li;
    if (!GetFileSizeEx(h, &li) || li.QuadPart <= 0 || (uint64_t)li.QuadPart > SIZE_MAX) {
        CloseHandle(h); return 0;
    }
    *size = (size_t)li.QuadPart;
    *out = (unsigned char *)malloc(*size);
    if (!*out) { CloseHandle(h); return 0; }
    DWORD read = 0;
    BOOL ok = ReadFile(h, *out, (DWORD)*size, &read, NULL);
    CloseHandle(h);
    if (!ok || read != *size) { free(*out); *out = NULL; return 0; }
    return 1;
}

static unsigned char *find_marker(unsigned char *data, size_t size) {
    if (size < MARKER_LEN) return NULL;
    for (size_t i = size - MARKER_LEN + 1; i-- > 0;) {
        if (memcmp(data + i, MARKER, MARKER_LEN) == 0) return data + i;
        if (i == 0) break;
    }
    return NULL;
}

static int safe_entry(const wchar_t *entry) {
    if (!entry || !entry[0] || entry[0] == L'\\' || entry[0] == L'/') return 0;
    if (entry[1] == L':') return 0;
    const wchar_t *p = entry;
    while (*p) {
        const wchar_t *start = p;
        while (*p && *p != L'\\' && *p != L'/') p++;
        size_t len = (size_t)(p - start);
        if (len == 2 && start[0] == L'.' && start[1] == L'.') return 0;
        if (*p) p++;
    }
    return 1;
}

static int write_all(HANDLE h, const unsigned char *data, size_t size) {
    while (size) {
        DWORD chunk = size > 1u << 20 ? 1u << 20 : (DWORD)size;
        DWORD written = 0;
        if (!WriteFile(h, data, chunk, &written, NULL) || written != chunk) return 0;
        data += written;
        size -= written;
    }
    return 1;
}

int WINAPI wWinMain(HINSTANCE hInstance, HINSTANCE hPrev, PWSTR lpCmdLine, int nCmdShow) {
    (void)hInstance; (void)hPrev; (void)lpCmdLine; (void)nCmdShow;

    unsigned char *data = NULL;
    size_t size = 0;
    if (!read_file(&data, &size)) return fail(L"Impossible de lire l'EXE Zip2Exe.");

    unsigned char *marker = find_marker(data, size);
    if (!marker) { free(data); return fail(L"Payload ZIP introuvable."); }

    size_t header = (size_t)(marker - data) + MARKER_LEN;
    if (size < header + 4) { free(data); return fail(L"Payload incomplet."); }

    uint32_t entry_len = 0;
    memcpy(&entry_len, data + header, 4);
    header += 4;
    if (entry_len == 0 || entry_len > 32767 || size < header + entry_len) {
        free(data); return fail(L"Point d'entrée invalide.");
    }

    wchar_t *entry = utf8_to_wide(data + header, entry_len);
    if (!entry || !safe_entry(entry)) {
        free(entry); free(data); return fail(L"Point d'entrée invalide.");
    }
    header += entry_len;

    if (size <= header || data[header] != 'P' || data[header + 1] != 'K') {
        free(entry); free(data); return fail(L"Archive ZIP invalide.");
    }

    wchar_t tempBase[MAX_PATH];
    if (!GetTempPathW(MAX_PATH, tempBase)) {
        free(entry); free(data); return fail(L"Impossible de trouver le dossier temporaire.");
    }
    wchar_t tempDir[MAX_PATH];
    if (!GetTempFileNameW(tempBase, L"Z2E", 0, tempDir)) {
        free(entry); free(data); return fail(L"Impossible de créer le dossier temporaire.");
    }
    DeleteFileW(tempDir);
    if (!CreateDirectoryW(tempDir, NULL)) {
        free(entry); free(data); return fail(L"Impossible de créer le dossier temporaire.");
    }

    wchar_t zipPath[MAX_PATH];
    wchar_t commandPath[MAX_PATH];
    _snwprintf(zipPath, MAX_PATH, L"%s\\payload.zip", tempDir);
    _snwprintf(commandPath, MAX_PATH, L"%s\\extract.ps1", tempDir);

    HANDLE hz = CreateFileW(zipPath, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_TEMPORARY, NULL);
    if (hz == INVALID_HANDLE_VALUE || !write_all(hz, data + header, size - header)) {
        if (hz != INVALID_HANDLE_VALUE) CloseHandle(hz);
        free(entry); free(data); return fail(L"Impossible d'écrire le ZIP temporaire.");
    }
    CloseHandle(hz);

    HANDLE hs = CreateFileW(commandPath, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_TEMPORARY, NULL);
    if (hs == INVALID_HANDLE_VALUE) {
        free(entry); free(data); return fail(L"Impossible de préparer l'extraction.");
    }

    const char *script =
        "$ErrorActionPreference='Stop'; "
        "Expand-Archive -LiteralPath '%ZIP%' -DestinationPath '%DIR%' -Force";
    char scriptUtf8[4096];
    char zipUtf8[MAX_PATH * 2];
    char dirUtf8[MAX_PATH * 2];
    WideCharToMultiByte(CP_UTF8, 0, zipPath, -1, zipUtf8, sizeof(zipUtf8), NULL, NULL);
    WideCharToMultiByte(CP_UTF8, 0, tempDir, -1, dirUtf8, sizeof(dirUtf8), NULL, NULL);
    _snprintf(scriptUtf8, sizeof(scriptUtf8), "%s", script);
    char *p = strstr(scriptUtf8, "%ZIP%");
    if (p) {
        char tmp[4096];
        _snprintf(tmp, sizeof(tmp), "%.*s%s%s", (int)(p-scriptUtf8), scriptUtf8, zipUtf8, p+5);
        _snprintf(scriptUtf8, sizeof(scriptUtf8), "%s", tmp);
    }
    p = strstr(scriptUtf8, "%DIR%");
    if (p) {
        char tmp[4096];
        _snprintf(tmp, sizeof(tmp), "%.*s%s%s", (int)(p-scriptUtf8), scriptUtf8, dirUtf8, p+5);
        _snprintf(scriptUtf8, sizeof(scriptUtf8), "%s", tmp);
    }
    write_all(hs, (const unsigned char *)scriptUtf8, strlen(scriptUtf8));
    CloseHandle(hs);

    wchar_t psCommand[MAX_PATH * 4];
    _snwprintf(psCommand, sizeof(psCommand)/sizeof(wchar_t),
        L"-NoProfile -ExecutionPolicy Bypass -File "%s"", commandPath);

    SHELLEXECUTEINFOW sei = {0};
    sei.cbSize = sizeof(sei);
    sei.fMask = SEE_MASK_NOCLOSEPROCESS;
    sei.lpFile = L"powershell.exe";
    sei.lpParameters = psCommand;
    sei.nShow = SW_HIDE;
    if (!ShellExecuteExW(&sei)) {
        free(entry); free(data); return fail(L"Impossible d'extraire le ZIP.");
    }
    WaitForSingleObject(sei.hProcess, INFINITE);
    CloseHandle(sei.hProcess);

    wchar_t target[MAX_PATH];
    _snwprintf(target, MAX_PATH, L"%s\\%s", tempDir, entry);
    free(entry);
    free(data);

    SHELLEXECUTEINFOW run = {0};
    run.cbSize = sizeof(run);
    run.fMask = SEE_MASK_NOCLOSEPROCESS;
    run.lpFile = target;
    run.lpDirectory = tempDir;
    run.nShow = SW_SHOWNORMAL;
    if (!ShellExecuteExW(&run)) return fail(L"Impossible de lancer le fichier choisi.");
    if (run.hProcess) CloseHandle(run.hProcess);
    return 0;
}
