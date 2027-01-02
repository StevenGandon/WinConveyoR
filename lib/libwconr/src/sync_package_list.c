#include "libwconr.h"
#include "wcr_event_internal.h"
#include "pkg_downloader.h"
#include "file_utils.h"
#include "wcr_client.h"
#include "pkg_registry.h"
#include "operation.h"
#include "sync_package_list.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <curl/curl.h>

#define PACKAGES_LIST_FILE "pkgs.list"
#define CHECKSUM_FILE      "checksum.hsh"

static int convert_listing_to_pkgs_list(const wcr_state *state, const char *listing, const char *filepath)
{
    FILE *fp;
    const char *line_start;
    const char *p;

    fp = fopen(filepath, "w");
    if (!fp) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] convert_listing_to_pkgs_list: cannot open %s", filepath);
        return -1;
    }

    line_start = listing;
    while (*line_start) {
        char name[256] = {0};
        char version[64] = {0};
        char hash[128] = {0};
        int field = 0;
        size_t i = 0;

        p = line_start;
        while (*p && *p != '\r' && *p != '\n') {
            if (*p == ' ') {
                field++;
                i = 0;
            } else {
                if (field == 0 && i < sizeof(name) - 1)
                    name[i++] = *p;
                else if (field == 1 && i < sizeof(version) - 1)
                    version[i++] = *p;
                else if (field == 2 && i < sizeof(hash) - 1)
                    hash[i++] = *p;
            }
            p++;
        }

        if (name[0] && version[0]) {
            (void)fprintf(fp, "%s,%s,/register/%s.list,%s\n", name, version, name, hash);
        }

        while (*p == '\r' || *p == '\n')
            p++;
        line_start = p;
    }

    return close_written(fp);
}

static void trim_whitespace(char *s)
{
    size_t start = strspn(s, " \n\r\t");
    size_t len;

    if (start > 0)
        memmove(s, s + start, strlen(s + start) + 1);
    len = strlen(s);
    while (len > 0 && strchr(" \n\r\t", s[len - 1]))
        s[--len] = '\0';
}

/* a source, its cached list and the checksum announced when it was fetched */
struct source_cache_s {
    char *list_path;
    char *hash_path;
};

static void free_source_cache(struct source_cache_s *cache)
{
    free(cache->list_path);
    free(cache->hash_path);
}

static int open_source_cache(const wcr_state *state, const char *source_uri, struct source_cache_s *cache)
{
    cache->list_path = source_list_path(state, source_uri, SOURCE_LIST_EXT);
    cache->hash_path = source_list_path(state, source_uri, SOURCE_HASH_EXT);
    if (cache->list_path && cache->hash_path)
        return 0;
    free_source_cache(cache);
    return -1;
}

/* checksum of the cached list as announced by its source, NULL if there is no usable cache */
static char *cached_checksum(const struct source_cache_s *cache)
{
    char *hash;

    if (!path_exists(cache->list_path))
        return NULL;
    hash = read_file_text(cache->hash_path);
    if (hash)
        trim_whitespace(hash);
    return hash;
}

static void save_checksum(const wcr_state *state, const struct source_cache_s *cache, const char *checksum)
{
    FILE *fp = checksum ? fopen(cache->hash_path, "w") : NULL;

    if (!checksum) {
        (void)remove(cache->hash_path);
        return;
    }
    if (fp)
        (void)fprintf(fp, "%s\n", checksum);
    if (!fp || close_written(fp) != 0)
        wcr_emit(state, WCR_EVENT_WARNING, "[WARNING] sync: cannot write %s", cache->hash_path);
}

/* current checksum of the list on the source (trimmed heap string), NULL if unavailable */
static char *remote_checksum(const wcr_state *state, protocol_type proto, wcr_conn *conn, const char *source_uri)
{
    char *checksum;
    char *url;

    if (proto == PROT_WCR) {
        checksum = wcr_get_hash(conn);
    } else {
        url = build_url(source_uri, CHECKSUM_FILE);
        checksum = url ? download_to_string(wcr_state_find_source(state, source_uri), proto, url) : NULL;
        free(url);
    }
    if (checksum)
        trim_whitespace(checksum);
    return checksum;
}

static int fetch_list_wcr(const wcr_state *state, wcr_conn *conn, const char *list_path)
{
    char *listing = wcr_get_listing(conn);
    char tmp_path[PATH_BUFFER_SIZE];
    int rc = -1;
    int n;

    if (!listing) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] sync_wcr: get_listing failed");
        return -1;
    }
    n = snprintf(tmp_path, sizeof(tmp_path), "%s.tmp", list_path);
    if (n > 0 && (size_t)n < sizeof(tmp_path) && convert_listing_to_pkgs_list(state, listing, tmp_path) == 0)
        rc = replace_file(tmp_path, list_path);
    free(listing);
    return rc;
}

static int fetch_list_http(const wcr_state *state, protocol_type proto, const char *source_uri,
                           const char *list_path, const char *checksum)
{
    char tmp_path[PATH_BUFFER_SIZE];
    char *url = build_url(source_uri, PACKAGES_LIST_FILE);
    char *actual;
    int n = snprintf(tmp_path, sizeof(tmp_path), "%s.tmp", list_path);
    int rc = -1;

    if (url && n > 0 && (size_t)n < sizeof(tmp_path))
        rc = download_to_file(wcr_state_find_source(state, source_uri), proto, url, tmp_path);
    free(url);
    if (rc != 0)
        return -1;          /* the previous list stays usable */
    if (!checksum)
        return replace_file(tmp_path, list_path);

    actual = calculate_sha256_file(tmp_path);
    if (actual && strcmp(actual, checksum) == 0) {
        rc = replace_file(tmp_path, list_path);
    } else {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] sync: the package list does not match its checksum (expected=%s got=%s)",
                 checksum, actual ? actual : "null");
        (void)remove(tmp_path);
        rc = -1;
    }
    free(actual);
    return rc;
}

static int sync_source(const wcr_state *state, protocol_type proto, wcr_conn *conn, const char *source_uri)
{
    struct source_cache_s cache;
    char *remote;
    char *local;
    int rc = 0;

    if (open_source_cache(state, source_uri, &cache) != 0)
        return -1;
    remote = remote_checksum(state, proto, conn, source_uri);
    local = cached_checksum(&cache);
    if (!remote)
        wcr_emit(state, WCR_EVENT_WARNING, "[WARNING] sync: %s gives no checksum, the list cannot be verified", source_uri);

    if (remote && local && strcmp(remote, local) == 0) {
        wcr_emit(state, WCR_EVENT_INFO, "[INFO] sync: %s is up to date", source_uri);
    } else {
        rc = proto == PROT_WCR ? fetch_list_wcr(state, conn, cache.list_path)
                               : fetch_list_http(state, proto, source_uri, cache.list_path, remote);
        if (rc == 0)
            save_checksum(state, &cache, remote);
    }
    free(remote);
    free(local);
    free_source_cache(&cache);
    return rc;
}

static int check_source(const wcr_state *state, protocol_type proto, wcr_conn *conn,
                        const char *source_uri, wcr_hash_check *out)
{
    struct source_cache_s cache;

    out->expected = remote_checksum(state, proto, conn, source_uri);
    if (!out->expected)
        return -1;
    if (open_source_cache(state, source_uri, &cache) != 0)
        return -1;
    out->actual = cached_checksum(&cache);
    free_source_cache(&cache);
    out->match = out->actual ? (strcmp(out->expected, out->actual) == 0) : -1;
    return 0;
}

/* opens what the protocol needs, runs the check (out != NULL) or the sync, closes it */
static int with_source(const wcr_state *state, protocol_type proto, const char *source_uri, wcr_hash_check *out)
{
    wcr_conn *conn = NULL;
    int rc;

    if (proto == PROT_WCR) {
        conn = wcr_connect_source(state, source_uri);
        if (!conn)
            return -1;
    } else if (curl_global_init(CURL_GLOBAL_DEFAULT) != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] sync: curl_global_init failed");
        return -1;
    }

    rc = out ? check_source(state, proto, conn, source_uri, out) : sync_source(state, proto, conn, source_uri);

    if (conn)
        wcr_close(conn);
    else
        curl_global_cleanup();
    return rc;
}

int sync_list_locked(const wcr_state *state, protocol_type proto, const char *source_uri)
{
    return with_source(state, proto, source_uri, NULL);
}

int sync_package_list(const wcr_state *state, protocol_type proto, const char *source_uri)
{
    struct operation_s *operation;
    int rc;

    if (!state || !source_uri) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] sync_package_list: state or source_uri is NULL");
        return -1;
    }
    wcr_emit(state, WCR_EVENT_INFO, "[INFO] sync_package_list: source_uri=%s proto=%d", source_uri, proto);
    operation = operation_begin(state);
    if (!operation)
        return -1;
    rc = sync_list_locked(state, proto, source_uri);
    operation_end(operation);
    return rc;
}

int check_package_list(const wcr_state *state, protocol_type proto, const char *source_uri, wcr_hash_check *out)
{
    if (!out)
        return -1;
    memset(out, 0, sizeof(*out));
    out->match = -1;
    if (!state || !source_uri)
        return -1;
    if (with_source(state, proto, source_uri, out) == 0)
        return 0;
    free_hash_check(out);
    return -1;
}
