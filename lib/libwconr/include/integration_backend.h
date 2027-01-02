#ifndef INTEGRATION_BACKEND_H_
    #define INTEGRATION_BACKEND_H_

    #include "integration.h"

    /*
     * Implemented once per system (integration_win.c, integration_posix.c).
     * integration.c has already validated the arguments and checked that no other
     * package owns the change. Each apply function writes its own journal line,
     * once the change is effective.
     */
    int backend_env(const struct integration_ctx_s *ctx, const char *name, const char *value);
    int backend_path_add(const struct integration_ctx_s *ctx, const char *path);
    int backend_registry(const struct integration_ctx_s *ctx, const char *key, const char *name,
                         const char *type, const char *value);
    int backend_shortcut(const struct integration_ctx_s *ctx, const struct shortcut_s *shortcut);
    int backend_service(const struct integration_ctx_s *ctx, const char *name, const char *command,
                        const char *description);
    int backend_launchers(const struct integration_ctx_s *ctx, const char *bin_dir, const char *target_dir);

    /* undoes one journal line; fields[0] is its kind */
    int backend_revert(const struct integration_ctx_s *ctx, char *const fields[], size_t count);
    /* called once after a series of changes or reverts */
    void backend_notify(void);

    /* ── provided by integration.c ── */

    /* appends one line: kind then every string until NULL */
    int journal_append(const struct integration_ctx_s *ctx, const char *kind, ...);
    /* 1 if another installed package has a line starting with kind, first (and second if not NULL) */
    int is_claimed(const struct integration_ctx_s *ctx, const char *kind, const char *first, const char *second);

#endif /* !INTEGRATION_BACKEND_H_ */
