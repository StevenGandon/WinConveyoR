#ifndef PKG_VARIANT_H_
    #define PKG_VARIANT_H_

    #include "pkg_specifier.h"

    #define VARIANT_ANY "any"

    #define VARIANT_NO_MATCH (-1)

    /*
     * Rank of a variant for the request (higher is better), VARIANT_NO_MATCH if
     * it must not be installed. A field given in the specifier must match
     * exactly; a missing one defaults to this machine, "any" being accepted.
     */
    int variant_rank(const struct pkg_specifier *spec, const char *version,
                     const char *arch, const char *machine);

    /* 1 if (version, rank) is a better choice than the current best (NULL = none yet) */
    int variant_is_better(const char *version, int rank, const char *best_version, int best_rank);

    /* names of this machine as published by the mirrors ("windows", "x64"...) */
    const char *host_machine_name(void);
    const char *host_arch_name(void);

#endif /* !PKG_VARIANT_H_ */
