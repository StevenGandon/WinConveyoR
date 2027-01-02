#ifndef REPLACE_PACKAGE_H_
    #define REPLACE_PACKAGE_H_

    #include "wizard_runner.h"

    /*
     * An installed version taken out to make room for another one. Its files are kept until the
     * new version works, so that a failed upgrade gives back the package that was there.
     */
    struct replaced_package_s {
        char *version;                  /* NULL: nothing was replaced */
        int is_dependency;
        char *aside;                    /* where its files wait */
        wcr_install_opts opts;          /* its prefix and answers */
        struct wizard_answers_s answers;
    };

    /* uninstalls a version and puts its files aside; does nothing if it is not installed */
    int replace_begin(const wcr_state *state, const char *name, const char *version, struct replaced_package_s *out);
    /* installs it again */
    void replace_undo(const wcr_state *state, const char *name, struct replaced_package_s *replaced);
    /* deletes its files */
    void replace_commit(const wcr_state *state, struct replaced_package_s *replaced);

#endif /* !REPLACE_PACKAGE_H_ */
