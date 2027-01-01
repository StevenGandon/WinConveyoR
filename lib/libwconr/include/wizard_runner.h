#ifndef WIZARD_RUNNER_H_
    #define WIZARD_RUNNER_H_

    #include "libwconr.h"

    /* files shipped inside a packaged archive (see wcrpackager) */
    #define WIZARD_FILE_NAME    ".WIZARD"
    #define WIZARD_PAYLOAD_NAME "package.tar.gz"
    #define WIZARD_FILES_DIR    "files"

    #define WIZARD_PATH_MAX     1024

    /* install prefix: defaults are per-user, no admin rights needed */
    #define WIZARD_DEFAULT_PREFIX_POSIX ".local"
    #define WIZARD_DEFAULT_PREFIX_WIN   "Programs"

    /* standard subdirs exposed as ${MACHINE_BIN}, ${MACHINE_LIB}... */
    #define WIZARD_SUBDIR_BIN       "bin"
    #define WIZARD_SUBDIR_LIB       "lib"
    #define WIZARD_SUBDIR_INCLUDE   "include"
    #define WIZARD_SUBDIR_MAN       "share/man"


    /* a second version sharing a prefix lives in <prefix>/versions/<name>/<version> */
    #define WIZARD_VERSIONS_DIR     "versions"

    /* one version of a package, unpacked in dir */
    struct package_ref_s {
        const char *name;
        const char *version;
        const char *dir;
    };

    /* what an upgrade keeps from the replaced version */
    struct wizard_answers_s {
        char *prefix;
        char **values;              /* "NAME=value", from the replaced version */
        size_t values_count;
        const char **merged;        /* values + those given for this install */
    };

    /*
     * Runs the install procedure of the package unpacked in ref->dir.
     * If a .WIZARD is present: extracts the payload into files/ then runs the
     * install section matching the current OS, with files/ as working directory.
     * Variables ${PREFIX}, ${MACHINE_BIN|LIB|INCLUDE|MAN}, ${PKG_NAME},
     * ${PKG_VERSION}, ${PKG_DIR}, ${USER} and the package options (answers in opts,
     * else defaults) are available to the steps. opts NULL / opts->prefix NULL =
     * per-user default.
     * When another version already uses that prefix, this one gets its own
     * (WIZARD_VERSIONS_DIR) and its programs are reachable as <program>-<version>.
     * opts->procedure (F30): a compiled .WIZARD that replaces the package one;
     * it is copied into the package dir so uninstall runs the same procedure.
     * On failure, what was already done is undone.
     * Packages without .WIZARD are left untouched (returns 0).
     */
    int wizard_install(const wcr_state *state, const struct package_ref_s *ref, const wcr_install_opts *opts);

    /*
     * Undoes the system integration of an installed package, then runs its
     * uninstall section (if it has a .WIZARD) with the prefix and option values
     * saved at install time; purge != 0 also runs its purge section (user data).
     * Must be called before the package directory is removed.
     */
    int wizard_uninstall(const wcr_state *state, const struct package_ref_s *ref, int purge);

    /*
     * Completes opts with the prefix and the answers given when the replaced
     * version was installed; what opts already holds wins. opts points into
     * kept: release it with wizard_free_answers after the install.
     */
    int wizard_keep_answers(const wcr_state *state, const char *name, const char *version,
                            wcr_install_opts *opts, struct wizard_answers_s *kept);
    void wizard_free_answers(struct wizard_answers_s *kept);

    /*
     * Lists the options declared by the package unpacked in pkg_dir (or by
     * the procedure file when not NULL), defaults resolved against prefix
     * (NULL = per-user default). count = 0 if none.
     */
    int wizard_list_options(const wcr_state *state, const char *pkg_dir, const char *procedure,
                            const char *package_name, const char *prefix,
                            wcr_pkg_option **out, size_t *out_count);

#endif /* !WIZARD_RUNNER_H_ */
