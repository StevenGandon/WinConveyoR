#include "pkg_downloader.h"
#include "wcr_event_internal.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <curl/curl.h>

#ifndef _WIN32
    #include <unistd.h>
#endif

#define HTTP_DEFAULT_USER        "wcr"
#define HTTP_CONNECT_TIMEOUT_SEC 15L
#define HTTP_STALL_TIMEOUT_SEC   30L

char *build_url(const char *source_uri, const char *path)
{
    size_t uri_len;
    size_t path_len;
    size_t size;
    char *url;

    if (!source_uri || !path) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] build_url: source_uri or path is NULL");
        return NULL;
    }

    uri_len = strlen(source_uri);
    path_len = strlen(path);

    size = uri_len + path_len + 2;
    url = malloc(size);
    if (!url) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] build_url: malloc failed");
        return NULL;
    }

    if (uri_len > 0 && source_uri[uri_len - 1] == '/' && path[0] == '/') {
        (void)snprintf(url, size, "%s%s", source_uri, path + 1);
    } else if ((uri_len == 0 || source_uri[uri_len - 1] != '/') && path[0] != '/') {
        (void)snprintf(url, size, "%s/%s", source_uri, path);
    } else {
        (void)snprintf(url, size, "%s%s", source_uri, path);
    }

    return url;
}

static int on_transfer(void *user_data, curl_off_t total, curl_off_t done, curl_off_t up_total, curl_off_t up_done)
{
    (void)up_total;
    (void)up_done;
    /* also when nothing moves: the caller handles its signals there */
    if (user_data)
        wcr_emit_progress(NULL, (size_t)done, (size_t)total, "%s", (const char *)user_data);
    else
        wcr_emit_progress(NULL, 0, 0, "%s", "waiting");
    return wcr_is_cancelled();
}

/* reports the progress of a download as events named after the last part of the URL */
static void report_progress(CURL *curl, const char *name)
{
    curl_easy_setopt(curl, CURLOPT_NOPROGRESS, 0L);
    curl_easy_setopt(curl, CURLOPT_XFERINFOFUNCTION, on_transfer);
    curl_easy_setopt(curl, CURLOPT_XFERINFODATA, (void *)name);
}

#ifndef _WIN32
/* The library is built on one distribution and runs on others, which keep their authorities elsewhere.
 * NULL to use the place found when curl was built. */
static const char *system_authorities(void)
{
    static const char *const places[] = {
        "/etc/ssl/certs/ca-certificates.crt",                   /* Debian, Ubuntu, Arch, Alpine */
        "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",    /* Fedora, RHEL */
        "/etc/pki/tls/certs/ca-bundle.crt",
        "/etc/ssl/ca-bundle.pem",                               /* openSUSE */
        "/etc/ssl/cert.pem",                                    /* macOS, BSD */
    };
    const char *chosen = getenv("SSL_CERT_FILE");
    size_t i;

    if (chosen && *chosen)
        return chosen;
    for (i = 0; i < sizeof(places) / sizeof(places[0]); i++) {
        if (access(places[i], R_OK) == 0)
            return places[i];
    }
    return NULL;
}
#endif

/* who is believed when a server says who it is */
static CURLcode set_authorities(CURL *curl, const char *ca_file)
{
    if (ca_file) {
        /* only this one: an authority of the system could not impersonate the source */
        (void)curl_easy_setopt(curl, CURLOPT_CAPATH, NULL);
        return curl_easy_setopt(curl, CURLOPT_CAINFO, ca_file);
    }
#ifdef _WIN32
    return curl_easy_setopt(curl, CURLOPT_SSL_OPTIONS, (long)CURLSSLOPT_NATIVE_CA);
#else
    ca_file = system_authorities();
    return ca_file ? curl_easy_setopt(curl, CURLOPT_CAINFO, ca_file) : CURLE_OK;
#endif
}

/* curl sends the password to the host of the URL only, not to the one of a redirection */
static CURLcode set_protection(CURL *curl, const wcr_source *source)
{
    const char *user = source && source->access_user ? source->access_user : HTTP_DEFAULT_USER;
    CURLcode res = set_authorities(curl, source ? source->ca_file : NULL);

    if (res == CURLE_OK && source && source->access_key) {
        (void)curl_easy_setopt(curl, CURLOPT_HTTPAUTH, (long)CURLAUTH_BASIC);
        res = curl_easy_setopt(curl, CURLOPT_USERNAME, user);
        if (res == CURLE_OK)
            res = curl_easy_setopt(curl, CURLOPT_PASSWORD, source->access_key);
    }
    if (res == CURLE_OK && source && source->client_cert) {
        /* a protected key fails, OpenSSL would wait for its password on the terminal */
        (void)curl_easy_setopt(curl, CURLOPT_KEYPASSWD, "");
        res = curl_easy_setopt(curl, CURLOPT_SSLCERT, source->client_cert);
        if (res == CURLE_OK)
            res = curl_easy_setopt(curl, CURLOPT_SSLKEY, source->client_key ? source->client_key : source->client_cert);
    }
    return res;
}

static CURLcode set_common_options(CURL *curl, const char *url)
{
    (void)curl_easy_setopt(curl, CURLOPT_FOLLOWLOCATION, 1L);
    (void)curl_easy_setopt(curl, CURLOPT_FAILONERROR, 1L);  /* a 404 page is not a package */
    (void)curl_easy_setopt(curl, CURLOPT_USERAGENT, "WinConveyoR/1.0");
    (void)curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT, HTTP_CONNECT_TIMEOUT_SEC);
    /* give up on a stalled transfer, however large the file is */
    (void)curl_easy_setopt(curl, CURLOPT_LOW_SPEED_LIMIT, 1L);
    (void)curl_easy_setopt(curl, CURLOPT_LOW_SPEED_TIME, HTTP_STALL_TIMEOUT_SEC);
    if (curl_easy_setopt(curl, CURLOPT_PROTOCOLS_STR, "http,https") != CURLE_OK)
        return CURLE_FAILED_INIT;
    /* what is asked in private stays so */
    return curl_easy_setopt(curl, CURLOPT_REDIR_PROTOCOLS_STR,
                            strncmp(url, "https:", 6) == 0 ? "https" : "http,https");
}

static void report_failure(CURL *curl, const char *url, CURLcode res, const char *detail)
{
    long status = 0;

    if (wcr_is_cancelled())
        return;
    (void)curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &status);
    if (status == 401 || status == 403)
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] download: %s: access refused (HTTP status %ld), check the access key and the client certificate of this source", url, status);
    else
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] download: %s: %s", url, *detail ? detail : curl_easy_strerror(res));
    if (res == CURLE_PEER_FAILED_VERIFICATION)
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] download: this server is not trusted, a source can name the certificate to trust");
}

/* name: shown with the progress, NULL if the file is too small for that */
static int transfer(const wcr_source *source, const char *url, curl_write_callback on_data, void *target, const char *name)
{
    char detail[CURL_ERROR_SIZE] = "";
    CURL *curl = curl_easy_init();
    CURLcode res;

    if (!curl) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] download: curl_easy_init failed");
        return -1;
    }
    (void)curl_easy_setopt(curl, CURLOPT_ERRORBUFFER, detail);
    (void)curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, on_data);
    (void)curl_easy_setopt(curl, CURLOPT_WRITEDATA, target);
    report_progress(curl, name);
    res = curl_easy_setopt(curl, CURLOPT_URL, url);
    if (res == CURLE_OK)
        res = set_common_options(curl, url);
    if (res == CURLE_OK)
        res = set_protection(curl, source);
    if (res == CURLE_OK)
        res = curl_easy_perform(curl);
    if (res != CURLE_OK)
        report_failure(curl, url, res, detail);
    curl_easy_cleanup(curl);
    return res == CURLE_OK ? 0 : -1;
}

static size_t write_file_callback(char *contents, size_t size, size_t nmemb, void *file)
{
    return fwrite(contents, size, nmemb, (FILE *)file) * size;
}

static size_t write_memory_callback(char *contents, size_t size, size_t nmemb, void *userp)
{
    size_t realsize = size * nmemb;
    struct memory_buffer_s *mem = (struct memory_buffer_s *)userp;

    unsigned char *ptr = realloc(mem->data, mem->size + realsize + 1);
    if (!ptr) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] write_memory_callback: realloc failed");
        return 0;
    }

    mem->data = ptr;
    memcpy(&(mem->data[mem->size]), contents, realsize);
    mem->size += realsize;
    mem->data[mem->size] = '\0';

    return realsize;
}

char *download_to_string(const wcr_source *source, protocol_type proto, const char *url)
{
    struct memory_buffer_s buffer = {0};

    if (!url || proto != PROT_HTTP) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] download_to_string: not an HTTP address");
        return NULL;
    }
    wcr_emit(NULL, WCR_EVENT_DEBUG, "[DEBUG] download_to_string: url=%s", url);

    buffer.data = calloc(1, 1);     /* an empty answer is an empty string */
    if (!buffer.data)
        return NULL;
    if (transfer(source, url, write_memory_callback, &buffer, NULL) != 0) {
        free(buffer.data);
        return NULL;
    }
    wcr_emit(NULL, WCR_EVENT_DEBUG, "[DEBUG] download_to_string: downloaded %zu bytes", buffer.size);
    return (char *)buffer.data;
}

int download_to_file(const wcr_source *source, protocol_type proto, const char *url, const char *filepath)
{
    const char *name = url ? strrchr(url, '/') : NULL;
    FILE *fp;
    int rc;

    if (!url || !filepath || proto != PROT_HTTP) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] download_to_file: not an HTTP address");
        return -1;
    }
    wcr_emit(NULL, WCR_EVENT_DEBUG, "[DEBUG] download_to_file: url=%s, filepath=%s", url, filepath);

    fp = fopen(filepath, "wb");
    if (!fp) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] download_to_file: cannot open file %s for writing", filepath);
        return -1;
    }
    rc = transfer(source, url, write_file_callback, fp, name ? name + 1 : url);
    if (fclose(fp) != 0 && rc == 0) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] download_to_file: cannot write %s", filepath);
        rc = -1;
    }
    if (rc != 0)
        (void)remove(filepath);
    return rc;
}
