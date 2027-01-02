#ifndef WCR_CLIENT_H_
    #define WCR_CLIENT_H_

    #include <stdint.h>
    #include <stddef.h>
    #include <limits.h>
    #include "net_compat.h"
    #include "libwconr.h"
    #include <openssl/evp.h>

    #define WCR_MAGIC 0xffc407ec
    #define WCR_DEFAULT_PORT 1674
    #define WCR_HEADER_SIZE 14
    #define WCR_RSA_KEY_SIZE 2048
    #define WCR_RSA_KEY_BYTES (WCR_RSA_KEY_SIZE / 8)
    #define WCR_AES_KEY_SIZE 32
    #define WCR_AES_IV_SIZE 16
    #define WCR_JSON_OVERHEAD 128
    #define WCR_PORT_MAX 65535
    #define WCR_HOST_MAX 256
    #define WCR_ERROR_TEXT_MAX 256
    #define WCR_URL_SCHEME "wcr://"
    #define WCR_PAYLOAD_MAX ((size_t)INT_MAX)   /* larger sizes are corrupted frames (and overflow OpenSSL) */

    #ifndef WCR_IO_TIMEOUT_SEC
        #define WCR_IO_TIMEOUT_SEC 15
    #endif

    typedef struct wcr_msg_s {
        uint32_t magic;
        uint16_t flags;
        char *payload;
        size_t payload_len;
    } wcr_msg;

    wcr_msg *wcr_msg_new(const char *payload, uint16_t flags);
    void wcr_msg_free(wcr_msg *msg);

    typedef struct wcr_conn_s {
        wcr_socket sockfd;
        char session_id[64];
        EVP_PKEY *client_privkey;
        EVP_PKEY *server_pubkey;
        int encrypted;
    } wcr_conn;

    wcr_conn *wcr_open(const char *host, int port);
    void wcr_close(wcr_conn *conn);
    int wcr_handshake(wcr_conn *conn, const char *server_pubkey_pem);
    int wcr_auth(wcr_conn *conn, const char *access_key);
    int wcr_send(wcr_conn *conn, const wcr_msg *msg);
    wcr_msg *wcr_recv(wcr_conn *conn);
    char *wcr_send_recv(wcr_conn *conn, const char *json_payload);

    char *wcr_get_listing(wcr_conn *conn);
    char *wcr_get_hash(wcr_conn *conn);
    char *wcr_get_package_listing(wcr_conn *conn, const char *package_name);
    char *wcr_get_package_metadata(wcr_conn *conn, const char *package_name, const char *location_hash);
    int wcr_download_file(wcr_conn *conn, const char *package_name, const char *location_hash, const char *local_path);

    /* "host[:port]" or "wcr://host[:port]" (default port WCR_DEFAULT_PORT) */
    int wcr_parse_host_port(const char *source_uri, char *host, size_t host_sz, int *port);

    /* opens, encrypts (if the source has a public key) and authenticates; NULL on failure */
    wcr_conn *wcr_connect_source(const wcr_state *state, const char *source_uri);

#endif /* !WCR_CLIENT_H_ */
