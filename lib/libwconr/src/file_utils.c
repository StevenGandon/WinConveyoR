#include "file_utils.h"
#include "wcr_event_internal.h"
#include "process.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
#include <openssl/sha.h>
#include <sys/stat.h>
#include <sys/types.h>

#ifdef _WIN32
    #include <windows.h>
    #include <direct.h>
    #define MKDIR(p) _mkdir(p)
#else
    #include <dirent.h>
    #include <unistd.h>
    #define MKDIR(p) mkdir(p, 0755)
#endif

static int is_directory(const char *path)
{
    struct stat st;

    return stat(path, &st) == 0 && S_ISDIR(st.st_mode);
}

int close_written(FILE *fp)
{
    int failed = ferror(fp);

    return fclose(fp) != 0 || failed ? -1 : 0;
}

int path_exists(const char *path)
{
    struct stat st;

    return stat(path, &st) == 0;
}

int mkdir_p(const char *path)
{
    char tmp[PATH_BUFFER_SIZE];
    char *p;
    size_t len;

    len = strlen(path);
    if (len >= sizeof(tmp)) {
        return -1;
    }
    memcpy(tmp, path, len + 1);

    for (p = tmp + 1; *p; p++) {
        if (*p == '/' || *p == '\\') {
            char saved = *p;
            *p = '\0';
            (void)MKDIR(tmp);
            *p = saved;
        }
    }
    if (MKDIR(tmp) != 0 && !is_directory(tmp))
        return -1;
    return 0;
}

int join_path(char *out, size_t size, const char *a, const char *b)
{
    int n = snprintf(out, size, "%s/%s", a, b);

    return (n < 0 || (size_t)n >= size) ? -1 : 0;
}

#ifdef _WIN32

int visit_dir(const char *path, dir_visitor_t visit, void *data)
{
    WIN32_FIND_DATAA entry;
    HANDLE handle;
    char pattern[PATH_BUFFER_SIZE];
    int rc = 0;

    if (join_path(pattern, sizeof(pattern), path, "*") != 0)
        return -1;
    handle = FindFirstFileA(pattern, &entry);
    if (handle == INVALID_HANDLE_VALUE)
        return -1;
    do {
        if (strcmp(entry.cFileName, ".") != 0 && strcmp(entry.cFileName, "..") != 0)
            rc = visit(path, entry.cFileName, data);
    } while (rc == 0 && FindNextFileA(handle, &entry));
    FindClose(handle);
    return rc;
}

static int is_real_directory(const char *path)
{
    DWORD attrs = GetFileAttributesA(path);

    return attrs != INVALID_FILE_ATTRIBUTES && (attrs & FILE_ATTRIBUTE_DIRECTORY)
        && !(attrs & FILE_ATTRIBUTE_REPARSE_POINT);
}

static int remove_entry(const char *path)
{
    DWORD attrs = GetFileAttributesA(path);

    if (attrs == INVALID_FILE_ATTRIBUTES)
        return -1;
    if (attrs & FILE_ATTRIBUTE_READONLY)
        (void)SetFileAttributesA(path, attrs & ~(DWORD)FILE_ATTRIBUTE_READONLY);
    return ((attrs & FILE_ATTRIBUTE_DIRECTORY) ? RemoveDirectoryA(path) : DeleteFileA(path)) ? 0 : -1;
}

#else

int visit_dir(const char *path, dir_visitor_t visit, void *data)
{
    struct dirent *entry;
    DIR *dir = opendir(path);
    int rc = 0;

    if (!dir)
        return -1;
    while (rc == 0 && (entry = readdir(dir)) != NULL) {
        if (strcmp(entry->d_name, ".") != 0 && strcmp(entry->d_name, "..") != 0)
            rc = visit(path, entry->d_name, data);
    }
    closedir(dir);
    return rc;
}

static int is_real_directory(const char *path)
{
    struct stat st;

    return lstat(path, &st) == 0 && S_ISDIR(st.st_mode);
}

static int remove_entry(const char *path)
{
    return remove(path);
}

#endif

static int remove_child(const char *dir, const char *name, void *data)
{
    char child[PATH_BUFFER_SIZE];

    (void)data;
    return join_path(child, sizeof(child), dir, name) == 0 ? remove_tree(child) : -1;
}

int remove_tree(const char *path)
{
    if (is_real_directory(path) && visit_dir(path, remove_child, NULL) != 0)
        return -1;
    return remove_entry(path);
}

static int prune_child(const char *dir, const char *name, void *data)
{
    char child[PATH_BUFFER_SIZE];

    (void)data;
    if (join_path(child, sizeof(child), dir, name) == 0)
        prune_empty_dirs(child);
    return 0;
}

void prune_empty_dirs(const char *path)
{
    if (!is_real_directory(path))
        return;
    (void)visit_dir(path, prune_child, NULL);
    (void)remove_entry(path);       /* fails, on purpose, when something is left inside */
}

char *get_cache_path(const struct wcr_state_s *state, const char *filename)
{
    char *full_path = NULL;
    const char *cache_base;
    size_t path_len;

    if (!state || !state->cache_path) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] get_cache_path: state or state->cache_path is NULL");
        return NULL;
    }
    if (!filename) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] get_cache_path: filename is NULL");
        return NULL;
    }

    cache_base = state->cache_path;

    if (mkdir_p(cache_base) != 0) {
        wcr_emit(state, WCR_EVENT_WARNING, "[WARNING] get_cache_path: failed to ensure cache dir %s exists", cache_base);
    }

    path_len = strlen(cache_base) + 1 + strlen(filename) + 1;
    full_path = malloc(path_len);
    if (!full_path) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] get_cache_path: malloc failed");
        return NULL;
    }

    (void)snprintf(full_path, path_len, "%s/%s", cache_base, filename);

    wcr_emit(state, WCR_EVENT_DEBUG, "[DEBUG] get_cache_path: result=%s", full_path);
    return full_path;
}

#ifdef _WIN32
/* the tar shipped with Windows 10+: another tar in PATH (Git, MSYS) reads "C:" as a host name */
static const char *tar_program(char *buf, size_t size)
{
    const char *root = getenv("SystemRoot");

    if (!root || snprintf(buf, size, "%s\\System32\\tar.exe", root) >= (int)size || !path_exists(buf))
        return "tar.exe";
    return buf;
}
#else
static const char *tar_program(char *buf, size_t size)
{
    (void)buf;
    (void)size;
    return "tar";
}
#endif

int extract_archive_to(const struct wcr_state_s *state, const char *archive_path, const char *dest_dir)
{
    char tar[PATH_BUFFER_SIZE];
    const char *argv[] = {NULL, "-xzf", archive_path, "-C", dest_dir, NULL};

    if (!archive_path || !dest_dir)
        return -1;

    if (mkdir_p(dest_dir) != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] extract_archive: cannot create %s", dest_dir);
        return -1;
    }

    argv[0] = tar_program(tar, sizeof(tar));
    wcr_emit(state, WCR_EVENT_INFO, "[INFO] extract_archive: extracting to %s", dest_dir);
    if (run_process(argv) != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] extract_archive: cannot unpack %s", archive_path);
        return -1;
    }

    wcr_emit(state, WCR_EVENT_INFO, "[INFO] extract_archive: ok");
    return 0;
}

char *read_file_text(const char *path)
{
    FILE *fp;
    long sz;
    char *buf;

    fp = fopen(path, "rb");
    if (!fp)
        return NULL;
    if (fseek(fp, 0, SEEK_END) != 0) {
        (void)fclose(fp);
        return NULL;
    }
    sz = ftell(fp);
    if (sz <= 0) {
        (void)fclose(fp);
        return NULL;
    }
    if (fseek(fp, 0, SEEK_SET) != 0) {
        (void)fclose(fp);
        return NULL;
    }
    buf = malloc((size_t)sz + 1);
    if (!buf) {
        (void)fclose(fp);
        return NULL;
    }
    if (fread(buf, 1, (size_t)sz, fp) != (size_t)sz) {
        free(buf);
        (void)fclose(fp);
        return NULL;
    }
    buf[sz] = '\0';
    (void)fclose(fp);
    return buf;
}

char *calculate_sha256_file(const char *filepath)
{
    FILE *fp;
    unsigned char buffer[READ_BUFFER_SIZE];
    unsigned char hash[SHA256_DIGEST_LENGTH];
    char *hash_string;
    SHA256_CTX sha256_ctx;
    size_t bytes_read;
    size_t i;
    int failed;

    memset(buffer, 0, READ_BUFFER_SIZE);

    wcr_emit(NULL, WCR_EVENT_DEBUG, "[DEBUG] calculate_sha256_file: filepath=%s", filepath);

    if (!filepath) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] calculate_sha256_file: filepath is NULL");
        return NULL;
    }

    fp = fopen(filepath, "rb");
    if (!fp) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] calculate_sha256_file: cannot open file %s", filepath);
        return NULL;
    }

    if (!SHA256_Init(&sha256_ctx)) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] calculate_sha256_file: SHA256_Init failed");
        (void)fclose(fp);
        return NULL;
    }

    while ((bytes_read = fread(buffer, 1, READ_BUFFER_SIZE, fp)) > 0) {
        if (!SHA256_Update(&sha256_ctx, buffer, bytes_read)) {
            wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] calculate_sha256_file: SHA256_Update failed");
            (void)fclose(fp);
            return NULL;
        }
    }

    /* the hash of the part that could be read would pass for the one of the file */
    failed = ferror(fp);
    (void)fclose(fp);
    if (failed) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] calculate_sha256_file: cannot read %s", filepath);
        return NULL;
    }

    if (!SHA256_Final(hash, &sha256_ctx)) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] calculate_sha256_file: SHA256_Final failed");
        return NULL;
    }

    hash_string = malloc(SHA256_DIGEST_LENGTH * 2 + 1);
    if (!hash_string) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] calculate_sha256_file: malloc failed");
        return NULL;
    }

    for (i = 0; i < SHA256_DIGEST_LENGTH; i++) {
        (void)snprintf(&hash_string[i * 2], 3, "%02x", hash[i]);
    }
    hash_string[(size_t)SHA256_DIGEST_LENGTH * 2] = '\0';

    wcr_emit(NULL, WCR_EVENT_DEBUG, "[DEBUG] calculate_sha256_file: hash=%s", hash_string);

    return hash_string;
}

int replace_file(const char *from, const char *to)
{
#ifdef _WIN32
    return MoveFileExA(from, to, MOVEFILE_REPLACE_EXISTING) ? 0 : -1;
#else
    return rename(from, to);
#endif
}
