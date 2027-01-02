#include "str_utils.h"

#include <ctype.h>
#include <errno.h>
#include <stdlib.h>
#include <string.h>

#define DECIMAL_BASE 10

int parse_long(const char *text, long min, long max, long *out)
{
    char *end = NULL;
    long value;

    if (!text || !out || *text == '\0' || isspace((unsigned char)*text))
        return -1;
    errno = 0;
    value = strtol(text, &end, DECIMAL_BASE);
    if (errno != 0 || end == text || *end != '\0' || value < min || value > max)
        return -1;
    *out = value;
    return 0;
}

int is_safe_identifier(const char *text)
{
    const char *p;

    if (!text || *text == '\0' || *text == '.')
        return 0;
    for (p = text; *p; p++) {
        if (!isalnum((unsigned char)*p) && !strchr("._+~-", *p))
            return 0;
    }
    return 1;
}

int str_iequal(const char *a, const char *b)
{
    if (!a || !b)
        return 0;
    while (*a && tolower((unsigned char)*a) == tolower((unsigned char)*b)) {
        a++;
        b++;
    }
    return *a == '\0' && *b == '\0';
}

int str_icontains(const char *text, const char *part)
{
    size_t i;

    for (; *text; text++) {
        for (i = 0; part[i] && tolower((unsigned char)text[i]) == tolower((unsigned char)part[i]); i++)
            ;
        if (!part[i])
            return 1;
    }
    return *part == '\0';
}
