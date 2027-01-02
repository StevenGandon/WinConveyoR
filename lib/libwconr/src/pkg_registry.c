#include "pkg_registry.h"
#include "file_utils.h"
#include "pkg_specifier.h"
#include "str_utils.h"
#include "wcr_event_internal.h"

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define PACKAGES_DIR "packages"

/* ── installed.list: one "name,version,is_dependency" line per version ───── */

/* splits a line in place; -1 if it is malformed (the entry is then skipped) */
static int parse_installed_line(char *line, wcr_installed_pkg *out)
{
    char *version;
    char *flag;
    long value = 0;

    line[strcspn(line, "\r\n")] = '\0';
    version = strchr(line, ',');
    if (!version || version == line)
        return -1;
    *version++ = '\0';
    flag = strchr(version, ',');
    if (flag) {
        *flag++ = '\0';
        if (parse_long(flag, 0, 1, &value) != 0)
            return -1;
    }
    out->name = line;
    out->version = version;
    out->is_dependency = (int)value;
    return 0;
}

static int is_same_package(const wcr_installed_pkg *entry, const char *name, const char *version)
{
    return strcmp(entry->name, name) == 0 && (!version || strcmp(entry->version, version) == 0);
}

/* writes the list to a temporary file, then swaps it: a crash never truncates the registry */
static int save_installed(const wcr_state *state, const wcr_installed_pkg *list, size_t count)
{
    char *path = get_cache_path(state, INSTALLED_LIST_FILE);
    char *tmp_path = get_cache_path(state, INSTALLED_LIST_FILE ".tmp");
    FILE *fp = (path && tmp_path) ? fopen(tmp_path, "w") : NULL;
    int rc = -1;
    size_t i;

    if (fp) {
        rc = 0;
        for (i = 0; i < count && rc == 0; i++) {
            if (fprintf(fp, "%s,%s,%d\n", list[i].name, list[i].version, list[i].is_dependency) < 0)
                rc = -1;
        }
        if (fclose(fp) != 0)
            rc = -1;
        if (rc == 0)
            rc = replace_file(tmp_path, path);
    }
    if (rc != 0)
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] registry: cannot write the installed packages list");
    free(path);
    free(tmp_path);
    return rc;
}

static int append_installed(wcr_installed_pkg **list, size_t *count, const wcr_installed_pkg *entry)
{
    wcr_installed_pkg *grown = realloc(*list, (*count + 1) * sizeof(**list));

    if (!grown)
        return -1;
    *list = grown;
    grown[*count].name = strdup(entry->name);
    grown[*count].version = strdup(entry->version);
    grown[*count].is_dependency = entry->is_dependency;
    (*count)++;
    return (grown[*count - 1].name && grown[*count - 1].version) ? 0 : -1;
}

int record_installed(const wcr_state *state, const char *name, const char *version, int is_dependency)
{
    wcr_installed_pkg entry = {(char *)name, (char *)version, is_dependency ? 1 : 0};
    wcr_installed_pkg *list = NULL;
    size_t count = 0;
    size_t i;
    int rc;

    if (!state || !name || !version || list_installed(state, &list, &count) != 0)
        return -1;

    for (i = 0; i < count; i++) {
        if (is_same_package(&list[i], name, version))
            break;
    }
    if (i < count) {
        /* asked for explicitly: no longer a mere dependency */
        list[i].is_dependency = list[i].is_dependency && is_dependency;
        rc = 0;
    } else {
        rc = append_installed(&list, &count, &entry);
    }
    if (rc == 0)
        rc = save_installed(state, list, count);
    free_installed_list(list, count);
    if (rc == 0)
        wcr_emit(state, WCR_EVENT_INFO, "[INFO] record_installed: registered '%s' v%s (dep=%d)", name, version, is_dependency);
    return rc;
}

int remove_installed(const wcr_state *state, const char *package_spec)
{
    struct pkg_specifier spec;
    wcr_installed_pkg *list = NULL;
    size_t count = 0;
    size_t kept = 0;
    size_t i;
    int found;

    if (pkg_specifier_parse(package_spec, &spec) != 0)
        return -1;
    if (list_installed(state, &list, &count) != 0) {
        pkg_specifier_free(&spec);
        return -1;
    }

    for (i = 0; i < count; i++) {
        if (is_same_package(&list[i], spec.name, spec.version)) {
            free_installed_entry(&list[i]);
            continue;
        }
        list[kept++] = list[i];
    }
    found = kept < count;
    if (found && save_installed(state, list, kept) != 0)
        found = 0;
    free_installed_list(list, kept);
    pkg_specifier_free(&spec);
    return found ? 0 : -1;
}

int list_installed(const wcr_state *state, wcr_installed_pkg **out, size_t *out_count)
{
    char line[REGISTRY_LINE_MAX];
    wcr_installed_pkg entry;
    char *path;
    FILE *fp;
    int failed;

    if (!state || !out || !out_count)
        return -1;
    *out = NULL;
    *out_count = 0;

    path = get_cache_path(state, INSTALLED_LIST_FILE);
    if (!path)
        return -1;
    fp = fopen(path, "r");
    free(path);
    if (!fp)
        return 0;

    while (fgets(line, sizeof(line), fp)) {
        if (parse_installed_line(line, &entry) != 0)
            continue;
        if (append_installed(out, out_count, &entry) != 0) {
            free_installed_list(*out, *out_count);
            *out = NULL;
            *out_count = 0;
            (void)fclose(fp);
            return -1;
        }
    }
    /* the list is written back after a change: a part of it would forget packages */
    failed = ferror(fp);
    (void)fclose(fp);
    if (failed) {
        free_installed_list(*out, *out_count);
        *out = NULL;
        *out_count = 0;
        return -1;
    }
    return 0;
}

void free_installed_entry(wcr_installed_pkg *entry)
{
    if (!entry)
        return;
    free(entry->name);
    free(entry->version);
    entry->name = NULL;
    entry->version = NULL;
}

void free_installed_list(wcr_installed_pkg *list, size_t count)
{
    size_t i;

    if (!list)
        return;
    for (i = 0; i < count; i++)
        free_installed_entry(&list[i]);
    free(list);
}

size_t find_installed(const wcr_state *state, const char *name, const char *version,
                      wcr_installed_pkg *out)
{
    wcr_installed_pkg *list = NULL;
    wcr_installed_pkg *best = NULL;
    size_t count = 0;
    size_t found = 0;
    size_t i;

    if (list_installed(state, &list, &count) != 0)
        return 0;
    for (i = 0; i < count; i++) {
        if (!is_same_package(&list[i], name, version))
            continue;
        found++;
        if (!best || wcr_version_compare(list[i].version, best->version) > 0)
            best = &list[i];
    }
    if (best && out) {
        *out = *best;               /* ownership moves to the caller */
        best->name = NULL;
        best->version = NULL;
    }
    free_installed_list(list, count);
    return found;
}

/* ── Package directories ─────────────────────────────────────────────────── */

char *package_side_dir(const wcr_state *state, const char *prefix, const char *name, const char *version)
{
    char subdir[REGISTRY_LINE_MAX];
    int n = snprintf(subdir, sizeof(subdir), "%s/%s%s@%s", PACKAGES_DIR, prefix, name, version);

    if (n < 0 || (size_t)n >= sizeof(subdir) || !is_safe_identifier(name) || !is_safe_identifier(version)) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] registry: invalid package name or version '%s:%s'", name, version);
        return NULL;
    }
    return get_cache_path(state, subdir);
}

char *new_package_dir(const wcr_state *state, const char *name, const char *version)
{
    return package_side_dir(state, "", name, version);
}

int save_depends(const char *dir, char *const *depends, size_t count)
{
    char path[PATH_BUFFER_SIZE];
    FILE *fp;
    size_t i;
    int rc = 0;

    if (join_path(path, sizeof(path), dir, PACKAGE_DEPENDS_FILE) != 0)
        return -1;
    fp = fopen(path, "w");
    if (!fp)
        return -1;
    for (i = 0; i < count; i++) {
        if (fprintf(fp, "%s\n", depends[i]) < 0)
            rc = -1;
    }
    return fclose(fp) == 0 ? rc : -1;
}

int load_depends(const char *dir, char ***out, size_t *out_count)
{
    char path[PATH_BUFFER_SIZE];
    char line[REGISTRY_LINE_MAX];
    char **grown;
    FILE *fp;
    int rc = 0;

    *out = NULL;
    *out_count = 0;
    if (join_path(path, sizeof(path), dir, PACKAGE_DEPENDS_FILE) != 0)
        return -1;
    fp = fopen(path, "r");
    if (!fp)
        return 0;
    while (rc == 0 && fgets(line, sizeof(line), fp)) {
        line[strcspn(line, "\r\n")] = '\0';
        grown = (char **)realloc((void *)*out, (*out_count + 1) * sizeof(*grown));
        if (!grown) {
            rc = -1;
            break;
        }
        *out = grown;
        grown[*out_count] = strdup(line);
        rc = grown[*out_count] ? 0 : -1;
        *out_count += rc == 0;
    }
    /* a dependency that is missed would be removed by the next cleaning */
    if (ferror(fp))
        rc = -1;
    (void)fclose(fp);
    return rc;
}

char *installed_package_dir(const wcr_state *state, const char *name, const char *version)
{
    char *dir = new_package_dir(state, name, version);
    char *legacy;
    char subdir[REGISTRY_LINE_MAX];

    if (!dir || path_exists(dir))
        return dir;
    (void)snprintf(subdir, sizeof(subdir), "%s/%s", PACKAGES_DIR, name);
    legacy = get_cache_path(state, subdir);
    if (legacy && path_exists(legacy)) {
        free(dir);
        return legacy;
    }
    free(legacy);
    return dir;
}

/* ── Cached package lists, one per source ────────────────────────────────── */

char *source_list_path(const wcr_state *state, const char *source_uri, const char *extension)
{
    char subdir[REGISTRY_LINE_MAX];
    char *dir;
    size_t len;
    size_t i;

    dir = get_cache_path(state, SOURCE_LISTS_DIR);
    if (!dir || mkdir_p(dir) != 0) {
        free(dir);
        return NULL;
    }
    free(dir);

    (void)snprintf(subdir, sizeof(subdir), "%s/", SOURCE_LISTS_DIR);
    len = strlen(subdir);
    for (i = 0; source_uri[i] && len + strlen(extension) + 1 < sizeof(subdir); i++)
        subdir[len++] = isalnum((unsigned char)source_uri[i]) ? source_uri[i] : '_';
    (void)snprintf(subdir + len, sizeof(subdir) - len, "%s", extension);
    return get_cache_path(state, subdir);
}

static wcr_available_pkg *find_available(wcr_available_pkg *list, size_t count, const char *name)
{
    size_t i;

    for (i = 0; i < count; i++) {
        if (strcmp(list[i].name, name) == 0)
            return &list[i];
    }
    return NULL;
}

/* adds a package, or keeps the most recent version when several sources offer it */
static int merge_available(wcr_available_pkg **list, size_t *count, const char *name, const char *version)
{
    wcr_available_pkg *known = find_available(*list, *count, name);
    wcr_available_pkg *grown;
    char *copy;

    if (known && wcr_version_compare(version, known->version) <= 0)
        return 0;
    copy = strdup(version);
    if (!copy)
        return -1;
    if (known) {
        free(known->version);
        known->version = copy;
        return 0;
    }

    grown = realloc(*list, (*count + 1) * sizeof(**list));
    if (!grown) {
        free(copy);
        return -1;
    }
    *list = grown;
    grown[*count].name = strdup(name);
    grown[*count].version = copy;
    (*count)++;
    return grown[*count - 1].name ? 0 : -1;
}

/* list line: name,version,register path,checksum */
static int read_source_list(FILE *fp, const char *query, wcr_available_pkg **out, size_t *out_count)
{
    char line[REGISTRY_LINE_MAX];
    char *version;

    while (fgets(line, sizeof(line), fp)) {
        line[strcspn(line, "\r\n")] = '\0';
        version = strchr(line, ',');
        if (!version)
            continue;
        *version++ = '\0';
        version[strcspn(version, ",")] = '\0';
        if (query && *query && !str_icontains(line, query))
            continue;
        if (merge_available(out, out_count, line, version) != 0)
            return -1;
    }
    return 0;
}

int search_available(const wcr_state *state, const char *query,
                     wcr_available_pkg **out, size_t *out_count)
{
    size_t i;
    char *path;
    FILE *fp;
    int rc = 0;

    *out = NULL;
    *out_count = 0;
    if (!state)
        return -1;

    for (i = 0; i < state->sources_count && rc == 0; i++) {
        path = source_list_path(state, state->sources[i]->url, SOURCE_LIST_EXT);
        fp = path ? fopen(path, "r") : NULL;
        free(path);
        if (!fp)
            continue;
        rc = read_source_list(fp, query, out, out_count);
        (void)fclose(fp);
    }
    if (rc != 0) {
        free_available_list(*out, *out_count);
        *out = NULL;
        *out_count = 0;
    }
    return rc;
}

void free_available_list(wcr_available_pkg *list, size_t count)
{
    size_t i;

    if (!list)
        return;
    for (i = 0; i < count; i++) {
        free(list[i].name);
        free(list[i].version);
    }
    free(list);
}
