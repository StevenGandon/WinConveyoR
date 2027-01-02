#ifndef STR_UTILS_H_
    #define STR_UTILS_H_

    /* strict decimal conversion: rejects empty, trailing garbage and out of range values */
    int parse_long(const char *text, long min, long max, long *out);

    /* package names and versions end up in file paths and JSON requests:
     * letters, digits and ._+~- only, never starting with a dot */
    int is_safe_identifier(const char *text);

    /* case-insensitive equality */
    /* 1 if part is in text, whatever the case */
    int str_icontains(const char *text, const char *part);
    int str_iequal(const char *a, const char *b);

#endif /* !STR_UTILS_H_ */
