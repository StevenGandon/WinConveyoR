#ifdef _WIN32

    #define COBJMACROS

    #include "integration_backend.h"
    #include "file_utils.h"
    #include "str_utils.h"
    #include "wcr_event_internal.h"

    #include <errno.h>
    #include <stdio.h>
    #include <stdlib.h>
    #include <string.h>

    #include <objbase.h>
    #include <shlobj.h>
    #include <winsvc.h>

    #define ENVIRONMENT_KEY    "Environment"
    #define PATH_VALUE         "Path"
    #define PATH_SEPARATOR     ";"
    #define SHORTCUT_EXT       ".lnk"
    #define LAUNCHER_EXT       ".cmd"
    #define DWORD_TEXT_MAX     16
    #define NUMBER_TEXT_MAX    24
    #define BROADCAST_TIMEOUT  2000    /* ms, for programs that do not answer */
    #define SERVICE_STOP_TRIES 50
    #define SERVICE_STOP_DELAY 100     /* ms */

static int report_win(const struct integration_ctx_s *ctx, const char *what, const char *name, DWORD code)
{
    char text[256] = "";

    (void)FormatMessageA(FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS, NULL, code, 0,
                         text, sizeof(text), NULL);
    text[strcspn(text, "\r\n")] = '\0';
    wcr_emit(ctx->state, WCR_EVENT_ERROR, "[ERROR] integration: cannot create %s '%s': %s (code %lu)",
             what, name, text, (unsigned long)code);
    errno = 0;
    return -1;
}

/* ── Registry values ─────────────────────────────────────────────────────── */

/* reads a string or DWORD value as text; NULL if absent. Sets *type when found */
/* type is left as it is when there is no value */
static char *read_value(HKEY key, const char *name, DWORD *type)
{
    DWORD size = 0;
    DWORD number = 0;
    DWORD found = REG_NONE;
    char *text;

    if (RegQueryValueExA(key, name, NULL, &found, NULL, &size) != ERROR_SUCCESS)
        return NULL;
    *type = found;
    if (*type == REG_DWORD) {
        size = sizeof(number);
        text = (char *)malloc(DWORD_TEXT_MAX);
        if (text && RegQueryValueExA(key, name, NULL, type, (BYTE *)&number, &size) == ERROR_SUCCESS)
            (void)snprintf(text, DWORD_TEXT_MAX, "%lu", (unsigned long)number);
        return text;
    }
    if (*type != REG_SZ && *type != REG_EXPAND_SZ)
        return NULL;
    text = (char *)calloc((size_t)size + 1, 1);
    if (text && RegQueryValueExA(key, name, NULL, type, (BYTE *)text, &size) != ERROR_SUCCESS) {
        free(text);
        return NULL;
    }
    return text;
}

static LSTATUS write_value(HKEY key, const char *name, DWORD type, const char *text)
{
    DWORD number;

    if (type == REG_DWORD) {
        number = (DWORD)strtoul(text, NULL, 0);
        return RegSetValueExA(key, name, 0, REG_DWORD, (const BYTE *)&number, sizeof(number));
    }
    return RegSetValueExA(key, name, 0, type, (const BYTE *)text, (DWORD)strlen(text) + 1);
}

static const char *type_name(DWORD type)
{
    if (type == REG_DWORD)
        return REGISTRY_DWORD;
    return type == REG_EXPAND_SZ ? REGISTRY_EXPAND : REGISTRY_STRING;
}

static DWORD type_code(const char *name)
{
    if (strcmp(name, REGISTRY_DWORD) == 0)
        return REG_DWORD;
    return strcmp(name, REGISTRY_EXPAND) == 0 ? REG_EXPAND_SZ : REG_SZ;
}

/* "HKCU\Software\..." -> root handle + rest of the path */
static HKEY split_root(const char *key, const char **subkey)
{
    static const struct {
        const char *name;
        HKEY root;
    } roots[] = {
        {"HKCU", HKEY_CURRENT_USER},
        {"HKEY_CURRENT_USER", HKEY_CURRENT_USER},
        {"HKLM", HKEY_LOCAL_MACHINE},
        {"HKEY_LOCAL_MACHINE", HKEY_LOCAL_MACHINE},
        {"HKCR", HKEY_CLASSES_ROOT},
        {"HKEY_CLASSES_ROOT", HKEY_CLASSES_ROOT},
    };
    size_t len = strcspn(key, "\\");
    size_t i;

    if (key[len] != '\\' || !key[len + 1])
        return NULL;
    *subkey = key + len + 1;
    for (i = 0; i < sizeof(roots) / sizeof(roots[0]); i++) {
        if (strlen(roots[i].name) == len && _strnicmp(roots[i].name, key, len) == 0)
            return roots[i].root;
    }
    return NULL;
}

/* length of the part of the path that already exists: the rest is ours to delete */
static size_t existing_length(HKEY root, const char *subkey)
{
    char path[PATH_BUFFER_SIZE];
    size_t len = strlen(subkey);
    HKEY key;

    (void)snprintf(path, sizeof(path), "%s", subkey);
    while (len > 0) {
        if (RegOpenKeyExA(root, path, 0, KEY_READ, &key) == ERROR_SUCCESS) {
            RegCloseKey(key);
            return len;
        }
        while (len > 0 && path[len - 1] != '\\')
            len--;
        if (len > 0)
            len--;
        path[len] = '\0';
    }
    return 0;
}

int backend_registry(const struct integration_ctx_s *ctx, const char *key, const char *name,
                     const char *type, const char *value)
{
    char existing[NUMBER_TEXT_MAX];
    const char *subkey = NULL;
    HKEY root = split_root(key, &subkey);
    HKEY handle;
    DWORD old_type = REG_SZ;
    LSTATUS status;
    char *old;
    long number;
    int rc;

    if (!root || (strcmp(type, REGISTRY_DWORD) == 0 && parse_long(value, 0, LONG_MAX, &number) != 0)) {
        wcr_emit(ctx->state, WCR_EVENT_ERROR, "[ERROR] integration: invalid registry value %s\\%s=%s", key, name, value);
        errno = 0;
        return -1;
    }
    (void)snprintf(existing, sizeof(existing), "%zu", existing_length(root, subkey));
    status = RegCreateKeyExA(root, subkey, 0, NULL, 0, KEY_READ | KEY_WRITE, NULL, &handle, NULL);
    if (status != ERROR_SUCCESS)
        return report_win(ctx, "registry key", key, (DWORD)status);

    old = read_value(handle, name, &old_type);
    status = write_value(handle, name, type_code(type), value);
    RegCloseKey(handle);
    if (status == ERROR_SUCCESS) {
        wcr_emit(ctx->state, WCR_EVENT_INFO, "[INFO] integration: registry %s\\%s=%s", key, name, value);
        rc = journal_append(ctx, INTEGRATION_REGISTRY, key, name, type, value, existing,
                            old ? type_name(old_type) : "", old ? old : "", NULL);
    } else {
        rc = report_win(ctx, "registry value", name, (DWORD)status);
    }
    free(old);
    return rc;
}

/* deletes the key, then its parents, as long as they are empty and were created by the package */
static void delete_created_keys(HKEY root, const char *subkey, size_t existing)
{
    char path[PATH_BUFFER_SIZE];
    size_t len;
    DWORD subkeys = 1;
    DWORD values = 1;
    HKEY key;

    (void)snprintf(path, sizeof(path), "%s", subkey);
    for (len = strlen(path); len > existing;) {
        if (RegOpenKeyExA(root, path, 0, KEY_READ, &key) != ERROR_SUCCESS)
            return;
        (void)RegQueryInfoKeyA(key, NULL, NULL, NULL, &subkeys, NULL, NULL, &values, NULL, NULL, NULL, NULL);
        RegCloseKey(key);
        if (subkeys > 0 || values > 0 || RegDeleteKeyA(root, path) != ERROR_SUCCESS)
            return;
        while (len > 0 && path[len - 1] != '\\')
            len--;
        if (len > 0)
            len--;
        path[len] = '\0';
    }
}

/* puts the previous value back, unless the user changed ours in the meantime */
static int restore_value(HKEY key, const char *name, const char *ours, const char *old_type, const char *old)
{
    DWORD type = REG_SZ;
    char *current = read_value(key, name, &type);
    LSTATUS status = ERROR_SUCCESS;

    if (current && strcmp(current, ours) == 0)
        status = *old_type ? write_value(key, name, type_code(old_type), old) : RegDeleteValueA(key, name);
    free(current);
    return status == ERROR_SUCCESS ? 0 : -1;
}

/* registry <key> <name> <type> <value> <existing length> <old type> <old value> */
static int revert_registry(char *const fields[])
{
    const char *subkey = NULL;
    HKEY root = split_root(fields[1], &subkey);
    HKEY key;
    long existing = 0;
    LSTATUS status;
    int rc;

    if (!root)
        return -1;
    status = RegOpenKeyExA(root, subkey, 0, KEY_READ | KEY_WRITE, &key);
    if (status == ERROR_FILE_NOT_FOUND)
        return 0;
    if (status != ERROR_SUCCESS)
        return -1;
    rc = restore_value(key, fields[2], fields[4], fields[6], fields[7]);
    RegCloseKey(key);
    if (parse_long(fields[5], 0, PATH_BUFFER_SIZE, &existing) == 0)
        delete_created_keys(root, subkey, (size_t)existing);
    return rc;
}

/* ── Environment: HKCU\Environment, what the system settings show ────────── */

static LSTATUS open_environment(HKEY *key)
{
    return RegCreateKeyExA(HKEY_CURRENT_USER, ENVIRONMENT_KEY, 0, NULL, 0, KEY_READ | KEY_WRITE, NULL, key, NULL);
}

int backend_env(const struct integration_ctx_s *ctx, const char *name, const char *value)
{
    HKEY key;
    DWORD old_type = REG_SZ;
    LSTATUS status = open_environment(&key);
    char *old;
    int rc;

    if (status != ERROR_SUCCESS)
        return report_win(ctx, "variable", name, (DWORD)status);
    old = read_value(key, name, &old_type);
    status = write_value(key, name, strchr(value, '%') ? REG_EXPAND_SZ : REG_SZ, value);
    RegCloseKey(key);
    if (status == ERROR_SUCCESS)
        rc = journal_append(ctx, INTEGRATION_ENV, name, value, old ? type_name(old_type) : "", old ? old : "", NULL);
    else
        rc = report_win(ctx, "variable", name, (DWORD)status);
    free(old);
    backend_notify();
    return rc;
}

/* env <name> <value> <old type> <old value> */
static int revert_env(char *const fields[])
{
    HKEY key;
    int rc;

    if (open_environment(&key) != ERROR_SUCCESS)
        return -1;
    rc = restore_value(key, fields[1], fields[2], fields[3], fields[4]);
    RegCloseKey(key);
    return rc;
}

/* copies the PATH without the given entry; *found tells if it was there */
static char *path_without(const char *path, const char *entry, int *found)
{
    size_t entry_len = strlen(entry);
    char *out = (char *)malloc(strlen(path) + 1);
    size_t len = 0;
    size_t part;

    *found = 0;
    if (!out)
        return NULL;
    while (*path) {
        part = strcspn(path, PATH_SEPARATOR);
        if (part == entry_len && _strnicmp(path, entry, part) == 0) {
            *found = 1;
        } else if (part > 0) {
            if (len > 0)
                out[len++] = PATH_SEPARATOR[0];
            memcpy(out + len, path, part);
            len += part;
        }
        path += part;
        path += *path != '\0';
    }
    out[len] = '\0';
    return out;
}

/* the active version comes first, one installed beside it only completes the PATH */
static LSTATUS extend_path(HKEY key, DWORD type, const char *path, const char *entry, int last)
{
    size_t size = strlen(path) + strlen(entry) + sizeof(PATH_SEPARATOR);
    char *joined = (char *)malloc(size);
    LSTATUS status;

    if (!joined)
        return ERROR_OUTOFMEMORY;
    (void)snprintf(joined, size, "%s%s%s", last ? path : entry, *path ? PATH_SEPARATOR : "", last ? entry : path);
    status = write_value(key, PATH_VALUE, type, joined);
    free(joined);
    return status;
}

/* "C:/Users/me/bin" -> "C:\Users\me\bin" */
static void to_backslashes(char *path)
{
    for (; *path; path++) {
        if (*path == '/')
            *path = '\\';
    }
}

int backend_path_add(const struct integration_ctx_s *ctx, const char *path)
{
    char entry[PATH_BUFFER_SIZE];
    HKEY key;
    DWORD type = REG_EXPAND_SZ;
    LSTATUS status = open_environment(&key);
    char *current;
    char *others;
    int present = 0;

    if (status != ERROR_SUCCESS)
        return report_win(ctx, "PATH entry", path, (DWORD)status);
    (void)snprintf(entry, sizeof(entry), "%s", path);
    to_backslashes(entry);

    current = read_value(key, PATH_VALUE, &type);
    others = path_without(current ? current : "", entry, &present);
    if (!others)
        status = ERROR_OUTOFMEMORY;
    else if (!present)
        status = extend_path(key, type, current ? current : "", entry, ctx->side_by_side);
    free(others);
    free(current);
    RegCloseKey(key);

    if (status != ERROR_SUCCESS)
        return report_win(ctx, "PATH entry", entry, (DWORD)status);
    if (present && !is_claimed(ctx, INTEGRATION_PATH, entry, NULL))
        return 0;           /* added by the user: not ours to remove */
    backend_notify();
    return journal_append(ctx, INTEGRATION_PATH, entry, NULL);
}

static int revert_path(const struct integration_ctx_s *ctx, const char *entry)
{
    HKEY key;
    DWORD type = REG_EXPAND_SZ;
    LSTATUS status = ERROR_SUCCESS;
    char *current;
    char *others;
    int present = 0;

    if (is_claimed(ctx, INTEGRATION_PATH, entry, NULL))
        return 0;           /* still used by another package */
    if (open_environment(&key) != ERROR_SUCCESS)
        return -1;
    current = read_value(key, PATH_VALUE, &type);
    others = path_without(current ? current : "", entry, &present);
    if (others && present)
        status = write_value(key, PATH_VALUE, type, others);
    free(others);
    free(current);
    RegCloseKey(key);
    return status == ERROR_SUCCESS ? 0 : -1;
}

void backend_notify(void)
{
    DWORD_PTR result;

    /* new terminals get the variables without logging out */
    (void)SendMessageTimeoutA(HWND_BROADCAST, WM_SETTINGCHANGE, 0, (LPARAM)ENVIRONMENT_KEY,
                              SMTO_ABORTIFHUNG, BROADCAST_TIMEOUT, &result);
}

/* ── Shortcuts (.lnk) ────────────────────────────────────────────────────── */

static HRESULT fill_link(IShellLinkA *link, const struct shortcut_s *shortcut)
{
    char target[PATH_BUFFER_SIZE];
    char icon[PATH_BUFFER_SIZE];
    char dir[PATH_BUFFER_SIZE];
    char *slash;
    HRESULT hr;

    (void)snprintf(target, sizeof(target), "%s", shortcut->target);
    (void)snprintf(icon, sizeof(icon), "%s", shortcut->icon);
    to_backslashes(target);
    to_backslashes(icon);
    (void)snprintf(dir, sizeof(dir), "%s", target);
    slash = strrchr(dir, '\\');
    if (slash)
        *slash = '\0';

    hr = IShellLinkA_SetPath(link, target);
    if (SUCCEEDED(hr))
        hr = IShellLinkA_SetArguments(link, shortcut->args);
    if (SUCCEEDED(hr) && slash)
        hr = IShellLinkA_SetWorkingDirectory(link, dir);
    if (SUCCEEDED(hr) && *icon)
        hr = IShellLinkA_SetIconLocation(link, icon, 0);
    return hr;
}

static HRESULT save_link(IShellLinkA *link, const char *path)
{
    WCHAR wide[PATH_BUFFER_SIZE];
    IPersistFile *file = NULL;
    HRESULT hr;

    if (MultiByteToWideChar(CP_ACP, 0, path, -1, wide, PATH_BUFFER_SIZE) == 0)
        return E_INVALIDARG;
    hr = IShellLinkA_QueryInterface(link, &IID_IPersistFile, (void **)&file);
    if (FAILED(hr))
        return hr;
    hr = IPersistFile_Save(file, wide, TRUE);
    IPersistFile_Release(file);
    return hr;
}

static HRESULT create_link(const char *path, const struct shortcut_s *shortcut)
{
    IShellLinkA *link = NULL;
    HRESULT init = CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    HRESULT hr = CoCreateInstance(&CLSID_ShellLink, NULL, CLSCTX_INPROC_SERVER, &IID_IShellLinkA, (void **)&link);

    if (SUCCEEDED(hr)) {
        hr = fill_link(link, shortcut);
        if (SUCCEEDED(hr))
            hr = save_link(link, path);
        IShellLinkA_Release(link);
    }
    if (SUCCEEDED(init))
        CoUninitialize();
    return hr;
}

int backend_shortcut(const struct integration_ctx_s *ctx, const struct shortcut_s *shortcut)
{
    int folder = strcmp(shortcut->location, SHORTCUT_DESKTOP) == 0 ? CSIDL_DESKTOPDIRECTORY : CSIDL_PROGRAMS;
    char dir[MAX_PATH];
    char path[PATH_BUFFER_SIZE];
    HRESULT hr;

    if (SHGetFolderPathA(NULL, folder | CSIDL_FLAG_CREATE, NULL, SHGFP_TYPE_CURRENT, dir) != S_OK)
        return report_win(ctx, "shortcut", shortcut->name, GetLastError());
    (void)snprintf(path, sizeof(path), "%s\\%s%s", dir, shortcut->name, SHORTCUT_EXT);
    if (path_exists(path)) {
        wcr_emit(ctx->state, WCR_EVENT_WARNING, "[WARNING] integration: shortcut %s already exists, kept as is", path);
        return 0;
    }
    hr = create_link(path, shortcut);
    if (FAILED(hr))
        return report_win(ctx, "shortcut", path, (DWORD)hr);
    wcr_emit(ctx->state, WCR_EVENT_INFO, "[INFO] integration: shortcut %s created", path);
    return journal_append(ctx, INTEGRATION_SHORTCUT, path, NULL);
}

/* ── Services ────────────────────────────────────────────────────────────── */

static SC_HANDLE open_manager(const struct integration_ctx_s *ctx, const char *name, DWORD access)
{
    SC_HANDLE manager = OpenSCManagerA(NULL, NULL, access);

    if (!manager && GetLastError() == ERROR_ACCESS_DENIED)
        wcr_emit(ctx->state, WCR_EVENT_ERROR,
                 "[ERROR] integration: service '%s' needs administrator rights, run wcr from an administrator terminal", name);
    else if (!manager)
        (void)report_win(ctx, "service", name, GetLastError());
    errno = 0;
    return manager;
}

int backend_service(const struct integration_ctx_s *ctx, const char *name, const char *command,
                    const char *description)
{
    SC_HANDLE manager = open_manager(ctx, name, SC_MANAGER_CREATE_SERVICE);
    SERVICE_DESCRIPTIONA info = {(char *)description};
    SC_HANDLE service;
    int rc;

    if (!manager)
        return -1;
    service = CreateServiceA(manager, name, name, SERVICE_ALL_ACCESS, SERVICE_WIN32_OWN_PROCESS,
                             SERVICE_AUTO_START, SERVICE_ERROR_NORMAL, command, NULL, NULL, NULL, NULL, NULL);
    if (!service) {
        rc = report_win(ctx, "service", name, GetLastError());
        CloseServiceHandle(manager);
        return rc;
    }
    rc = journal_append(ctx, INTEGRATION_SERVICE, name, NULL);
    if (*description)
        (void)ChangeServiceConfig2A(service, SERVICE_CONFIG_DESCRIPTION, &info);
    if (StartServiceA(service, 0, NULL))
        wcr_emit(ctx->state, WCR_EVENT_INFO, "[INFO] integration: service '%s' started", name);
    else
        wcr_emit(ctx->state, WCR_EVENT_WARNING, "[WARNING] integration: service '%s' created but not started (code %lu)",
                 name, (unsigned long)GetLastError());
    CloseServiceHandle(service);
    CloseServiceHandle(manager);
    return rc;
}

/* its files cannot be deleted while it runs */
static void stop_service(SC_HANDLE service)
{
    SERVICE_STATUS status;
    int i;

    if (!ControlService(service, SERVICE_CONTROL_STOP, &status))
        return;
    for (i = 0; i < SERVICE_STOP_TRIES; i++) {
        if (!QueryServiceStatus(service, &status) || status.dwCurrentState == SERVICE_STOPPED)
            return;
        Sleep(SERVICE_STOP_DELAY);
    }
}

static int revert_service(const struct integration_ctx_s *ctx, const char *name)
{
    SC_HANDLE manager = open_manager(ctx, name, SC_MANAGER_CONNECT);
    SC_HANDLE service;
    int rc = 0;

    if (!manager)
        return -1;
    service = OpenServiceA(manager, name, SERVICE_ALL_ACCESS);
    if (service) {
        stop_service(service);
        rc = DeleteService(service) ? 0 : -1;
        CloseServiceHandle(service);
    } else if (GetLastError() != ERROR_SERVICE_DOES_NOT_EXIST) {
        rc = -1;
    }
    CloseServiceHandle(manager);
    return rc;
}

/* ── Versioned commands: <bin>\<program>-<version>.cmd ───────────────────── */

static int is_program(const char *file)
{
    const char *ext = strrchr(file, '.');

    return ext && (str_iequal(ext, ".exe") || str_iequal(ext, ".cmd") || str_iequal(ext, ".bat"));
}

struct launchers_s {
    const struct integration_ctx_s *ctx;
    const char *bin_dir;
};

static int make_launcher(const char *target_dir, const char *file, void *data)
{
    const struct launchers_s *launchers = data;
    const struct integration_ctx_s *ctx = launchers->ctx;
    char path[PATH_BUFFER_SIZE];
    char target[PATH_BUFFER_SIZE];
    int stem;
    int n;
    FILE *fp;

    if (!is_program(file))
        return 0;
    stem = (int)(strrchr(file, '.') - file);
    n = snprintf(path, sizeof(path), "%s\\%.*s-%s%s", launchers->bin_dir, stem, file, ctx->version, LAUNCHER_EXT);
    if (n < 0 || (size_t)n >= sizeof(path) || join_path(target, sizeof(target), target_dir, file) != 0)
        return -1;
    to_backslashes(path);
    to_backslashes(target);
    fp = path_exists(path) ? NULL : fopen(path, "w");
    if (!fp) {
        wcr_emit(ctx->state, WCR_EVENT_WARNING, "[WARNING] integration: cannot create the command %s", path);
        return 0;
    }
    (void)fprintf(fp, "@\"%s\" %%*\n", target);
    if (close_written(fp) != 0)
        return -1;
    wcr_emit(ctx->state, WCR_EVENT_INFO, "[INFO] integration: command %.*s-%s available", stem, file, ctx->version);
    return journal_append(ctx, INTEGRATION_LAUNCHER, path, NULL);
}

int backend_launchers(const struct integration_ctx_s *ctx, const char *bin_dir, const char *target_dir)
{
    struct launchers_s launchers = {ctx, bin_dir};

    return path_exists(target_dir) ? visit_dir(target_dir, make_launcher, &launchers) : 0;
}

/* ── Revert ──────────────────────────────────────────────────────────────── */

int backend_revert(const struct integration_ctx_s *ctx, char *const fields[], size_t count)
{
    const char *kind = fields[0];

    if (strcmp(kind, INTEGRATION_ENV) == 0 && count >= 5)
        return revert_env(fields);
    if (strcmp(kind, INTEGRATION_PATH) == 0)
        return revert_path(ctx, fields[1]);
    if (strcmp(kind, INTEGRATION_REGISTRY) == 0 && count >= 8)
        return revert_registry(fields);
    if (strcmp(kind, INTEGRATION_SERVICE) == 0)
        return revert_service(ctx, fields[1]);
    if (strcmp(kind, INTEGRATION_SHORTCUT) == 0 || strcmp(kind, INTEGRATION_LAUNCHER) == 0)
        return (DeleteFileA(fields[1]) || GetLastError() == ERROR_FILE_NOT_FOUND) ? 0 : -1;
    return 0;
}

#else
typedef int integration_win_unused;     /* an empty translation unit is not valid C */
#endif
