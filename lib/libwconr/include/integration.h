#ifndef INTEGRATION_H_
    #define INTEGRATION_H_

    #include "libwconr.h"

    /*
     * Everything a package registers outside of its own files: environment
     * variables, PATH, registry values, shortcuts, services, watched folders.
     *
     * Each change is written to <package dir>/.INTEGRATION, one tab separated
     * line per change, and undone from there on uninstall: a package has nothing
     * to declare in its uninstall section.
     *
     * The first package that claims something keeps it: when another one is
     * already the owner (e.g. two versions side by side defining JAVA_HOME), the
     * change is skipped with a warning.
     */
    #define INTEGRATION_JOURNAL     ".INTEGRATION"
    #define INTEGRATION_LINE_MAX    8192
    #define INTEGRATION_FIELDS_MAX  8

    #define INTEGRATION_ENV         "env"
    #define INTEGRATION_PATH        "path"
    #define INTEGRATION_REGISTRY    "registry"
    #define INTEGRATION_SHORTCUT    "shortcut"
    #define INTEGRATION_SERVICE     "service"
    #define INTEGRATION_WATCH       "watch"
    #define INTEGRATION_LAUNCHER    "launcher"

    #define SHORTCUT_START_MENU     "start_menu"
    #define SHORTCUT_DESKTOP        "desktop"

    #define REGISTRY_STRING         "string"
    #define REGISTRY_EXPAND         "expand"
    #define REGISTRY_DWORD          "dword"

    /* the package being installed or removed */
    struct integration_ctx_s {
        const wcr_state *state;
        const char *name;
        const char *version;
        const char *dir;            /* package directory, holds the journal */
        int side_by_side;           /* another version already uses the same prefix */
    };

    struct shortcut_s {
        const char *name;
        const char *target;
        const char *args;
        const char *icon;
        const char *location;       /* start_menu | desktop */
    };

    /* All return 0 on success (or when skipped with a warning), -1 on failure */
    int integration_env(const struct integration_ctx_s *ctx, const char *name, const char *value);
    int integration_path_add(const struct integration_ctx_s *ctx, const char *path);
    int integration_registry(const struct integration_ctx_s *ctx, const char *key, const char *name,
                             const char *type, const char *value);
    int integration_shortcut(const struct integration_ctx_s *ctx, const struct shortcut_s *shortcut);
    int integration_service(const struct integration_ctx_s *ctx, const char *name, const char *command,
                            const char *description);
    int integration_watch(const struct integration_ctx_s *ctx, const char *path, const char *command);

    /* <bin_dir>/<exe>-<version> for every program of target_dir */
    int integration_launchers(const struct integration_ctx_s *ctx, const char *bin_dir, const char *target_dir);

    /* undoes every change of the journal, last one first, then deletes the journal */
    int integration_revert(const struct integration_ctx_s *ctx);

#endif /* !INTEGRATION_H_ */
