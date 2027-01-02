#include "wizard_runner.h"
#include "wizard_private.h"
#include "wizard_options.h"
#include "wizard_install_info.h"
#include "file_utils.h"
#include "integration.h"
#include "pkg_registry.h"
#include "wcr_event_internal.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
    #include <direct.h>
    #define WIZARD_CHDIR(p)     _chdir(p)
    #define WIZARD_GETCWD(b, n) _getcwd(b, n)
    #define WIZARD_RMDIR(p)     _rmdir(p)
#else
    #include <pwd.h>
    #include <unistd.h>
    #define WIZARD_CHDIR(p)     chdir(p)
    #define WIZARD_GETCWD(b, n) getcwd(b, n)
    #define WIZARD_RMDIR(p)     rmdir(p)
#endif

/* flags of the sections this system can run, the most specific first */
static const uint32_t current_os_flags[] = {
#if defined(_WIN32)
    WIZARD_SECTION_FLAG_WINDOWS,
#elif defined(__APPLE__)
    WIZARD_SECTION_FLAG_MACOS,
    WIZARD_SECTION_FLAG_POSIX,
#else
    WIZARD_SECTION_FLAG_LINUX,
    WIZARD_SECTION_FLAG_POSIX,
#endif
    WIZARD_SECTION_FLAG_ANY};

static const struct _wizard_section_entry_raw_s *find_section(const struct _wizard_ctx_s *ctx,
                                                              uint32_t type, uint32_t flag)
{
    const struct _wizard_section_entry_raw_s *section;
    uint64_t count = wizard_get_section_count(ctx);
    uint64_t i;

    for (i = 0; i < count; i++) {
        section = wizard_get_section(ctx, i);
        if (!section || wizard_get_section_type(section) != type)
            continue;
        if (flag == WIZARD_SECTION_FLAG_ANY ? wizard_get_section_flags(section) == flag
                                            : (wizard_get_section_flags(section) & flag) != 0)
            return section;
    }
    return NULL;
}

/*
 * The packager emits one complete section per target (e.g. install_posix,
 * install_windows) plus an "_any" fallback: only the most specific section of a
 * given type is ever executed.
 */
static const struct _wizard_section_entry_raw_s *select_section(const struct _wizard_ctx_s *ctx,
                                                                uint32_t type)
{
    const struct _wizard_section_entry_raw_s *section = NULL;
    size_t i;

    for (i = 0; !section && i < sizeof(current_os_flags) / sizeof(current_os_flags[0]); i++)
        section = find_section(ctx, type, current_os_flags[i]);
    return section;
}

static int run_section(const wcr_state *state, struct _wizard_vm_s *vm,
                       struct _wizard_ctx_s *ctx, uint32_t type)
{
    const struct _wizard_section_entry_raw_s *section;
    const char *name;
    uint32_t name_len;

    section = select_section(ctx, type);
    if (!section) {
        wcr_emit(state, WCR_EVENT_DEBUG, "[DEBUG] wizard: no section of type %u for this OS", type);
        return 0;
    }
    if (wizard_get_section_name(ctx, section, &name, &name_len) != 0) {
        name = "?";
        name_len = 1;
    }
    wcr_emit(state, WCR_EVENT_INFO, "[INFO] wizard: running section '%.*s'", (int)name_len, name);
    if (wizard_vm_exec(vm, ctx, section) != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wizard: section '%.*s' failed", (int)name_len, name);
        return -1;
    }
    return 0;
}

static int run_in_dir(const wcr_state *state, struct _wizard_vm_s *vm,
                      struct _wizard_ctx_s *ctx, uint32_t type, const char *workdir)
{
    char prev_dir[WIZARD_PATH_MAX];
    int rc;

    if (!WIZARD_GETCWD(prev_dir, sizeof(prev_dir))) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wizard: cannot read current directory");
        return -1;
    }
    if (WIZARD_CHDIR(workdir) != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wizard: cannot enter %s", workdir);
        return -1;
    }

    rc = run_section(state, vm, ctx, type);

    if (WIZARD_CHDIR(prev_dir) != 0)
        wcr_emit(state, WCR_EVENT_WARNING, "[WARNING] wizard: cannot restore directory %s", prev_dir);
    return rc;
}

/* everything needed to run one section of a package's .WIZARD */
struct wizard_run_s {
    const wcr_state *state;
    const char *package_name;
    const char *package_version;
    uint32_t type;
    char pkg_dir[WIZARD_PATH_MAX];
    char wizard_path[WIZARD_PATH_MAX];
    char files_dir[WIZARD_PATH_MAX];
    char base_prefix[WIZARD_PATH_MAX];  /* prefix asked for */
    char prefix[WIZARD_PATH_MAX];       /* the same, or a versioned one when it is shared */
    int side_by_side;
    const char *workdir;
    const wcr_install_opts *opts;    /* user answers (install only, may be NULL) */
};

static int default_prefix(char *out, size_t size)
{
#ifdef _WIN32
    const char *base = getenv("LOCALAPPDATA");
    const char *fmt = "%s/" WIZARD_DEFAULT_PREFIX_WIN;
#else
    const char *base = getenv("HOME");
    const char *fmt = "%s/" WIZARD_DEFAULT_PREFIX_POSIX;
#endif

    if (!base)
        return -1;
    return (size_t)snprintf(out, size, fmt, base) < size ? 0 : -1;
}

/* 1 if another installed version of the package uses the same base prefix */
static int is_prefix_shared(const struct wizard_run_s *run)
{
    char other[WIZARD_PATH_MAX];
    wcr_installed_pkg *list = NULL;
    size_t count = 0;
    size_t i;
    char *dir;
    int shared = 0;

    if (list_installed(run->state, &list, &count) != 0)
        return 0;
    for (i = 0; i < count && !shared; i++) {
        if (strcmp(list[i].name, run->package_name) != 0 || strcmp(list[i].version, run->package_version) == 0)
            continue;
        dir = installed_package_dir(run->state, list[i].name, list[i].version);
        shared = dir
            && (wizard_info_load(dir, WIZARD_BASE_PREFIX_KEY, other, sizeof(other)) == 0
                || wizard_info_load(dir, WIZARD_PREFIX_KEY, other, sizeof(other)) == 0)
            && strcmp(other, run->base_prefix) == 0;
        free(dir);
    }
    free_installed_list(list, count);
    return shared;
}

/* an uninstall reuses what the install saved, an install resolves it */
static int resolve_prefix(struct wizard_run_s *run, const char *requested)
{
    int n;

    if (run->type != WIZARD_SECTION_INSTALL && !requested
        && wizard_info_load(run->pkg_dir, WIZARD_PREFIX_KEY, run->prefix, sizeof(run->prefix)) == 0)
        return 0;

    if (requested && requested[0] != '\0') {
        n = snprintf(run->base_prefix, sizeof(run->base_prefix), "%s", requested);
        if (n < 0 || (size_t)n >= sizeof(run->base_prefix))
            return -1;
    } else if (default_prefix(run->base_prefix, sizeof(run->base_prefix)) != 0) {
        wcr_emit(run->state, WCR_EVENT_ERROR, "[ERROR] wizard: cannot compute default install prefix");
        return -1;
    }

    run->side_by_side = run->type == WIZARD_SECTION_INSTALL && is_prefix_shared(run);
    if (run->side_by_side)
        n = snprintf(run->prefix, sizeof(run->prefix), "%s/" WIZARD_VERSIONS_DIR "/%s/%s",
                     run->base_prefix, run->package_name, run->package_version);
    else
        n = snprintf(run->prefix, sizeof(run->prefix), "%s", run->base_prefix);
    return (n < 0 || (size_t)n >= sizeof(run->prefix)) ? -1 : 0;
}

static int set_var_path(struct _wizard_vm_s *vm, const char *name, const char *prefix, const char *sub)
{
    char value[WIZARD_PATH_MAX];

    if (join_path(value, sizeof(value), prefix, sub) != 0)
        return -1;
    return wizard_vm_set_var(vm, name, value);
}

/* name of the user running the install (default target user) */
static const char *current_user(void)
{
#ifdef _WIN32
    const char *name = getenv("USERNAME");
#else
    struct passwd *pw = getpwuid(geteuid());
    const char *name = pw ? pw->pw_name : getenv("USER");
#endif

    return name ? name : "";
}

static int set_install_vars(struct _wizard_vm_s *vm, const struct wizard_run_s *run)
{
    if (wizard_vm_set_var(vm, "PREFIX", run->prefix) != 0
        || wizard_vm_set_var(vm, "USER", current_user()) != 0
        || set_var_path(vm, "MACHINE_BIN", run->prefix, WIZARD_SUBDIR_BIN) != 0
        || set_var_path(vm, "MACHINE_LIB", run->prefix, WIZARD_SUBDIR_LIB) != 0
        || set_var_path(vm, "MACHINE_INCLUDE", run->prefix, WIZARD_SUBDIR_INCLUDE) != 0
        || set_var_path(vm, "MACHINE_MAN", run->prefix, WIZARD_SUBDIR_MAN) != 0
        || wizard_vm_set_var(vm, "PKG_NAME", run->package_name) != 0
        || wizard_vm_set_var(vm, "PKG_VERSION", run->package_version) != 0
        || wizard_vm_set_var(vm, "PKG_DIR", run->workdir) != 0) {
        wcr_emit(run->state, WCR_EVENT_ERROR, "[ERROR] wizard: cannot set install variables");
        return -1;
    }
    return 0;
}

/* creates <prefix>/{bin,lib,include,share/man} so packages can copy into them */
static int prepare_prefix(const struct wizard_run_s *run)
{
    static const char *const subdirs[] = {
        WIZARD_SUBDIR_BIN, WIZARD_SUBDIR_LIB, WIZARD_SUBDIR_INCLUDE, WIZARD_SUBDIR_MAN, NULL};
    char path[WIZARD_PATH_MAX];
    size_t i;

    for (i = 0; subdirs[i]; i++) {
        if (join_path(path, sizeof(path), run->prefix, subdirs[i]) != 0 || mkdir_p(path) != 0) {
            wcr_emit(run->state, WCR_EVENT_ERROR,
                     "[ERROR] wizard: cannot create %s (permission denied? try another --prefix)", path);
            return -1;
        }
    }
    return 0;
}

/* install: resolve package options from the user answers / defaults */
static int install_with_options(const struct wizard_run_s *run, struct _wizard_vm_s *vm,
                                struct _wizard_ctx_s *ctx)
{
    struct wizard_option_s *options = NULL;
    struct wizard_info_s info = {0};
    size_t count = 0;
    int rc;

    if (wizard_read_options(vm, ctx, &options, &count) != 0) {
        wcr_emit(run->state, WCR_EVENT_ERROR, "[ERROR] wizard: invalid options section");
        return -1;
    }

    rc = wizard_apply_options(run->state, vm, options, count, run->opts);
    if (rc == 0) {
        /* saved first: a failed install is undone with the same values */
        info.prefix = run->prefix;
        info.base_prefix = run->base_prefix;
        info.options = options;
        info.options_count = count;
        info.opts = run->opts;
        rc = wizard_info_save(run->pkg_dir, vm, &info);
        if (rc != 0)
            wcr_emit(run->state, WCR_EVENT_ERROR, "[ERROR] wizard: cannot save install info for '%s'", run->package_name);
    }
    if (rc == 0)
        rc = run_in_dir(run->state, vm, ctx, run->type, run->workdir);

    wizard_free_options(options, count);
    return rc;
}

static int run_with_vm(const struct wizard_run_s *run, struct _wizard_vm_s *vm,
                       struct _wizard_ctx_s *ctx)
{
    if (set_install_vars(vm, run) != 0)
        return -1;
    if (run->type == WIZARD_SECTION_INSTALL)
        return install_with_options(run, vm, ctx);

    /* uninstall/purge: reuse the values chosen at install time */
    if (wizard_info_load_vars(run->pkg_dir, vm) != 0) {
        wcr_emit(run->state, WCR_EVENT_ERROR, "[ERROR] wizard: cannot reload install info");
        return -1;
    }
    return run_in_dir(run->state, vm, ctx, run->type, run->workdir);
}

static int run_wizard_file(const struct wizard_run_s *run)
{
    const wcr_state *state = run->state;
    struct integration_ctx_s integration = {
        state, run->package_name, run->package_version, run->pkg_dir, run->side_by_side};
    struct _wizard_ctx_s *ctx;
    struct _wizard_vm_s *vm;
    int rc;

    if (!state->assets_path) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wizard: assets_path not configured (set WCR_ASSETS_PATH)");
        return -1;
    }

    ctx = wizard_open(run->wizard_path);
    if (!ctx) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wizard: invalid wizard file %s", run->wizard_path);
        return -1;
    }

    vm = wizard_vm_init(state->assets_path);
    if (!vm) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wizard: cannot load instruction sets from %s", state->assets_path);
        wizard_close(ctx);
        return -1;
    }

    wizard_vm_set_integration(vm, &integration);
    rc = run_with_vm(run, vm, ctx);
    if (rc != 0 && wizard_vm_error(vm)[0] != '\0')
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wizard: %s", wizard_vm_error(vm));

    wizard_vm_close(vm);
    wizard_close(ctx);
    return rc;
}

static int extract_payload(const struct wizard_run_s *run)
{
    char payload[WIZARD_PATH_MAX];

    if (join_path(payload, sizeof(payload), run->pkg_dir, WIZARD_PAYLOAD_NAME) != 0)
        return -1;
    if (!path_exists(payload)) {
        wcr_emit(run->state, WCR_EVENT_DEBUG, "[DEBUG] wizard: no %s, running in package dir", WIZARD_PAYLOAD_NAME);
        return 0;
    }
    return extract_archive_to(run->state, payload, run->files_dir);
}

/* fills paths; returns 1 if the package has a .WIZARD, 0 if not, -1 on error */
static int init_run(struct wizard_run_s *run, const wcr_state *state,
                    const struct package_ref_s *ref, uint32_t type)
{
    int n;

    memset(run, 0, sizeof(*run));
    run->state = state;
    run->package_name = ref->name;
    run->package_version = ref->version ? ref->version : "";
    run->type = type;

    if (!ref->dir)
        return -1;
    n = snprintf(run->pkg_dir, sizeof(run->pkg_dir), "%s", ref->dir);
    if (n < 0 || (size_t)n >= sizeof(run->pkg_dir)
        || join_path(run->wizard_path, sizeof(run->wizard_path), run->pkg_dir, WIZARD_FILE_NAME) != 0
        || join_path(run->files_dir, sizeof(run->files_dir), run->pkg_dir, WIZARD_FILES_DIR) != 0)
        return -1;
    return path_exists(run->wizard_path) ? 1 : 0;
}

/* commands of a version installed beside another one: <prefix>/bin/<program>-<version> */
static int add_launchers(const struct wizard_run_s *run)
{
    struct integration_ctx_s integration = {
        run->state, run->package_name, run->package_version, run->pkg_dir, run->side_by_side};
    char bin_dir[WIZARD_PATH_MAX];
    char target_dir[WIZARD_PATH_MAX];

    wcr_emit(run->state, WCR_EVENT_INFO, "[INFO] wizard: another version of '%s' uses %s, this one goes to %s",
             run->package_name, run->base_prefix, run->prefix);
    if (join_path(bin_dir, sizeof(bin_dir), run->base_prefix, WIZARD_SUBDIR_BIN) != 0
        || join_path(target_dir, sizeof(target_dir), run->prefix, WIZARD_SUBDIR_BIN) != 0
        || mkdir_p(bin_dir) != 0)
        return -1;
    return integration_launchers(&integration, bin_dir, target_dir);
}

/* drops the empty folders of a versioned prefix, then <name> and versions/ if nothing else uses them */
static void clean_versioned_prefix(const struct wizard_run_s *run)
{
    char suffix[WIZARD_PATH_MAX];
    char path[WIZARD_PATH_MAX];
    size_t len = strlen(run->prefix);
    size_t suffix_len;
    char *slash;

    (void)snprintf(suffix, sizeof(suffix), "/" WIZARD_VERSIONS_DIR "/%s/%s", run->package_name, run->package_version);
    suffix_len = strlen(suffix);
    if (len <= suffix_len || strcmp(run->prefix + len - suffix_len, suffix) != 0)
        return;
    prune_empty_dirs(run->prefix);
    (void)snprintf(path, sizeof(path), "%s", run->prefix);
    while ((slash = strrchr(path, '/')) != NULL && (size_t)(slash - path) > len - suffix_len) {
        *slash = '\0';
        (void)WIZARD_RMDIR(path);
    }
}

static int wizard_run(const wcr_state *state, const struct package_ref_s *ref,
                      uint32_t type, const wcr_install_opts *opts)
{
    struct wizard_run_s run;
    int has_wizard;
    int rc;

    has_wizard = init_run(&run, state, ref, type);
    if (has_wizard <= 0) {
        if (has_wizard == 0)
            wcr_emit(state, WCR_EVENT_DEBUG, "[DEBUG] wizard: no %s for '%s', skipping", WIZARD_FILE_NAME, ref->name);
        return has_wizard;
    }

    run.opts = opts;
    if (resolve_prefix(&run, opts ? opts->prefix : NULL) != 0)
        return -1;
    wcr_emit(state, WCR_EVENT_INFO, "[INFO] wizard: prefix=%s", run.prefix);

    if (type == WIZARD_SECTION_INSTALL
        && (extract_payload(&run) != 0 || prepare_prefix(&run) != 0))
        return -1;

    run.workdir = path_exists(run.files_dir) ? run.files_dir : run.pkg_dir;
    rc = run_wizard_file(&run);
    if (rc == 0 && run.side_by_side)
        rc = add_launchers(&run);
    if (type != WIZARD_SECTION_INSTALL)
        clean_versioned_prefix(&run);
    return rc;
}

static int check_procedure(const wcr_state *state, const char *procedure)
{
    struct _wizard_ctx_s *ctx = wizard_open(procedure);

    if (!ctx) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wizard: invalid procedure file %s", procedure);
        return -1;
    }
    wizard_close(ctx);
    return 0;
}

/* F30: the user procedure replaces the package .WIZARD (kept for uninstall) */
static int apply_procedure(const wcr_state *state, const struct package_ref_s *ref, const char *procedure)
{
    char dest[WIZARD_PATH_MAX];

    if (check_procedure(state, procedure) != 0)
        return -1;
    if (join_path(dest, sizeof(dest), ref->dir, WIZARD_FILE_NAME) != 0 || vm_copy_file(procedure, dest) != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wizard: cannot use procedure %s", procedure);
        return -1;
    }
    wcr_emit(state, WCR_EVENT_INFO, "[INFO] wizard: package procedure overridden by %s", procedure);
    return 0;
}

int wizard_install(const wcr_state *state, const struct package_ref_s *ref, const wcr_install_opts *opts)
{
    char info[WIZARD_PATH_MAX];
    int rc;

    if (!state || !ref || !ref->name || !ref->dir)
        return -1;
    if (opts && opts->procedure && apply_procedure(state, ref, opts->procedure) != 0)
        return -1;
    rc = wizard_run(state, ref, WIZARD_SECTION_INSTALL, opts);

    /* the info file is written right before the first step: without it nothing was changed */
    if (rc != 0 && join_path(info, sizeof(info), ref->dir, WIZARD_INSTALL_INFO) == 0 && path_exists(info)) {
        wcr_emit(state, WCR_EVENT_WARNING, "[WARNING] wizard: undoing the partial install of '%s'", ref->name);
        (void)wizard_uninstall(state, ref, 0);
    }
    return rc;
}

int wizard_uninstall(const wcr_state *state, const struct package_ref_s *ref, int purge)
{
    struct integration_ctx_s integration = {.state = state};
    int reverted;
    int rc;

    if (!state || !ref || !ref->name || !ref->dir)
        return -1;
    integration.name = ref->name;
    integration.version = ref->version ? ref->version : "";
    integration.dir = ref->dir;

    reverted = integration_revert(&integration);    /* services must stop before their files go */
    rc = wizard_run(state, ref, WIZARD_SECTION_UNINSTALL, NULL);
    if (purge && wizard_run(state, ref, WIZARD_SECTION_PURGE, NULL) != 0)
        rc = -1;
    return reverted != 0 ? -1 : rc;
}

/* ── Upgrades keep the choices of the user ───────────────────────────────── */

/* "NAME=value" already given for this install */
static int is_answered(const wcr_install_opts *opts, const char *entry)
{
    size_t len = strcspn(entry, "=") + 1;
    size_t i;

    for (i = 0; opts->option_values && i < opts->option_values_count; i++) {
        if (opts->option_values[i] && strncmp(opts->option_values[i], entry, len) == 0)
            return 1;
    }
    return 0;
}

static int merge_answers(wcr_install_opts *opts, struct wizard_answers_s *kept)
{
    size_t given = opts->option_values ? opts->option_values_count : 0;
    size_t count = 0;
    size_t i;

    if (kept->values_count == 0)
        return 0;
    kept->merged = (const char **)calloc(given + kept->values_count, sizeof(*kept->merged));
    if (!kept->merged)
        return -1;
    for (i = 0; i < given; i++)
        kept->merged[count++] = opts->option_values[i];
    for (i = 0; i < kept->values_count; i++) {
        if (!is_answered(opts, kept->values[i]))
            kept->merged[count++] = kept->values[i];
    }
    opts->option_values = kept->merged;
    opts->option_values_count = count;
    return 0;
}

int wizard_keep_answers(const wcr_state *state, const char *name, const char *version,
                        wcr_install_opts *opts, struct wizard_answers_s *kept)
{
    char prefix[WIZARD_PATH_MAX];
    char *dir = installed_package_dir(state, name, version);
    int rc;

    memset(kept, 0, sizeof(*kept));
    if (!dir)
        return -1;
    if (!opts->prefix
        && (wizard_info_load(dir, WIZARD_BASE_PREFIX_KEY, prefix, sizeof(prefix)) == 0
            || wizard_info_load(dir, WIZARD_PREFIX_KEY, prefix, sizeof(prefix)) == 0)) {
        kept->prefix = strdup(prefix);
        opts->prefix = kept->prefix;
    }
    rc = wizard_info_load_answers(dir, &kept->values, &kept->values_count);
    if (rc == 0)
        rc = merge_answers(opts, kept);
    if (rc != 0)
        wizard_free_answers(kept);
    free(dir);
    return rc;
}

void wizard_free_answers(struct wizard_answers_s *kept)
{
    size_t i;

    for (i = 0; i < kept->values_count; i++)
        free(kept->values[i]);
    free(kept->values);
    free(kept->merged);
    free(kept->prefix);
    memset(kept, 0, sizeof(*kept));
}

/* ── Options preview (wcr options <pkg>) ─────────────────────────────────── */

static int copy_option(struct _wizard_vm_s *vm, const struct wizard_option_s *src, wcr_pkg_option *dst)
{
    char *expanded = wizard_vm_expand(vm, src->default_value);

    dst->name = strdup(src->name);
    dst->type = strdup(src->type);
    dst->prompt = strdup(src->prompt);
    dst->default_value = expanded ? expanded : strdup(src->default_value);
    return (dst->name && dst->type && dst->prompt && dst->default_value) ? 0 : -1;
}

static int export_options(struct _wizard_vm_s *vm, const struct wizard_option_s *options, size_t count,
                          wcr_pkg_option **out, size_t *out_count)
{
    size_t i;

    if (count == 0)
        return 0;
    *out = (wcr_pkg_option *)calloc(count, sizeof(**out));
    if (!*out)
        return -1;
    *out_count = count;
    for (i = 0; i < count; i++) {
        if (copy_option(vm, &options[i], &(*out)[i]) != 0)
            return -1;
    }
    return 0;
}

static int list_with_vm(const struct wizard_run_s *run, struct _wizard_vm_s *vm, struct _wizard_ctx_s *ctx,
                        wcr_pkg_option **out, size_t *out_count)
{
    struct wizard_option_s *options = NULL;
    size_t count = 0;
    int rc;

    if (set_install_vars(vm, run) != 0 || wizard_read_options(vm, ctx, &options, &count) != 0)
        return -1;
    rc = export_options(vm, options, count, out, out_count);
    wizard_free_options(options, count);
    return rc;
}

int wizard_list_options(const wcr_state *state, const char *pkg_dir, const char *procedure,
                        const char *package_name, const char *prefix,
                        wcr_pkg_option **out, size_t *out_count)
{
    struct package_ref_s ref = {package_name, NULL, pkg_dir};
    struct wizard_run_s run;
    struct _wizard_ctx_s *ctx;
    struct _wizard_vm_s *vm;
    int rc;

    if (!state || !package_name || !out || !out_count)
        return -1;
    *out = NULL;
    *out_count = 0;

    rc = init_run(&run, state, &ref, WIZARD_SECTION_OPTIONS);
    if (rc >= 0 && procedure) {
        if (check_procedure(state, procedure) != 0)
            return -1;
        if ((size_t)snprintf(run.wizard_path, sizeof(run.wizard_path), "%s", procedure) >= sizeof(run.wizard_path))
            return -1;
        rc = 1;
    }
    if (rc <= 0)
        return rc;
    if (resolve_prefix(&run, prefix) != 0 || !state->assets_path)
        return -1;
    run.workdir = run.pkg_dir;

    ctx = wizard_open(run.wizard_path);
    vm = ctx ? wizard_vm_init(state->assets_path) : NULL;
    rc = vm ? list_with_vm(&run, vm, ctx, out, out_count) : -1;
    if (rc != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wizard: cannot read options of '%s'", package_name);
        free_package_options(*out, *out_count);
        *out = NULL;
        *out_count = 0;
    }
    wizard_vm_close(vm);
    wizard_close(ctx);
    return rc;
}
