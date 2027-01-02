#ifndef LIBWCONR_H_
    #define LIBWCONR_H_

    #include <stddef.h>
    #include "wcr_event.h"

    #ifdef _WIN32
        #ifndef WIN32_LEAN_AND_MEAN
            #define WIN32_LEAN_AND_MEAN
        #endif
        #include <windows.h>
        typedef CRITICAL_SECTION wcr_mutex;
    #else
        #include <pthread.h>
        typedef pthread_mutex_t wcr_mutex;
    #endif

    /* ==== enums ==== */

    /* architectures */
    enum SUPPORTED_ARCHITECTURES {
        UNSUPPORTED_ARCH = -(1 << 0),
        X86_64_ARCH = (1 << 0),
        ARM64_ARCH = (1 << 1),
        I686_ARCH = (1 << 2)
    };

    /* os */
    enum SUPPORTED_PLATFORMS {
        UNSUPPORTED_PLTF = -(1 << 0),
        NT_PLTF = (1 << 0),
        DARWIN_PLTF = (1 << 1),
        GEN_LINUX_PLTF = (1 << 2)
    };

    /* transport protocols */
    typedef enum {
        PROT_HTTP = 0,
        PROT_WCR = 1
    } protocol_type;

    /* ==== structs definition ==== */

    /* current system infos */
    struct wcr_system_s {
        short arch;     // system architecture
        short platform; // system operating system
    };

    /* a single configured source (mirror) */
    struct wcr_source_s {
        char *url;
        protocol_type proto;
        char *access_key;           // password of the source
        char *server_pubkey_path;   // WCR protocol: public key of the server (PEM), encrypts the exchanges
        char *access_user;          // HTTP(S): user name sent with the access key, "wcr" if NULL
        char *ca_file;              // HTTPS: certificate trusted for this source, instead of the system ones (PEM)
        char *client_cert;          // HTTPS: certificate shown to the server (PEM)
        char *client_key;           // HTTPS: its private key, NULL if it is in the same file (PEM)
    };

    /* protection of a source: NULL or "" where nothing is needed, see wcr_source_s */
    struct wcr_source_auth_s {
        const char *access_key;
        const char *server_pubkey_path;
        const char *access_user;
        const char *ca_file;
        const char *client_cert;
        const char *client_key;
    };

    /* current state datas of the program */
    struct wcr_state_s {
        struct wcr_system_s system_informations; // system information about current machine / target machine
        char *cache_path;                        // user-configured cache directory
        char *assets_path;                       // directory holding wizard instruction sets (instructions_v0.xml)
        char *config_path;                       // path to config file for auto-save
        struct wcr_source_s **sources;           // configured mirrors
        size_t sources_count;                    // number of configured mirrors
        wcr_mutex lock;                          // mutex for thread-safe access
        wcr_event_callback_t event_callback;     // user-registered event callback (or NULL)
        void *event_user_data;                   // opaque pointer passed to callback
    };

    /* ==== types definition ==== */

    /* installed package entry */
    struct wcr_installed_pkg_s {
        char *name;
        char *version;
        int is_dependency;
    };

    /* available package entry (from pkgs.list cache) */
    struct wcr_available_pkg_s {
        char *name;
        char *version;
    };

    #include "pkg_parsing.h"

    /* hash verification result */
    struct wcr_hash_check_s {
        char *expected;
        char *actual;
        int match;
    };

    /* install options (NULL fields = defaults) */
    struct wcr_install_opts_s {
        const char *prefix;             // install prefix used for ${PREFIX}, ${MACHINE_BIN}... (default: ~/.local or %LOCALAPPDATA%/Programs)
        const char **option_values;     // "NAME=value" answers to the package options (missing = default)
        size_t option_values_count;     // number of entries in option_values
        const char *procedure;          // compiled .WIZARD replacing the package procedure (NULL = package one)
        const char *replace_version;    // upgrade: installed version to replace; its prefix and answers are reused (NULL = none)
    };

    /* a field declared by a package (options: section of its wizard) */
    struct wcr_pkg_option_s {
        char *name;             // variable name (${NAME} in the steps)
        char *type;             // path | user | mode | string
        char *prompt;           // question shown to the user
        char *default_value;    // default, ${VAR} already resolved with the given prefix
    };

    typedef struct wcr_state_s wcr_state;
    typedef struct wcr_system_s wcr_system;
    typedef struct wcr_source_s wcr_source;
    typedef struct wcr_source_auth_s wcr_source_auth;
    typedef struct wcr_installed_pkg_s wcr_installed_pkg;
    typedef struct wcr_available_pkg_s wcr_available_pkg;
    typedef struct wcr_pkg_variant_s wcr_pkg_variant;
    typedef struct wcr_pkg_metadata_s wcr_pkg_metadata;
    typedef struct wcr_hash_check_s wcr_hash_check;
    typedef struct wcr_install_opts_s wcr_install_opts;
    typedef struct wcr_pkg_option_s wcr_pkg_option;

    /* ==== high level interfaces ====  */

    struct wcr_state_s *new_state(void);
    void close_state(struct wcr_state_s *__s);
    int download_package(const char *http_address, const char *location);
    int write_state(const struct wcr_state_s *state, const char *filepath);
    struct wcr_state_s *load_state(const char *filepath);
    int wcr_state_add_source(struct wcr_state_s *state, protocol_type proto, const char *url);
    int wcr_state_remove_source(struct wcr_state_s *state, const char *url);
    const struct wcr_source_s *wcr_state_find_source(const struct wcr_state_s *state, const char *url);
    int wcr_source_set_auth(struct wcr_state_s *state, size_t index, const char *access_key, const char *server_pubkey_path);
    int wcr_source_configure(struct wcr_state_s *state, size_t index, const struct wcr_source_auth_s *auth);
    int sync_package_list(const struct wcr_state_s *state, protocol_type proto, const char *source_uri);
    int check_package_list(const struct wcr_state_s *state, protocol_type proto, const char *source_uri, struct wcr_hash_check_s *out);
    int wcr_version_compare(const char *a, const char *b);
    int install_package(const struct wcr_state_s *state, protocol_type proto, const char *source_uri, const char *package_name);
    int install_package_opts(const struct wcr_state_s *state, protocol_type proto, const char *source_uri, const char *package_name, const struct wcr_install_opts_s *opts);
    int get_package_options(const struct wcr_state_s *state, protocol_type proto, const char *source_uri, const char *package_name, const char *prefix, struct wcr_pkg_option_s **out, size_t *out_count);
    int get_procedure_options(const struct wcr_state_s *state, const char *package_name, const char *procedure, const char *prefix, struct wcr_pkg_option_s **out, size_t *out_count);
    void free_package_options(struct wcr_pkg_option_s *list, size_t count);
    int uninstall_package(const struct wcr_state_s *state, const char *package_name);
    /* deletes the downloaded archives; *out_size (may be NULL) gets the bytes freed */
    int clean_cache(const struct wcr_state_s *state, size_t *out_size);
    /* makes the running operation and the next ones fail quickly, undoing what they began;
     * callable from a signal handler or another thread */
    void wcr_cancel(void);
    int wcr_is_cancelled(void);
    int purge_package(const struct wcr_state_s *state, const char *package_name);
    int record_installed(const struct wcr_state_s *state, const char *name, const char *version, int is_dependency);
    int remove_installed(const struct wcr_state_s *state, const char *name);
    int list_installed(const struct wcr_state_s *state, struct wcr_installed_pkg_s **out, size_t *out_count);
    void free_installed_list(struct wcr_installed_pkg_s *list, size_t count);
    int search_available(const struct wcr_state_s *state, const char *query,
                         struct wcr_available_pkg_s **out, size_t *out_count);
    void free_available_list(struct wcr_available_pkg_s *list, size_t count);
    int list_package_variants(const struct wcr_state_s *state, protocol_type proto,
                              const char *source_uri, const char *package_name,
                              struct wcr_pkg_variant_s **out, size_t *out_count);
    void free_variant_list(struct wcr_pkg_variant_s *list, size_t count);
    int get_package_metadata(const struct wcr_state_s *state, protocol_type proto,
                             const char *source_uri, const char *package_spec,
                             struct wcr_pkg_metadata_s *out);
    void free_package_metadata(struct wcr_pkg_metadata_s *meta);
    int verify_cached_package(const struct wcr_state_s *state, protocol_type proto,
                              const char *source_uri, const char *package_spec,
                              struct wcr_hash_check_s *out);
    void free_hash_check(struct wcr_hash_check_s *check);
    void wcr_set_event_callback(struct wcr_state_s *state, wcr_event_callback_t callback, void *user_data);

    /* ==== low level interfaces ==== */

#endif /* !LIBWCONR_H_ */
