#ifndef FILE_UTILS_H_
    #define FILE_UTILS_H_

    #include <stdio.h>
    #include "libwconr.h"

    #define READ_BUFFER_SIZE 4096
    #define PATH_BUFFER_SIZE 4096

    char *get_cache_path(const struct wcr_state_s *state, const char *filename);
    char *calculate_sha256_file(const char *filepath);
    char *read_file_text(const char *path);
    /* closes a file that was written; -1 if any of the writes failed, the full disk included */
    int close_written(FILE *fp);
    int mkdir_p(const char *path);
    int path_exists(const char *path);
    /* out = a/b ; -1 if the result does not fit */
    int join_path(char *out, size_t size, const char *a, const char *b);
    /* renames a file over another: a reader sees the old one or the new one, never half of it */
    int replace_file(const char *from, const char *to);
    /* deletes a file or a whole directory (links are removed, not followed) */
    int remove_tree(const char *path);
    /* deletes a directory and its subdirectories as long as they hold no file */
    void prune_empty_dirs(const char *path);
    /* calls visit for each entry of a directory, stops at the first non-zero result and returns it */
    typedef int (*dir_visitor_t)(const char *dir, const char *name, void *data);
    int visit_dir(const char *path, dir_visitor_t visit, void *data);
    int extract_archive_to(const struct wcr_state_s *state, const char *archive_path, const char *dest_dir);

#endif /* !FILE_UTILS_H_ */
