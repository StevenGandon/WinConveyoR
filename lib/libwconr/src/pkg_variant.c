#include "pkg_variant.h"
#include "libwconr.h"
#include "str_utils.h"

#include <ctype.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>

#define RANK_ANY   1
#define RANK_EXACT 2

/* first entry = canonical name, others = accepted synonyms */
#if defined(_WIN32)
static const char *const HOST_MACHINES[] = {"windows", "win", "nt", NULL};
#elif defined(__APPLE__)
static const char *const HOST_MACHINES[] = {"macos", "darwin", "posix", NULL};
#else
static const char *const HOST_MACHINES[] = {"linux", "posix", NULL};
#endif

#if defined(__aarch64__) || defined(_M_ARM64)
static const char *const HOST_ARCHS[] = {"arm64", "aarch64", NULL};
#elif defined(__x86_64__) || defined(_M_X64)
static const char *const HOST_ARCHS[] = {"x64", "x86_64", "amd64", NULL};
#else
static const char *const HOST_ARCHS[] = {"x86", "i686", "i386", NULL};
#endif

const char *host_machine_name(void)
{
    return HOST_MACHINES[0];
}

const char *host_arch_name(void)
{
    return HOST_ARCHS[0];
}

static int field_rank(const char *requested, const char *value, const char *const *host)
{
    size_t i;

    if (!value || *value == '\0')
        value = VARIANT_ANY;
    if (requested)
        return str_iequal(requested, value) ? RANK_EXACT : VARIANT_NO_MATCH;
    for (i = 0; host[i]; i++) {
        if (str_iequal(host[i], value))
            return RANK_EXACT;
    }
    return str_iequal(value, VARIANT_ANY) ? RANK_ANY : VARIANT_NO_MATCH;
}

int variant_rank(const struct pkg_specifier *spec, const char *version,
                 const char *arch, const char *machine)
{
    int arch_rank;
    int machine_rank;

    if (!version || (spec->version && !str_iequal(spec->version, version)))
        return VARIANT_NO_MATCH;
    arch_rank = field_rank(spec->arch, arch, HOST_ARCHS);
    machine_rank = field_rank(spec->machine, machine, HOST_MACHINES);
    if (arch_rank == VARIANT_NO_MATCH || machine_rank == VARIANT_NO_MATCH)
        return VARIANT_NO_MATCH;
    return arch_rank + machine_rank;
}

int variant_is_better(const char *version, int rank, const char *best_version, int best_rank)
{
    int order;

    if (!best_version)
        return 1;
    order = wcr_version_compare(version, best_version);
    return order > 0 || (order == 0 && rank > best_rank);
}

/* ── Version order ───────────────────────────────────────────────────────── */

static int is_part_end(char c)
{
    return c == '\0' || c == '-' || c == '+' || c == '~';
}

/* compares two numbers of any length without overflow, advances both cursors */
static int compare_numbers(const char **a, const char **b)
{
    size_t len_a = 0;
    size_t len_b = 0;
    int order;

    while (**a == '0')
        (*a)++;
    while (**b == '0')
        (*b)++;
    while (isdigit((unsigned char)(*a)[len_a]))
        len_a++;
    while (isdigit((unsigned char)(*b)[len_b]))
        len_b++;
    if (len_a != len_b)
        return len_a > len_b ? 1 : -1;
    order = strncmp(*a, *b, len_a);
    *a += len_a;
    *b += len_b;
    return (order > 0) - (order < 0);
}

/* compares "1.2.3" style parts up to a '-', '+' or '~' */
static int compare_part(const char **a, const char **b)
{
    int order;

    while (!is_part_end(**a) || !is_part_end(**b)) {
        if (isdigit((unsigned char)**a) || isdigit((unsigned char)**b)) {
            /* "1.0" vs "1.0.0": a missing number counts as 0 */
            order = compare_numbers(a, b);
            if (order != 0)
                return order;
            continue;
        }
        if (**a == '.' || **b == '.') {
            if (**a == '.')
                (*a)++;
            if (**b == '.')
                (*b)++;
            continue;
        }
        if (is_part_end(**a) || is_part_end(**b))
            return is_part_end(**a) ? -1 : 1;
        if (**a != **b)
            return **a > **b ? 1 : -1;
        (*a)++;
        (*b)++;
    }
    return 0;
}

int wcr_version_compare(const char *a, const char *b)
{
    int order;

    if (!a || !b)
        return (a != NULL) - (b != NULL);
    if (tolower((unsigned char)*a) == 'v')
        a++;
    if (tolower((unsigned char)*b) == 'v')
        b++;
    order = compare_part(&a, &b);
    if (order != 0)
        return order;
    /* same numbers: "1.0-rc1" comes before "1.0" (pre-release) */
    if (*a == '\0' || *b == '\0') {
        if (*a == *b)
            return 0;
        if (*a == '+' || *b == '+')
            return *a == '+' ? 1 : -1;
        return *a == '\0' ? 1 : -1;
    }
    a++;
    b++;
    return compare_part(&a, &b);
}
