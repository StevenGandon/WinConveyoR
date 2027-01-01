#include "libwconr.h"
#include "wcr_event_internal.h"
#include "pkg_registry.h"
#include "pkg_specifier.h"
#include "file_utils.h"
#include "wizard_runner.h"
#include "operation.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int remove_package_version(const wcr_state *state, const char *name, const char *version, int purge)
{
    struct package_ref_s ref = {name, version, NULL};
    char spec[REGISTRY_LINE_MAX];
    char *dir = installed_package_dir(state, name, version);
    int rc = 0;

    if (!dir)
        return -1;
    ref.dir = dir;
    if (wizard_uninstall(state, &ref, purge) != 0)
        wcr_emit(state, WCR_EVENT_WARNING, "[WARNING] uninstall: uninstall procedure failed for '%s', removing files anyway", name);

    wcr_emit(state, WCR_EVENT_INFO, "[INFO] uninstall: removing %s", dir);
    if (path_exists(dir) && remove_tree(dir) != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] uninstall: failed to remove %s", dir);
        rc = -1;
    }
    free(dir);
    if (rc != 0)
        return rc;

    (void)snprintf(spec, sizeof(spec), "%s:%s", name, version);
    return remove_installed(state, spec);
}

/* reports every installed version so the user can pick one */
static void report_ambiguous(const wcr_state *state, const char *name)
{
    wcr_installed_pkg *list = NULL;
    size_t count = 0;
    size_t i;

    if (list_installed(state, &list, &count) != 0)
        return;
    wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] uninstall: several versions of '%s' are installed, choose one:", name);
    for (i = 0; i < count; i++) {
        if (strcmp(list[i].name, name) == 0)
            wcr_emit(state, WCR_EVENT_ERROR, "[ERROR]   %s:%s", name, list[i].version);
    }
    free_installed_list(list, count);
}

static int uninstall_locked(const wcr_state *state, const char *package_name, int purge)
{
    struct pkg_specifier spec;
    wcr_installed_pkg found = {0};
    size_t count;
    int rc = -1;

    if (pkg_specifier_parse(package_name, &spec) != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] uninstall: invalid package name '%s'", package_name);
        return -1;
    }

    count = find_installed(state, spec.name, spec.version, &found);
    if (count == 0)
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] uninstall: '%s' is not installed", package_name);
    else if (count > 1)
        report_ambiguous(state, spec.name);
    else
        rc = remove_package_version(state, found.name, found.version, purge);

    if (rc == 0)
        wcr_emit(state, WCR_EVENT_INFO, "[INFO] uninstall: '%s' removed successfully", package_name);
    free_installed_entry(&found);
    pkg_specifier_free(&spec);
    return rc;
}

static int uninstall(const wcr_state *state, const char *package_name, int purge)
{
    struct operation_s *operation;
    int rc;

    if (!state || !package_name) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] uninstall_package: state or package_name is NULL");
        return -1;
    }
    operation = operation_begin(state);
    if (!operation)
        return -1;
    rc = uninstall_locked(state, package_name, purge);
    operation_end(operation);
    return rc;
}

int uninstall_package(const wcr_state *state, const char *package_name)
{
    return uninstall(state, package_name, 0);
}

int purge_package(const wcr_state *state, const char *package_name)
{
    return uninstall(state, package_name, 1);
}
