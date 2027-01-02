#include "file_utils.h"
#include "libwconr.h"
#include "pkg_downloader.h"
#include "wcr_event_internal.h"

#include <stdio.h>
#include <string.h>

#define DEFAULT_FILE_NAME "downloaded_file"
#define SCHEME_END        "://"
#define FILE_NAME_MAX     256

/* last part of the address, without its ?query and #fragment */
static void name_from_url(const char *url, char *out, size_t size)
{
    const char *path = strstr(url, SCHEME_END);
    const char *end;
    const char *name;

    path = path ? path + strlen(SCHEME_END) : url;
    end = path + strcspn(path, "?#");
    for (name = end; name > path && name[-1] != '/'; name--)
        ;
    if (name == path || name == end || (size_t)(end - name) >= size || strcspn(name, "\\:") < (size_t)(end - name))
        (void)snprintf(out, size, "%s", DEFAULT_FILE_NAME);
    else
        (void)snprintf(out, size, "%.*s", (int)(end - name), name);
}

int download_package(const char *http_address, const char *location)
{
    char name[FILE_NAME_MAX];
    char path[PATH_BUFFER_SIZE];

    if (!http_address || !location)
        return -1;
    name_from_url(http_address, name, sizeof(name));
    if (mkdir_p(location) != 0 || join_path(path, sizeof(path), location, name) != 0) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] download: cannot write in %s", location);
        return -1;
    }
    return download_to_file(NULL, PROT_HTTP, http_address, path);
}
