#include "replace_package.h"
#include "file_utils.h"
#include "pkg_registry.h"
#include "wcr_event_internal.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void free_replaced(struct replaced_package_s *replaced)
{
    wizard_free_answers(&replaced->answers);
    free(replaced->version);
    free(replaced->aside);
    memset(replaced, 0, sizeof(*replaced));
}

static int unregister(const wcr_state *state, const char *name, const char *version)
{
    char spec[REGISTRY_LINE_MAX];

    (void)snprintf(spec, sizeof(spec), "%s:%s", name, version);
    return remove_installed(state, spec);
}

/* the steps run again from its own files: the archive and the source are not needed */
static int install_again(const wcr_state *state, const char *name, const char *dir, const struct replaced_package_s *replaced)
{
    struct package_ref_s ref = {name, replaced->version, dir};

    if (wizard_install(state, &ref, &replaced->opts) != 0)
        return -1;
    return record_installed(state, name, replaced->version, replaced->is_dependency);
}

static int put_aside(const wcr_state *state, const char *name, const char *dir, const struct replaced_package_s *replaced)
{
    struct package_ref_s ref = {name, replaced->version, dir};

    if (path_exists(replaced->aside) && remove_tree(replaced->aside) != 0)
        return -1;
    if (wizard_uninstall(state, &ref, 0) != 0)
        wcr_emit(state, WCR_EVENT_WARNING, "[WARNING] uninstall: uninstall procedure failed for '%s', replacing it anyway", name);
    if (unregister(state, name, replaced->version) == 0 && replace_file(dir, replaced->aside) == 0)
        return 0;
    (void)install_again(state, name, dir, replaced);
    return -1;
}

int replace_begin(const wcr_state *state, const char *name, const char *version, struct replaced_package_s *out)
{
    wcr_installed_pkg old = {0};
    char *dir;
    int rc = -1;

    memset(out, 0, sizeof(*out));
    if (!version || find_installed(state, name, version, &old) == 0)
        return 0;
    out->is_dependency = old.is_dependency;
    out->version = old.version;
    old.version = NULL;
    free_installed_entry(&old);

    dir = installed_package_dir(state, name, out->version);
    out->aside = package_side_dir(state, PACKAGE_OLD_PREFIX, name, out->version);
    if (dir && out->aside && wizard_keep_answers(state, name, out->version, &out->opts, &out->answers) == 0)
        rc = put_aside(state, name, dir, out);
    free(dir);
    if (rc != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] install: cannot replace '%s' %s", name, out->version);
        free_replaced(out);
    }
    return rc;
}

void replace_undo(const wcr_state *state, const char *name, struct replaced_package_s *replaced)
{
    char *dir;

    if (!replaced->version)
        return;
    wcr_emit(state, WCR_EVENT_WARNING, "[WARNING] install: putting back '%s' %s", name, replaced->version);
    dir = new_package_dir(state, name, replaced->version);
    if (!dir || replace_file(replaced->aside, dir) != 0 || install_again(state, name, dir, replaced) != 0)
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] install: cannot put back '%s' %s, install it again", name, replaced->version);
    free(dir);
    free_replaced(replaced);
}

void replace_commit(const wcr_state *state, struct replaced_package_s *replaced)
{
    if (!replaced->version)
        return;
    if (remove_tree(replaced->aside) != 0)
        wcr_emit(state, WCR_EVENT_WARNING, "[WARNING] install: cannot delete %s", replaced->aside);
    free_replaced(replaced);
}
