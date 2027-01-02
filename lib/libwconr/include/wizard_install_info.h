#ifndef WIZARD_INSTALL_INFO_H_
    #define WIZARD_INSTALL_INFO_H_

    #include "wizard_private.h"
    #include "wizard_options.h"

    /*
     * <package dir>/.INSTALL remembers what was chosen at install time:
     *     prefix=/home/me/.local/versions/demo/2.0.0     where this version lives
     *     base_prefix=/home/me/.local                    the one that was asked for
     *     var.INSTALL_DIR=/home/me/.local/share/demo     resolved, reused by uninstall
     *     answer.INSTALL_DIR=${PREFIX}/share/demo        typed by the user, reused by upgrades
     */
    #define WIZARD_INSTALL_INFO     ".INSTALL"
    #define WIZARD_PREFIX_KEY       "prefix="
    #define WIZARD_BASE_PREFIX_KEY  "base_prefix="
    #define WIZARD_VAR_KEY          "var."
    #define WIZARD_ANSWER_KEY       "answer."
    #define WIZARD_INFO_LINE_MAX    8192

    struct wizard_info_s {
        const char *prefix;
        const char *base_prefix;
        const struct wizard_option_s *options;
        size_t options_count;
        const wcr_install_opts *opts;   /* answers of the user, may be NULL */
    };

    int wizard_info_save(const char *pkg_dir, struct _wizard_vm_s *vm, const struct wizard_info_s *info);

    /* reads one saved prefix (WIZARD_PREFIX_KEY or WIZARD_BASE_PREFIX_KEY), -1 if absent */
    int wizard_info_load(const char *pkg_dir, const char *key, char *out, size_t size);

    /* defines every saved option value in the VM (0 if no file) */
    int wizard_info_load_vars(const char *pkg_dir, struct _wizard_vm_s *vm);

    /* reads the "NAME=value" answers of the user; release each string and the array */
    int wizard_info_load_answers(const char *pkg_dir, char ***out, size_t *out_count);

#endif /* !WIZARD_INSTALL_INFO_H_ */
