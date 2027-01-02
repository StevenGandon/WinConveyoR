#include "libwconr.h"
#include "file_utils.h"
#include "wcr_event_internal.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
    #include <windows.h>
#else
    #include <fcntl.h>
    #include <unistd.h>
#endif

#define WCR_ASSETS_ENV       "WCR_ASSETS_PATH"
#define ASSETS_PATH_PREFIX   "assets_path="
#define ASSETS_PATH_MAX      4096
#define LINE_MAX_SIZE        8192
#define CACHE_PATH_PREFIX    "cache_path="
#define ACCESS_KEY_PREFIX    "access_key="
#define SERVER_PUBKEY_PREFIX "server_pubkey="
#define ACCESS_USER_PREFIX   "access_user="
#define CA_FILE_PREFIX       "ca_file="
#define CLIENT_CERT_PREFIX   "client_cert="
#define CLIENT_KEY_PREFIX    "client_key="

static char *default_cache_path(void)
{
    const char *home;
    char buf[1024];

#ifdef _WIN32
    home = getenv("LOCALAPPDATA");
    if (!home) {
        return NULL;
    }
    if ((size_t)snprintf(buf, sizeof(buf), "%s/cache/wcr", home) >= sizeof(buf))
        return NULL;
#else
    home = getenv("HOME");
    if (!home) {
        return NULL;
    }
    if ((size_t)snprintf(buf, sizeof(buf), "%s/.cache/wcr", home) >= sizeof(buf))
        return NULL;
#endif

    return strdup(buf);
}

/* WCR_ASSETS_PATH, NULL if it is not set */
static char *assets_from_environment(void)
{
#ifdef _WIN32
    /* getenv() misses a variable set by the program itself when it runs on another C runtime
     * than the library (Python uses the UCRT, MinGW may use msvcrt) */
    char value[ASSETS_PATH_MAX];
    DWORD len = GetEnvironmentVariableA(WCR_ASSETS_ENV, value, sizeof(value));

    return len > 0 && len < sizeof(value) ? strdup(value) : NULL;
#else
    const char *value = getenv(WCR_ASSETS_ENV);

    return value && *value ? strdup(value) : NULL;
#endif
}

static char *default_assets_path(void)
{
    char *path = assets_from_environment();

#ifdef WCR_DEFAULT_ASSETS_DIR
    if (!path)
        path = strdup(WCR_DEFAULT_ASSETS_DIR);
#endif
    return path;
}

/* only a path chosen by the user belongs in the configuration: the default one changes with
 * each install, and the executables use a temporary folder */
static int is_default_assets_path(const char *path)
{
    char *expected = default_assets_path();
    int same = expected && strcmp(path, expected) == 0;

    free(expected);
    return same;
}

static const char *proto_to_string(protocol_type proto)
{
    switch (proto) {
        case PROT_HTTP: return "http";
        case PROT_WCR:  return "wcr";
        default:        return NULL;
    }
}

static int proto_from_string(const char *s, protocol_type *out)
{
    if (strcmp(s, "http") == 0) {
        *out = PROT_HTTP;
        return 0;
    }
    if (strcmp(s, "wcr") == 0) {
        *out = PROT_WCR;
        return 0;
    }
    return -1;
}

static void wcr_mutex_init(wcr_mutex *m)
{
#ifdef _WIN32
    InitializeCriticalSection(m);
#else
    pthread_mutex_init(m, NULL);
#endif
}

static void wcr_mutex_destroy(wcr_mutex *m)
{
#ifdef _WIN32
    DeleteCriticalSection(m);
#else
    pthread_mutex_destroy(m);
#endif
}

static void wcr_mutex_lock(wcr_mutex *m)
{
#ifdef _WIN32
    EnterCriticalSection(m);
#else
    pthread_mutex_lock(m);
#endif
}

static void wcr_mutex_unlock(wcr_mutex *m)
{
#ifdef _WIN32
    LeaveCriticalSection(m);
#else
    pthread_mutex_unlock(m);
#endif
}

wcr_state *new_state(void)
{
    wcr_state *state = (wcr_state *)calloc(1, sizeof(wcr_state));

    if (!state)
        return NULL;

    wcr_mutex_init(&state->lock);

    state->cache_path = default_cache_path();
    if (!state->cache_path) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] new_state: failed to compute default cache_path");
        wcr_mutex_destroy(&state->lock);
        free(state);
        return NULL;
    }

    state->assets_path = default_assets_path();

    state->sources = NULL;
    state->sources_count = 0;

    return state;
}

static void free_source(wcr_source *src)
{
    free(src->url);
    free(src->access_key);
    free(src->server_pubkey_path);
    free(src->access_user);
    free(src->ca_file);
    free(src->client_cert);
    free(src->client_key);
    free(src);
}

void close_state(wcr_state *state)
{
    size_t i;

    if (!state)
        return;
    wcr_event_forget_state(state);

    if (state->sources) {
        for (i = 0; i < state->sources_count; i++) {
            if (!state->sources[i])
                continue;
            free_source(state->sources[i]);
        }
        free(state->sources);
    }

    free(state->cache_path);
    free(state->assets_path);
    free(state->config_path);
    wcr_mutex_destroy(&state->lock);
    free(state);
}

static void state_auto_save(const wcr_state *state)
{
    if (!state->config_path)
        return;
    if (write_state(state, state->config_path) != 0)
        wcr_emit(state, WCR_EVENT_WARNING, "[WARNING] state_auto_save: failed to write %s", state->config_path);
}

int wcr_state_add_source(wcr_state *state, protocol_type proto, const char *url)
{
    wcr_source **new_sources;
    wcr_source *source;

    if (!state || !url) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wcr_state_add_source: state or url is NULL");
        return -1;
    }

    wcr_mutex_lock(&state->lock);

    source = (wcr_source *)calloc(1, sizeof(wcr_source));
    if (!source) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wcr_state_add_source: calloc failed");
        wcr_mutex_unlock(&state->lock);
        return -1;
    }

    source->proto = proto;
    source->url = strdup(url);
    if (!source->url) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wcr_state_add_source: strdup failed");
        free(source);
        wcr_mutex_unlock(&state->lock);
        return -1;
    }

    new_sources = realloc(state->sources, sizeof(wcr_source *) * (state->sources_count + 1));
    if (!new_sources) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wcr_state_add_source: realloc failed");
        free(source->url);
        free(source);
        wcr_mutex_unlock(&state->lock);
        return -1;
    }

    state->sources = new_sources;
    state->sources[state->sources_count] = source;
    state->sources_count++;

    state_auto_save(state);
    wcr_mutex_unlock(&state->lock);
    return 0;
}

/* the configuration holds access keys: only its owner can read it */
static FILE *create_private(const char *path)
{
#ifdef _WIN32
    return fopen(path, "w");        /* the profile of the user is already private */
#else
    int fd;

    (void)unlink(path);
    fd = open(path, O_WRONLY | O_CREAT | O_EXCL, 0600);
    return fd < 0 ? NULL : fdopen(fd, "w");
#endif
}

static int write_line(FILE *file, const char *key, const char *value)
{
    if (!value)
        return 0;
    if (strpbrk(value, "\r\n"))
        return -1;                  /* it would be read as other settings */
    return fprintf(file, "%s%s\n", key, value) < 0 ? -1 : 0;
}

static int write_source(const wcr_state *state, FILE *file, const wcr_source *src)
{
    const char *proto_name;

    if (!src || !src->url)
        return 0;
    proto_name = proto_to_string(src->proto);
    if (!proto_name) {
        wcr_emit(state, WCR_EVENT_WARNING, "[WARNING] write_state: skipping source with unknown proto %d", src->proto);
        return 0;
    }
    if (fprintf(file, "source=%s", proto_name) < 0 || write_line(file, " ", src->url) != 0
        || write_line(file, ACCESS_KEY_PREFIX, src->access_key) != 0
        || write_line(file, SERVER_PUBKEY_PREFIX, src->server_pubkey_path) != 0
        || write_line(file, ACCESS_USER_PREFIX, src->access_user) != 0
        || write_line(file, CA_FILE_PREFIX, src->ca_file) != 0
        || write_line(file, CLIENT_CERT_PREFIX, src->client_cert) != 0
        || write_line(file, CLIENT_KEY_PREFIX, src->client_key) != 0)
        return -1;
    return 0;
}

static int write_settings(const wcr_state *state, FILE *file)
{
    size_t i;

    if (write_line(file, CACHE_PATH_PREFIX, state->cache_path) != 0)
        return -1;
    if (state->assets_path && !is_default_assets_path(state->assets_path)
        && write_line(file, ASSETS_PATH_PREFIX, state->assets_path) != 0)
        return -1;
    for (i = 0; i < state->sources_count; i++) {
        if (write_source(state, file, state->sources[i]) != 0)
            return -1;
    }
    return 0;
}

/* writes a temporary file, then swaps it: a full disk or a crash keeps the previous configuration */
int write_state(const wcr_state *state, const char *filepath)
{
    char tmp_path[PATH_BUFFER_SIZE];
    FILE *file;
    int rc;
    int n;

    if (!state || !filepath)
        return -1;
    n = snprintf(tmp_path, sizeof(tmp_path), "%s.tmp", filepath);
    file = n > 0 && (size_t)n < sizeof(tmp_path) ? create_private(tmp_path) : NULL;
    if (!file) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] write_state: cannot write next to %s", filepath);
        return -1;
    }

    rc = write_settings(state, file);
    if (fclose(file) != 0)
        rc = -1;
    if (rc == 0)
        rc = replace_file(tmp_path, filepath);
    if (rc != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] write_state: cannot write %s", filepath);
        (void)remove(tmp_path);
    }
    return rc;
}

/* a line that follows "source=" and protects this source, 0 if it is something else */
static int load_source_setting(wcr_state *state, const char *line)
{
    wcr_source *last = state->sources_count > 0 ? state->sources[state->sources_count - 1] : NULL;
    size_t i;

    if (!last)
        return 0;
    const struct {
        const char *prefix;
        char **value;
    } settings[] = {
        {ACCESS_KEY_PREFIX, &last->access_key},
        {SERVER_PUBKEY_PREFIX, &last->server_pubkey_path},
        {ACCESS_USER_PREFIX, &last->access_user},
        {CA_FILE_PREFIX, &last->ca_file},
        {CLIENT_CERT_PREFIX, &last->client_cert},
        {CLIENT_KEY_PREFIX, &last->client_key},
    };

    for (i = 0; i < sizeof(settings) / sizeof(settings[0]); i++) {
        size_t len = strlen(settings[i].prefix);

        if (strncmp(line, settings[i].prefix, len) != 0)
            continue;
        free(*settings[i].value);
        *settings[i].value = strdup(line + len);
        return 1;
    }
    return 0;
}

wcr_state *load_state(const char *filepath)
{
    FILE *file;
    wcr_state *state;
    char line[LINE_MAX_SIZE];

    if (!filepath)
        return NULL;

    file = fopen(filepath, "r");
    if (!file) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] load_state: cannot open %s for reading", filepath);
        return NULL;
    }

    state = new_state();
    if (!state) {
        (void)fclose(file);
        return NULL;
    }

    while (fgets(line, sizeof(line), file)) {
        char *end = line + strlen(line);
        while (end > line && (*(end - 1) == '\n' || *(end - 1) == '\r')) {
            *(--end) = '\0';
        }

        if (line[0] == '\0' || line[0] == '#') {
            continue;
        }

        if (strncmp(line, CACHE_PATH_PREFIX, strlen(CACHE_PATH_PREFIX)) == 0) {
            free(state->cache_path);
            state->cache_path = strdup(line + strlen(CACHE_PATH_PREFIX));
            if (!state->cache_path) {
                wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] load_state: strdup failed for cache_path");
                close_state(state);
                (void)fclose(file);
                return NULL;
            }
            continue;
        }

        if (strncmp(line, ASSETS_PATH_PREFIX, strlen(ASSETS_PATH_PREFIX)) == 0) {
            char *forced = assets_from_environment();

            free(forced);
            if (forced)
                continue;
            free(state->assets_path);
            state->assets_path = strdup(line + strlen(ASSETS_PATH_PREFIX));
            if (!state->assets_path) {
                wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] load_state: strdup failed for assets_path");
                close_state(state);
                (void)fclose(file);
                return NULL;
            }
            continue;
        }

        if (strncmp(line, "source=", 7) == 0) {
            char *value = line + 7;
            char *space = strchr(value, ' ');
            protocol_type proto;

            if (!space) {
                wcr_emit(state, WCR_EVENT_WARNING, "[WARNING] load_state: malformed source line (no space): %s", value);
                continue;
            }

            *space = '\0';
            if (proto_from_string(value, &proto) != 0) {
                wcr_emit(state, WCR_EVENT_WARNING, "[WARNING] load_state: unknown proto '%s', skipping", value);
                continue;
            }

            if (wcr_state_add_source(state, proto, space + 1) != 0) {
                close_state(state);
                (void)fclose(file);
                return NULL;
            }
            continue;
        }

        (void)load_source_setting(state, line);
    }

    /* a part of the configuration would replace the whole file at the next change */
    if (ferror(file)) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] load_state: cannot read %s", filepath);
        close_state(state);
        (void)fclose(file);
        return NULL;
    }
    state->config_path = strdup(filepath);

    (void)fclose(file);
    return state;
}

int wcr_state_remove_source(wcr_state *state, const char *url)
{
    size_t i;
    wcr_source *src;

    if (!state || !url)
        return -1;
    for (i = 0; i < state->sources_count; i++) {
        src = state->sources[i];
        if (!src || !src->url || strcmp(src->url, url) != 0)
            continue;
        wcr_mutex_lock(&state->lock);
        memmove(&state->sources[i], &state->sources[i + 1],
                (state->sources_count - i - 1) * sizeof(*state->sources));
        state->sources_count--;
        wcr_mutex_unlock(&state->lock);
        free_source(src);
        state_auto_save(state);
        return 0;
    }
    return -1;
}

const wcr_source *wcr_state_find_source(const wcr_state *state, const char *url)
{
    size_t i;

    if (!state || !url)
        return NULL;
    for (i = 0; i < state->sources_count; i++) {
        if (state->sources[i] && state->sources[i]->url
            && strcmp(state->sources[i]->url, url) == 0)
            return state->sources[i];
    }
    return NULL;
}

/* NULL if there is nothing to keep. Sets *failed when the copy fails or the value cannot be saved */
static char *copy_setting(const char *value, int *failed)
{
    char *copy;

    if (!value || !*value)
        return NULL;
    copy = strpbrk(value, "\r\n") ? NULL : strdup(value);
    if (!copy)
        *failed = 1;
    return copy;
}

/* replaces the whole protection of a source: on failure, it keeps the previous one */
int wcr_source_configure(wcr_state *state, size_t index, const wcr_source_auth *auth)
{
    wcr_source *src;
    wcr_source *next;
    int failed = 0;

    if (!state || !auth || index >= state->sources_count || !state->sources[index])
        return -1;
    src = state->sources[index];
    next = (wcr_source *)calloc(1, sizeof(wcr_source));
    if (!next)
        return -1;

    next->proto = src->proto;
    next->url = copy_setting(src->url, &failed);
    next->access_key = copy_setting(auth->access_key, &failed);
    next->server_pubkey_path = copy_setting(auth->server_pubkey_path, &failed);
    next->access_user = copy_setting(auth->access_user, &failed);
    next->ca_file = copy_setting(auth->ca_file, &failed);
    next->client_cert = copy_setting(auth->client_cert, &failed);
    next->client_key = copy_setting(auth->client_key, &failed);
    if (failed) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wcr_source_configure: a setting of %s cannot be saved", src->url);
        free_source(next);
        return -1;
    }

    wcr_mutex_lock(&state->lock);
    state->sources[index] = next;
    wcr_mutex_unlock(&state->lock);
    free_source(src);
    state_auto_save(state);
    return 0;
}

int wcr_source_set_auth(wcr_state *state, size_t index, const char *access_key, const char *server_pubkey_path)
{
    wcr_source_auth auth = {0};
    const wcr_source *src;

    if (!state || index >= state->sources_count || !state->sources[index])
        return -1;
    src = state->sources[index];
    auth.access_key = access_key;
    auth.server_pubkey_path = server_pubkey_path;
    auth.access_user = src->access_user;
    auth.ca_file = src->ca_file;
    auth.client_cert = src->client_cert;
    auth.client_key = src->client_key;
    return wcr_source_configure(state, index, &auth);
}
