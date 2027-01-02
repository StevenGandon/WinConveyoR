#include "net_compat.h"
#include "wcr_client.h"
#include "wcr_crypt.h"
#include "pkg_parsing.h"
#include "wcr_event_internal.h"
#include "str_utils.h"
#include "file_utils.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <stdarg.h>
#include <openssl/evp.h>
#include <cJSON.h>

static void write_be64(unsigned char *buf, uint64_t val)
{
    buf[0] = (unsigned char)(val >> 56);
    buf[1] = (unsigned char)(val >> 48);
    buf[2] = (unsigned char)(val >> 40);
    buf[3] = (unsigned char)(val >> 32);
    buf[4] = (unsigned char)(val >> 24);
    buf[5] = (unsigned char)(val >> 16);
    buf[6] = (unsigned char)(val >> 8);
    buf[7] = (unsigned char)(val);
}

static uint64_t read_be64(const unsigned char *buf)
{
    return ((uint64_t)buf[0] << 56) | ((uint64_t)buf[1] << 48) | ((uint64_t)buf[2] << 40) | ((uint64_t)buf[3] << 32) | ((uint64_t)buf[4] << 24) | ((uint64_t)buf[5] << 16) | ((uint64_t)buf[6] << 8) | (uint64_t)buf[7];
}

/* Winsock takes an int length: never pass more than this at once */
#define NET_CHUNK_MAX (1u << 30)

static size_t io_chunk(size_t left)
{
    return left > NET_CHUNK_MAX ? NET_CHUNK_MAX : left;
}

static int send_all(wcr_socket sockfd, const void *buf, size_t len)
{
    const char *bytes = buf;
    size_t total = 0;
    long n;

    while (total < len) {
        n = (long)send(sockfd, bytes + total, io_chunk(len - total), NET_SEND_FLAGS);
        if (n < 0 && net_last_error() == NET_EINTR)
            continue;
        if (n <= 0)
            return -1;
        total += (size_t)n;
    }
    return 0;
}

/* smaller answers (metadata, lists) come at once: no progress to report */
#define PROGRESS_MIN_SIZE ((size_t)64 * 1024)

/* returns the number of bytes received: less than len if the peer stopped or if cancelled */
static size_t recv_all(wcr_socket sockfd, void *buf, size_t len)
{
    char *bytes = buf;
    size_t total = 0;
    long n;

    while (total < len && !wcr_is_cancelled()) {
        n = (long)recv(sockfd, bytes + total, io_chunk(len - total), 0);
        if (n < 0 && net_last_error() == NET_EINTR) {
            wcr_emit_progress(NULL, 0, 0, "%s", "waiting");     /* lets the caller handle its signals */
            continue;
        }
        if (n <= 0)
            break;
        total += (size_t)n;
        if (len >= PROGRESS_MIN_SIZE)
            wcr_emit_progress(NULL, total, len, "%s", "package");
    }
    return total;
}

wcr_msg *wcr_msg_new(const char *payload, uint16_t flags)
{
    wcr_msg *msg = calloc(1, sizeof(wcr_msg));

    if (!msg)
        return NULL;
    msg->magic = WCR_MAGIC;
    msg->flags = flags;
    if (payload) {
        msg->payload_len = strlen(payload);
        msg->payload = malloc(msg->payload_len + 1);
        if (!msg->payload) {
            free(msg);
            return NULL;
        }
        memcpy(msg->payload, payload, msg->payload_len + 1);
    }
    return msg;
}

void wcr_msg_free(wcr_msg *msg)
{
    if (!msg)
        return;
    free(msg->payload);
    free(msg);
}

int wcr_send(wcr_conn *conn, const wcr_msg *msg)
{
    unsigned char header[WCR_HEADER_SIZE];
    uint32_t magic_be = htonl(msg->magic);
    uint16_t flags_be = htons(msg->flags);
    const char *payload = msg->payload;
    size_t payload_len = msg->payload_len;
    unsigned char *encrypted = NULL;

    if (conn->server_pubkey && payload_len > 0) {
        encrypted = wcr_encrypt(conn->server_pubkey,
                                (const unsigned char *)payload, payload_len, &payload_len);
        if (!encrypted) {
            wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_send: encryption failed");
            return -1;
        }
        payload = (const char *)encrypted;
    }

    memcpy(header, &magic_be, 4);
    memcpy(header + 4, &flags_be, 2);
    write_be64(header + 6, (uint64_t)payload_len);

    if (send_all(conn->sockfd, header, WCR_HEADER_SIZE) != 0) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_send: failed to send header");
        free(encrypted);
        return -1;
    }

    if (payload_len > 0) {
        if (send_all(conn->sockfd, payload, payload_len) != 0) {
            wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_send: failed to send payload");
            free(encrypted);
            return -1;
        }
    }

    free(encrypted);
    return 0;
}

static char *recv_payload(wcr_socket sockfd, size_t payload_size)
{
    char *raw;
    size_t total_read;

    if (payload_size > WCR_PAYLOAD_MAX) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] recv_payload: refusing a %zu bytes payload", payload_size);
        return NULL;
    }
    if (payload_size == 0) {
        raw = malloc(1);
        if (raw)
            raw[0] = '\0';
        return raw;
    }

    raw = malloc(payload_size + 1);
    if (!raw) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] recv_payload: malloc failed for %zu bytes", payload_size);
        return NULL;
    }

    total_read = recv_all(sockfd, raw, payload_size);
    if (total_read != payload_size) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] recv_payload: connection lost at %zu/%zu", total_read, payload_size);
        free(raw);
        return NULL;
    }
    raw[payload_size] = '\0';
    return raw;
}

wcr_msg *wcr_recv(wcr_conn *conn)
{
    unsigned char header[WCR_HEADER_SIZE];
    uint32_t magic_be;
    uint16_t flags_be;
    size_t payload_size;
    char *raw;
    wcr_msg *msg;
    size_t n;

    n = recv_all(conn->sockfd, header, WCR_HEADER_SIZE);
    if (n != WCR_HEADER_SIZE) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_recv: failed to read header (got %zu)", n);
        return NULL;
    }

    memcpy(&magic_be, header, 4);
    memcpy(&flags_be, header + 4, 2);

    if (ntohl(magic_be) != WCR_MAGIC) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_recv: invalid magic 0x%08x", ntohl(magic_be));
        return NULL;
    }

    payload_size = read_be64(header + 6);
    raw = recv_payload(conn->sockfd, payload_size);
    if (!raw)
        return NULL;

    if (conn->encrypted && conn->client_privkey && payload_size > 0) {
        size_t decrypted_len;
        unsigned char *decrypted;

        decrypted = wcr_decrypt(conn->client_privkey,
                                (unsigned char *)raw, payload_size, &decrypted_len);
        free(raw);
        if (!decrypted) {
            wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_recv: decryption failed (payload was %zu bytes)", payload_size);
            return NULL;
        }
        raw = (char *)decrypted;
        payload_size = decrypted_len;
    }

    msg = calloc(1, sizeof(wcr_msg));
    if (!msg) {
        free(raw);
        return NULL;
    }
    msg->magic = WCR_MAGIC;
    msg->flags = ntohs(flags_be);
    msg->payload = raw;
    msg->payload_len = payload_size;
    return msg;
}

static int wait_connected(wcr_socket sockfd)
{
    fd_set wfds;
    fd_set efds;
    struct timeval tv;
    int rc;
    int so_error = 0;
    wcr_socklen len = sizeof(so_error);

    do {
        FD_ZERO(&wfds);
        FD_ZERO(&efds);
        FD_SET(sockfd, &wfds);
        FD_SET(sockfd, &efds);      /* Winsock reports a refused connection here */
        tv.tv_sec = WCR_IO_TIMEOUT_SEC;
        tv.tv_usec = 0;
        rc = select((int)sockfd + 1, NULL, &wfds, &efds, &tv);
    } while (rc < 0 && net_last_error() == NET_EINTR);

    if (rc == 0) {
        net_set_error(NET_ETIMEDOUT);
        return -1;
    }
    if (rc < 0)
        return -1;
    if (getsockopt(sockfd, SOL_SOCKET, SO_ERROR, (char *)&so_error, &len) != 0)
        return -1;
    if (so_error != 0) {
        net_set_error(so_error);
        return -1;
    }
    return 0;
}

static int connect_with_timeout(wcr_socket sockfd, const struct sockaddr *addr, wcr_socklen addrlen)
{
    int rc;
    int error;

    if (net_set_blocking(sockfd, 0) != 0)
        return -1;

    rc = connect(sockfd, addr, addrlen);
    if (rc != 0 && net_in_progress(net_last_error()))
        rc = wait_connected(sockfd);

    error = net_last_error();
    if (net_set_blocking(sockfd, 1) != 0)
        return -1;
    net_set_error(error);
    return rc != 0 ? -1 : 0;
}

static int resolve_host(const char *host, struct in_addr *out)
{
    struct addrinfo hints;
    struct addrinfo *found = NULL;

    if (inet_pton(AF_INET, host, out) == 1)
        return 0;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    if (getaddrinfo(host, NULL, &hints, &found) != 0 || !found)
        return -1;
    *out = ((struct sockaddr_in *)(void *)found->ai_addr)->sin_addr;
    freeaddrinfo(found);
    return 0;
}

/* connected socket, or WCR_INVALID_SOCKET (error already reported) */
static wcr_socket open_socket(const char *host, int port)
{
    struct sockaddr_in addr;
    wcr_socket sockfd;
    char reason[WCR_ERROR_TEXT_MAX];

    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_port = htons((unsigned short)port);
    if (resolve_host(host, &addr.sin_addr) != 0) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_open: cannot resolve host '%s'", host);
        return WCR_INVALID_SOCKET;
    }

    sockfd = socket(AF_INET, SOCK_STREAM, 0);
    if (sockfd == WCR_INVALID_SOCKET) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_open: socket() failed");
        return WCR_INVALID_SOCKET;
    }
    if (net_set_timeouts(sockfd, WCR_IO_TIMEOUT_SEC) != 0) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_open: cannot set socket timeouts");
        net_close(sockfd);
        return WCR_INVALID_SOCKET;
    }
    if (connect_with_timeout(sockfd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_open: connect() to %s:%d failed (%s)", host, port,
                 net_error_text(net_last_error(), reason, sizeof(reason)));
        net_close(sockfd);
        return WCR_INVALID_SOCKET;
    }
    return sockfd;
}

wcr_conn *wcr_open(const char *host, int port)
{
    wcr_conn *conn;

    if (!host) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_open: host is NULL");
        return NULL;
    }
    if (net_init() != 0) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_open: network initialisation failed");
        return NULL;
    }

    conn = calloc(1, sizeof(wcr_conn));
    if (!conn) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_open: calloc failed");
        net_cleanup();
        return NULL;
    }

    conn->sockfd = open_socket(host, port);
    if (conn->sockfd == WCR_INVALID_SOCKET) {
        free(conn);
        net_cleanup();
        return NULL;
    }

    wcr_emit(NULL, WCR_EVENT_DEBUG, "[DEBUG] wcr_open: connected to %s:%d", host, port);
    return conn;
}

void wcr_close(wcr_conn *conn)
{
    if (!conn)
        return;

    if (conn->sockfd != WCR_INVALID_SOCKET) {
        wcr_msg *goodbye = wcr_msg_new("{\"action\":\"goodbye\",\"data\":{}}", 0);
        if (goodbye) {
            wcr_send(conn, goodbye);
            wcr_msg_free(goodbye);
        }
        net_close(conn->sockfd);
        net_cleanup();
    }

    if (conn->client_privkey)
        EVP_PKEY_free(conn->client_privkey);
    if (conn->server_pubkey)
        EVP_PKEY_free(conn->server_pubkey);

    free(conn);
}

static char *build_init_rsa_payload(const char *escaped_pem)
{
    size_t payload_size = strlen(escaped_pem) + WCR_JSON_OVERHEAD;
    char *payload = malloc(payload_size);

    if (!payload)
        return NULL;
    (void)snprintf(payload, payload_size,
                   "{\"action\":\"init_rsa\",\"data\":{\"key\":\"%s\"}}",
                   escaped_pem);
    return payload;
}

static int check_response_code(const char *response)
{
    cJSON *root = cJSON_Parse(response);
    cJSON *code = root ? cJSON_GetObjectItemCaseSensitive(root, "code") : NULL;
    int ok = code && cJSON_IsNumber(code) && code->valueint == 0;

    cJSON_Delete(root);
    return ok ? 0 : -1;
}

int wcr_handshake(wcr_conn *conn, const char *server_pubkey_pem)
{
    EVP_PKEY *client_key;
    char *escaped_pem;
    char *init_payload;
    wcr_msg *req;
    wcr_msg *resp;

    if (!conn) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_handshake: NULL argument");
        return -1;
    }

    if (server_pubkey_pem) {
        conn->server_pubkey = parse_pubkey_pem(server_pubkey_pem);
        if (!conn->server_pubkey) {
            wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_handshake: failed to parse server public key");
            return -1;
        }
    }

    client_key = generate_rsa_keypair();
    if (!client_key) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_handshake: RSA keygen failed");
        return -1;
    }

    escaped_pem = serialize_pubkey_pem(client_key);
    if (!escaped_pem) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_handshake: failed to serialize client pubkey");
        EVP_PKEY_free(client_key);
        return -1;
    }

    conn->client_privkey = client_key;
    conn->encrypted = 1;

    init_payload = build_init_rsa_payload(escaped_pem);
    free(escaped_pem);
    if (!init_payload)
        return -1;

    req = wcr_msg_new(init_payload, 0);
    free(init_payload);
    if (!req)
        return -1;
    if (wcr_send(conn, req) != 0) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_handshake: failed to send init_rsa");
        wcr_msg_free(req);
        return -1;
    }
    wcr_msg_free(req);

    resp = wcr_recv(conn);
    if (!resp || !resp->payload) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_handshake: no response to init_rsa");
        wcr_msg_free(resp);
        return -1;
    }

    if (check_response_code(resp->payload) != 0) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_handshake: init_rsa rejected: %s", resp->payload);
        wcr_msg_free(resp);
        return -1;
    }

    wcr_msg_free(resp);
    wcr_emit(NULL, WCR_EVENT_DEBUG, "[DEBUG] wcr_handshake: encryption established");
    return 0;
}

char *wcr_send_recv(wcr_conn *conn, const char *json_payload)
{
    wcr_msg *req;
    wcr_msg *resp;
    char *result;

    if (!conn || !json_payload) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_send_recv: NULL argument");
        return NULL;
    }

    req = wcr_msg_new(json_payload, 0);
    if (!req)
        return NULL;
    if (wcr_send(conn, req) != 0) {
        wcr_msg_free(req);
        return NULL;
    }
    wcr_msg_free(req);

    resp = wcr_recv(conn);
    if (!resp)
        return NULL;
    result = resp->payload;
    resp->payload = NULL;
    wcr_msg_free(resp);
    return result;
}

static int extract_session_id(const char *json, char *out, size_t out_sz)
{
    const char *key = "\"session_id\"";
    const char *p = strstr(json, key);
    size_t i = 0;

    if (!p)
        return -1;
    p += strlen(key);
    while (*p == ' ' || *p == ':' || *p == '\t')
        p++;
    while (*p && *p != ',' && *p != '}' && *p != ' ' && i < out_sz - 1)
        out[i++] = *p++;
    out[i] = '\0';
    return (i > 0) ? 0 : -1;
}

static char *wcr_build_payload_va(const char *action,
                                  const char *session_id,
                                  const char *fmt, va_list args)
{
    int needed;
    int offset;
    char *buf;
    va_list args_copy;

    if (fmt) {
        va_copy(args_copy, args);
        needed = vsnprintf(NULL, 0, fmt, args_copy);
        va_end(args_copy);
        if (needed < 0)
            return NULL;
    } else {
        needed = 0;
    }

    needed += WCR_JSON_OVERHEAD + (int)strlen(action)
        + (session_id ? (int)strlen(session_id) : 0);

    buf = malloc((size_t)needed);
    if (!buf)
        return NULL;

    if (session_id) {
        offset = snprintf(buf, (size_t)needed,
                          "{\"action\":\"%s\",\"data\":{\"session_id\":%s", action, session_id);
    } else {
        offset = snprintf(buf, (size_t)needed,
                          "{\"action\":\"%s\",\"data\":{", action);
    }
    if (fmt) {
        if (session_id)
            buf[offset++] = ',';
        va_copy(args_copy, args);
        offset += vsnprintf(buf + offset, (size_t)(needed - offset), fmt, args_copy);
        va_end(args_copy);
    }
    buf[offset++] = '}';
    buf[offset++] = '}';
    buf[offset] = '\0';
    return buf;
}

static char *wcr_build_payload(const char *action,
                               const char *session_id, const char *fmt, ...)
{
    char *result;
    va_list args;

    va_start(args, fmt);
    result = wcr_build_payload_va(action, session_id, fmt, args);
    va_end(args);
    return result;
}

/* the server answers errors as {"message": "...", "code": 1} instead of the content */
static int is_error_reply(const char *response)
{
    cJSON *root;
    cJSON *code;
    cJSON *message;
    int is_error;

    if (!response || response[0] != '{')
        return 0;
    root = cJSON_Parse(response);
    code = root ? cJSON_GetObjectItemCaseSensitive(root, "code") : NULL;
    message = root ? cJSON_GetObjectItemCaseSensitive(root, "message") : NULL;
    is_error = code && cJSON_IsNumber(code) && code->valueint != 0;
    if (is_error)
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] server: %s",
                 cJSON_IsString(message) ? message->valuestring : "request refused");
    cJSON_Delete(root);
    return is_error;
}

/* access keys are free text: escape them ("..." quotes included) */
static char *json_quote(const char *text)
{
    cJSON *item = cJSON_CreateString(text);
    char *quoted = item ? cJSON_PrintUnformatted(item) : NULL;

    cJSON_Delete(item);
    return quoted;
}

static char *wcr_request(wcr_conn *conn, const char *action, const char *fmt, ...)
{
    char *payload;
    char *result;
    va_list args;

    if (!conn || conn->session_id[0] == '\0')
        return NULL;

    if (fmt) {
        va_start(args, fmt);
        payload = wcr_build_payload_va(action, conn->session_id, fmt, args);
        va_end(args);
    } else {
        payload = wcr_build_payload(action, conn->session_id, NULL);
    }
    if (!payload)
        return NULL;
    result = wcr_send_recv(conn, payload);
    free(payload);
    if (is_error_reply(result)) {
        free(result);
        return NULL;
    }
    return result;
}

int wcr_auth(wcr_conn *conn, const char *access_key)
{
    char *payload;
    char *response;
    char *quoted_key;

    if (!conn)
        return -1;

    quoted_key = json_quote(access_key ? access_key : "");
    if (!quoted_key)
        return -1;
    payload = wcr_build_payload("user", NULL, "\"password\":%s", quoted_key);
    cJSON_free(quoted_key);
    if (!payload)
        return -1;

    response = wcr_send_recv(conn, payload);
    free(payload);
    if (!response) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_auth: no response");
        return -1;
    }

    if (extract_session_id(response, conn->session_id, sizeof(conn->session_id)) == 0) {
        free(response);
        wcr_emit(NULL, WCR_EVENT_DEBUG, "[DEBUG] wcr_auth: authenticated, session_id=%s", conn->session_id);
        return 0;
    }

    wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_auth: access refused, check the access key and the public key of this source");
    free(response);
    return -1;
}

char *wcr_get_listing(wcr_conn *conn)
{
    return wcr_request(conn, "get_listing", NULL);
}

char *wcr_get_hash(wcr_conn *conn)
{
    return wcr_request(conn, "get_hash", NULL);
}

char *wcr_get_package_listing(wcr_conn *conn, const char *package_name)
{
    if (!package_name)
        return NULL;
    return wcr_request(conn, "get_package_listing",
                       "\"package_name\":\"%s\"", package_name);
}

char *wcr_get_package_metadata(wcr_conn *conn, const char *package_name, const char *location_hash)
{
    if (!package_name || !location_hash)
        return NULL;
    return wcr_request(conn, "get_package_metadata",
                       "\"package_name\":\"%s\",\"location_hash\":\"%s\"",
                       package_name, location_hash);
}

int wcr_download_file(wcr_conn *conn, const char *package_name, const char *location_hash, const char *local_path)
{
    char *payload;
    wcr_msg *req;
    wcr_msg *resp;
    FILE *fp;
    size_t written;

    if (!conn || !package_name || !location_hash || !local_path)
        return -1;

    payload = wcr_build_payload("get_file", conn->session_id,
                                "\"package_name\":\"%s\",\"location_hash\":\"%s\"",
                                package_name, location_hash);
    if (!payload)
        return -1;

    req = wcr_msg_new(payload, 0);
    free(payload);
    if (!req)
        return -1;
    if (wcr_send(conn, req) != 0) {
        wcr_msg_free(req);
        return -1;
    }
    wcr_msg_free(req);

    resp = wcr_recv(conn);
    if (!resp || !resp->payload) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_download_file: no response for '%s'", package_name);
        wcr_msg_free(resp);
        return -1;
    }

    if (is_error_reply(resp->payload)) {
        wcr_msg_free(resp);
        return -1;
    }

    fp = fopen(local_path, "wb");
    if (!fp) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_download_file: cannot open %s", local_path);
        wcr_msg_free(resp);
        return -1;
    }

    written = fwrite(resp->payload, 1, resp->payload_len, fp);
    if (fclose(fp) != 0 || written != resp->payload_len) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] wcr_download_file: cannot write %s (disk full?)", local_path);
        (void)remove(local_path);
        wcr_msg_free(resp);
        return -1;
    }

    wcr_emit(NULL, WCR_EVENT_DEBUG, "[DEBUG] wcr_download_file: saved %zu bytes to %s", resp->payload_len, local_path);
    wcr_msg_free(resp);
    return 0;
}

int wcr_parse_host_port(const char *source_uri, char *host, size_t host_sz, int *port)
{
    const char *start = source_uri;
    const char *colon;
    size_t len;
    long value = WCR_DEFAULT_PORT;

    if (!source_uri || !host || host_sz == 0 || !port)
        return -1;
    if (strncmp(start, WCR_URL_SCHEME, strlen(WCR_URL_SCHEME)) == 0)
        start += strlen(WCR_URL_SCHEME);
    colon = strrchr(start, ':');
    len = colon ? (size_t)(colon - start) : strlen(start);
    if (len == 0 || len >= host_sz || (colon && parse_long(colon + 1, 1, WCR_PORT_MAX, &value) != 0)) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] invalid WCR address '%s', expected host[:port]", source_uri);
        return -1;
    }
    memcpy(host, start, len);
    host[len] = '\0';
    *port = (int)value;
    return 0;
}

static int secure_connection(const wcr_state *state, wcr_conn *conn, const wcr_source *src)
{
    const char *path = (src && src->server_pubkey_path) ? src->server_pubkey_path : getenv("WCR_PUBKEY");
    char *pem;
    int rc;

    if (!path)
        return 0;
    pem = read_file_text(path);
    if (!pem) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wcr_connect_source: cannot read pubkey %s", path);
        return -1;
    }
    rc = wcr_handshake(conn, pem);
    free(pem);
    if (rc != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wcr_connect_source: handshake failed");
        return -1;
    }
    wcr_emit(state, WCR_EVENT_INFO, "[INFO] wcr_connect_source: RSA encryption established");
    return 0;
}

wcr_conn *wcr_connect_source(const wcr_state *state, const char *source_uri)
{
    const wcr_source *src = wcr_state_find_source(state, source_uri);
    const char *access_key = (src && src->access_key) ? src->access_key : getenv("WCR_ACCESS");
    char host[WCR_HOST_MAX];
    wcr_conn *conn;
    int port;

    if (wcr_parse_host_port(source_uri, host, sizeof(host), &port) != 0)
        return NULL;
    conn = wcr_open(host, port);
    if (!conn)
        return NULL;
    if (secure_connection(state, conn, src) != 0 || wcr_auth(conn, access_key ? access_key : "") != 0) {
        wcr_close(conn);
        return NULL;
    }
    return conn;
}
