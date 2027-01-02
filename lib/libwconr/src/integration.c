#include "integration.h"
#include "integration_backend.h"
#include "file_utils.h"
#include "pkg_registry.h"
#include "str_utils.h"
#include "wcr_event_internal.h"

#include <ctype.h>
#include <errno.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ── Journal ─────────────────────────────────────────────────────────────── */

static FILE *open_journal(const char *dir, const char *mode)
{
    char path[PATH_BUFFER_SIZE];

    if (join_path(path, sizeof(path), dir, INTEGRATION_JOURNAL) != 0)
        return NULL;
    return fopen(path, mode);
}

/* tabs and line breaks separate fields and lines: they are escaped inside a value */
static void write_field(FILE *fp, const char *value)
{
    for (; *value; value++) {
        switch (*value) {
            case '\\': (void)fputs("\\\\", fp); break;
            case '\t': (void)fputs("\\t", fp); break;
            case '\n': (void)fputs("\\n", fp); break;
            case '\r': (void)fputs("\\r", fp); break;
            default:   (void)fputc(*value, fp); break;
        }
    }
}

static void unescape_field(char *field)
{
    char *out = field;

    for (; *field; field++) {
        if (*field != '\\' || !field[1]) {
            *out++ = *field;
            continue;
        }
        field++;
        switch (*field) {
            case 't': *out++ = '\t'; break;
            case 'n': *out++ = '\n'; break;
            case 'r': *out++ = '\r'; break;
            default:  *out++ = *field; break;
        }
    }
    *out = '\0';
}

/* splits a journal line in place, returns the number of fields */
static size_t split_line(char *line, char *fields[INTEGRATION_FIELDS_MAX])
{
    size_t count = 0;
    char *next = line;
    size_t i;

    line[strcspn(line, "\r\n")] = '\0';
    while (next && count < INTEGRATION_FIELDS_MAX) {
        fields[count++] = next;
        next = strchr(next, '\t');
        if (next)
            *next++ = '\0';
    }
    for (i = 0; i < count; i++)
        unescape_field(fields[i]);
    return count;
}

int journal_append(const struct integration_ctx_s *ctx, const char *kind, ...)
{
    FILE *fp = open_journal(ctx->dir, "a");
    const char *field;
    va_list args;
    int failed;

    if (!fp) {
        wcr_emit(ctx->state, WCR_EVENT_ERROR, "[ERROR] integration: cannot write the journal of '%s'", ctx->name);
        return -1;
    }
    (void)fputs(kind, fp);
    va_start(args, kind);
    while ((field = va_arg(args, const char *)) != NULL) {
        (void)fputc('\t', fp);
        write_field(fp, field);
    }
    va_end(args);
    (void)fputc('\n', fp);
    failed = ferror(fp);
    if (fclose(fp) != 0 || failed) {
        wcr_emit(ctx->state, WCR_EVENT_ERROR, "[ERROR] integration: cannot write the journal of '%s'", ctx->name);
        return -1;
    }
    return 0;
}

/* ── Ownership ───────────────────────────────────────────────────────────── */

/* names of variables, folders and registry keys are case-insensitive on Windows */
static int same_name(const char *a, const char *b)
{
#ifdef _WIN32
    return str_iequal(a, b);
#else
    return strcmp(a, b) == 0;
#endif
}

static int journal_has(const char *dir, const char *kind, const char *first, const char *second)
{
    char line[INTEGRATION_LINE_MAX];
    char *fields[INTEGRATION_FIELDS_MAX];
    FILE *fp = open_journal(dir, "r");
    size_t count;
    int found = 0;

    if (!fp)
        return 0;
    while (!found && fgets(line, sizeof(line), fp)) {
        count = split_line(line, fields);
        found = count >= 2 && strcmp(fields[0], kind) == 0 && same_name(fields[1], first)
            && (!second || (count >= 3 && same_name(fields[2], second)));
    }
    (void)fclose(fp);
    return found;
}

int is_claimed(const struct integration_ctx_s *ctx, const char *kind, const char *first, const char *second)
{
    wcr_installed_pkg *list = NULL;
    size_t count = 0;
    size_t i;
    char *dir;
    int found = 0;

    if (list_installed(ctx->state, &list, &count) != 0)
        return 0;
    for (i = 0; i < count && !found; i++) {
        if (strcmp(list[i].name, ctx->name) == 0 && strcmp(list[i].version, ctx->version) == 0)
            continue;
        dir = installed_package_dir(ctx->state, list[i].name, list[i].version);
        found = dir && strcmp(dir, ctx->dir) != 0 && journal_has(dir, kind, first, second);
        if (found)
            wcr_emit(ctx->state, WCR_EVENT_DEBUG, "[DEBUG] integration: %s '%s' belongs to %s %s",
                     kind, first, list[i].name, list[i].version);
        free(dir);
    }
    free_installed_list(list, count);
    return found;
}

static int skip_claimed(const struct integration_ctx_s *ctx, const char *kind, const char *first, const char *second)
{
    if (!is_claimed(ctx, kind, first, second))
        return 0;
    wcr_emit(ctx->state, WCR_EVENT_WARNING,
             "[WARNING] integration: %s '%s' already belongs to another installed package, kept as is",
             kind, second ? second : first);
    return 1;
}

/* ── Changes ─────────────────────────────────────────────────────────────── */

static int reject(const struct integration_ctx_s *ctx, const char *kind, const char *value)
{
    wcr_emit(ctx->state, WCR_EVENT_ERROR, "[ERROR] integration: invalid %s '%s'", kind, value);
    errno = 0;
    return -1;
}

static int is_env_name(const char *name)
{
    if (!isalpha((unsigned char)*name) && *name != '_')
        return 0;
    for (; *name; name++) {
        if (!isalnum((unsigned char)*name) && *name != '_')
            return 0;
    }
    return 1;
}

int integration_env(const struct integration_ctx_s *ctx, const char *name, const char *value)
{
    /* PATH has its own step: replacing it would break the session of the user */
    if (!is_env_name(name) || str_iequal(name, "PATH"))
        return reject(ctx, "variable name", name);
    if (skip_claimed(ctx, INTEGRATION_ENV, name, NULL))
        return 0;
    if (backend_env(ctx, name, value) != 0)
        return -1;
    wcr_emit(ctx->state, WCR_EVENT_INFO, "[INFO] integration: variable %s=%s", name, value);
    return 0;
}

int integration_path_add(const struct integration_ctx_s *ctx, const char *path)
{
#ifdef _WIN32
    const char separator = ';';
#else
    const char separator = ':';
#endif

    if (!*path || (separator == ':' && *path != '/') || strchr(path, separator))
        return reject(ctx, "PATH entry", path);
    if (backend_path_add(ctx, path) != 0)
        return -1;
    wcr_emit(ctx->state, WCR_EVENT_INFO, "[INFO] integration: %s added to PATH (open a new terminal to use it)", path);
    return 0;
}

int integration_registry(const struct integration_ctx_s *ctx, const char *key, const char *name,
                         const char *type, const char *value)
{
    if (strcmp(type, REGISTRY_STRING) != 0 && strcmp(type, REGISTRY_EXPAND) != 0 && strcmp(type, REGISTRY_DWORD) != 0)
        return reject(ctx, "registry type", type);
    if (skip_claimed(ctx, INTEGRATION_REGISTRY, key, name))
        return 0;
    return backend_registry(ctx, key, name, type, value);
}

int integration_shortcut(const struct integration_ctx_s *ctx, const struct shortcut_s *shortcut)
{
    struct shortcut_s versioned = *shortcut;
    char name[INTEGRATION_LINE_MAX / 8];

    if (!*shortcut->name || *shortcut->name == '.' || strpbrk(shortcut->name, "/\\:*?\"<>|\r\n"))
        return reject(ctx, "shortcut name", shortcut->name);
    if (strcmp(shortcut->location, SHORTCUT_START_MENU) != 0 && strcmp(shortcut->location, SHORTCUT_DESKTOP) != 0)
        return reject(ctx, "shortcut location", shortcut->location);
    if (ctx->side_by_side) {
        (void)snprintf(name, sizeof(name), "%s %s", shortcut->name, ctx->version);
        versioned.name = name;
    }
    return backend_shortcut(ctx, &versioned);
}

int integration_service(const struct integration_ctx_s *ctx, const char *name, const char *command,
                        const char *description)
{
    if (!is_safe_identifier(name))
        return reject(ctx, "service name", name);
    if (!*command || strpbrk(command, "\r\n") || strpbrk(description, "\r\n"))
        return reject(ctx, "service command", command);
    if (skip_claimed(ctx, INTEGRATION_SERVICE, name, NULL))
        return 0;
    return backend_service(ctx, name, command, description);
}

int integration_watch(const struct integration_ctx_s *ctx, const char *path, const char *command)
{
    if (!*path || !*command)
        return reject(ctx, "watched folder", path);
    if (journal_append(ctx, INTEGRATION_WATCH, path, command, NULL) != 0)
        return -1;
    wcr_emit(ctx->state, WCR_EVENT_INFO, "[INFO] integration: the daemon watches %s", path);
    return 0;
}

int integration_launchers(const struct integration_ctx_s *ctx, const char *bin_dir, const char *target_dir)
{
    return backend_launchers(ctx, bin_dir, target_dir);
}

/* ── Revert ──────────────────────────────────────────────────────────────── */

static int read_lines(const char *dir, char ***out, size_t *out_count)
{
    char line[INTEGRATION_LINE_MAX];
    FILE *fp = open_journal(dir, "r");
    char **grown;
    int rc = 0;

    *out = NULL;
    *out_count = 0;
    if (!fp)
        return 0;
    while (rc == 0 && fgets(line, sizeof(line), fp)) {
        grown = (char **)realloc(*out, (*out_count + 1) * sizeof(*grown));
        if (!grown) {
            rc = -1;
            break;
        }
        *out = grown;
        grown[*out_count] = strdup(line);
        rc = grown[*out_count] ? 0 : -1;
        *out_count += rc == 0;
    }
    if (ferror(fp))
        rc = -1;
    (void)fclose(fp);
    return rc;
}

static int revert_line(const struct integration_ctx_s *ctx, char *line)
{
    char *fields[INTEGRATION_FIELDS_MAX];
    size_t count = split_line(line, fields);

    if (count < 2 || strcmp(fields[0], INTEGRATION_WATCH) == 0)
        return 0;       /* a watched folder only exists in the journal */
    if (backend_revert(ctx, fields, count) != 0) {
        wcr_emit(ctx->state, WCR_EVENT_WARNING, "[WARNING] integration: cannot undo %s '%s'", fields[0], fields[1]);
        return -1;
    }
    wcr_emit(ctx->state, WCR_EVENT_INFO, "[INFO] integration: removed %s '%s'", fields[0], fields[1]);
    return 0;
}

int integration_revert(const struct integration_ctx_s *ctx)
{
    char path[PATH_BUFFER_SIZE];
    char **lines = NULL;
    size_t count = 0;
    size_t i;
    int rc = read_lines(ctx->dir, &lines, &count);

    for (i = count; i > 0; i--) {
        if (revert_line(ctx, lines[i - 1]) != 0)
            rc = -1;
    }
    for (i = 0; i < count; i++)
        free(lines[i]);
    free(lines);
    if (count > 0) {
        backend_notify();
        if (join_path(path, sizeof(path), ctx->dir, INTEGRATION_JOURNAL) == 0)
            (void)remove(path);
    }
    return rc;
}
