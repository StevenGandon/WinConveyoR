#ifndef PKG_REGISTRY_H_
    #define PKG_REGISTRY_H_

    #include "libwconr.h"

    #define INSTALLED_LIST_FILE "installed.list"
    #define REGISTRY_LINE_MAX 1024

    /* <cache>/lists/<source>.list : packages offered by one source
     * <cache>/lists/<source>.hash : checksum announced by the source when it was fetched */
    #define SOURCE_LISTS_DIR "lists"
    #define SOURCE_LIST_EXT ".list"
    #define SOURCE_HASH_EXT ".hash"

    /*
     * Looks for the installed versions of a package (version NULL = all).
     * Returns how many match; if out is not NULL and the result is > 0 it gets
     * the most recent one (release it with free_installed_entry).
     */
    size_t find_installed(const wcr_state *state, const char *name, const char *version,
                          wcr_installed_pkg *out);
    void free_installed_entry(wcr_installed_pkg *entry);

    /*
     * Directory holding the files of an installed version: <cache>/packages/<name>@<version>,
     * so several versions coexist. Versions before 1.1 used <cache>/packages/<name>: that
     * one is returned when only it exists. Heap string, NULL on failure.
     */
    char *installed_package_dir(const wcr_state *state, const char *name, const char *version);
    char *new_package_dir(const wcr_state *state, const char *name, const char *version);

    /* working folders next to them, during an install: the new files, the files being replaced */
    #define PACKAGE_NEW_PREFIX ".new-"
    #define PACKAGE_OLD_PREFIX ".old-"
    char *package_side_dir(const wcr_state *state, const char *prefix, const char *name, const char *version);

    /* packages an installed one depends on, one specifier per line, in its folder */
    #define PACKAGE_DEPENDS_FILE ".DEPENDS"
    int save_depends(const char *dir, char *const *depends, size_t count);
    /* nothing for a package installed before that file existed; release with free_string_array */
    int load_depends(const char *dir, char ***out, size_t *out_count);

    /* path of the cached list (or its checksum) of a source; heap string, NULL on failure */
    char *source_list_path(const wcr_state *state, const char *source_uri, const char *extension);

#endif /* !PKG_REGISTRY_H_ */
