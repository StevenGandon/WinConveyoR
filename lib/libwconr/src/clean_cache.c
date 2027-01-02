#include "libwconr.h"
#include "file_utils.h"
#include "operation.h"
#include "wcr_event_internal.h"

#include <string.h>
#include <sys/stat.h>

#define ARCHIVE_EXTENSION ".gz"
#define PREVIEW_DIR       "preview"

struct clean_s {
    const wcr_state *state;
    size_t size;
};

static int is_archive(const char *path, const char *name, struct stat *st)
{
    size_t len = strlen(name);
    size_t ext = strlen(ARCHIVE_EXTENSION);

    return len > ext && strcmp(name + len - ext, ARCHIVE_EXTENSION) == 0
        && stat(path, st) == 0 && S_ISREG(st->st_mode);
}

static int clean_entry(const char *dir, const char *name, void *data)
{
    struct clean_s *clean = data;
    char path[PATH_BUFFER_SIZE];
    struct stat st;

    if (join_path(path, sizeof(path), dir, name) != 0)
        return 0;
    if (strcmp(name, PREVIEW_DIR) == 0) {
        (void)remove_tree(path);
        return 0;
    }
    if (!is_archive(path, name, &st))
        return 0;
    if (remove_tree(path) != 0) {
        wcr_emit(clean->state, WCR_EVENT_WARNING, "[WARNING] clean: cannot delete %s", path);
        return 0;
    }
    clean->size += (size_t)st.st_size;
    wcr_emit(clean->state, WCR_EVENT_INFO, "[INFO] clean: %s deleted", name);
    return 0;
}

int clean_cache(const wcr_state *state, size_t *out_size)
{
    struct clean_s clean = {state, 0};
    struct operation_s *operation;
    int rc;

    if (!state)
        return -1;
    operation = operation_begin(state);
    if (!operation)
        return -1;
    rc = visit_dir(state->cache_path, clean_entry, &clean);
    operation_end(operation);
    if (out_size)
        *out_size = clean.size;
    return rc;
}
