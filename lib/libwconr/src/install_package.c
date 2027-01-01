#include "libwconr.h"
#include "wcr_event_internal.h"
#include "pkg_downloader.h"
#include "file_utils.h"
#include "pkg_parsing.h"
#include "pkg_registry.h"
#include "wcr_client.h"
#include "pkg_specifier.h"
#include "pkg_variant.h"
#include "str_utils.h"
#include "operation.h"
#include "replace_package.h"
#include "sync_package_list.h"
#include "wizard_runner.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <curl/curl.h>

static int fetch_register(const wcr_state *state, protocol_type proto, const char *source_uri, const char *register_path, char **out_content)
{
    char *url = NULL;

    *out_content = NULL;

    url = build_url(source_uri, register_path);
    if (!url) {
        return -1;
    }

    wcr_emit(state, WCR_EVENT_DEBUG, "[DEBUG] fetch_register: url=%s", url);

    *out_content = download_to_string(wcr_state_find_source(state, source_uri), proto, url);
    free(url);

    if (!*out_content) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] fetch_register: download failed");
        return -1;
    }

    return 0;
}

static int fetch_metadata(const wcr_state *state, protocol_type proto, const char *source_uri, const char *variant_location,
                          char **out_address, char **out_sha256,
                          char ***out_depends, size_t *out_depends_count,
                          char **out_version)
{
    char *url = NULL;
    char *content = NULL;
    int rc;

    *out_version = NULL;

    *out_address = NULL;
    *out_sha256 = NULL;
    *out_depends = NULL;
    *out_depends_count = 0;

    url = build_url(source_uri, variant_location);
    if (!url) {
        return -1;
    }

    wcr_emit(state, WCR_EVENT_DEBUG, "[DEBUG] fetch_metadata: url=%s", url);

    content = download_to_string(wcr_state_find_source(state, source_uri), proto, url);
    free(url);

    if (!content) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] fetch_metadata: download failed");
        return -1;
    }

    rc = json_extract_string(content, "address", out_address);
    if (rc != 0) {
        free(content);
        return -1;
    }

    rc = json_extract_string(content, "SHA256", out_sha256);
    if (rc != 0) {
        free(*out_address);
        *out_address = NULL;
        free(content);
        return -1;
    }

    rc = json_extract_string_array(content, "depends", out_depends, out_depends_count);
    if (rc == 0)
        rc = json_extract_string(content, "version", out_version);
    free(content);
    if (rc != 0) {
        free_string_array(*out_depends, *out_depends_count);
        *out_depends = NULL;
        *out_depends_count = 0;
        free(*out_address);
        *out_address = NULL;
        free(*out_sha256);
        *out_sha256 = NULL;
        return -1;
    }

    wcr_emit(state, WCR_EVENT_DEBUG, "[DEBUG] fetch_metadata: address=%s sha256=%s depends_count=%zu",
             *out_address, *out_sha256, *out_depends_count);
    return 0;
}

static int extract_line_field(const char *line, int field_idx, char *out, size_t out_sz)
{
    const char *p = line;
    int field = 0;
    size_t i = 0;

    while (*p && *p != '\r' && *p != '\n') {
        if (*p == ' ') {
            if (field == field_idx)
                break;
            field++;
        } else if (field == field_idx && i < out_sz - 1) {
            out[i++] = *p;
        }
        p++;
    }
    out[i] = '\0';

    return (i > 0) ? 0 : -1;
}

/* listing line: "version arch machine location_hash" */
static int select_variant_wcr(const char *listing,
                              const struct pkg_specifier *spec,
                              char *out_hash, size_t hash_sz)
{
    char ver[128], arch[128], mach[128], hash[256];
    char best_version[128] = "";
    int best_rank = VARIANT_NO_MATCH;
    const char *line = listing;
    int rank;

    out_hash[0] = '\0';

    while (*line) {
        if (extract_line_field(line, 0, ver, sizeof(ver)) == 0 && extract_line_field(line, 1, arch, sizeof(arch)) == 0 && extract_line_field(line, 2, mach, sizeof(mach)) == 0 && extract_line_field(line, 3, hash, sizeof(hash)) == 0) {
            rank = variant_rank(spec, ver, arch, mach);
            if (rank != VARIANT_NO_MATCH
                && variant_is_better(ver, rank, best_version[0] ? best_version : NULL, best_rank)) {
                (void)snprintf(out_hash, hash_sz, "%s", hash);
                memcpy(best_version, ver, sizeof(best_version));
                best_rank = rank;
            }
        }
        line += strcspn(line, "\r\n");
        line += strspn(line, "\r\n");
    }
    return out_hash[0] ? 0 : -1;
}

/* tells which build was looked for: most failures are a package made for another system */
static void report_no_variant(const wcr_state *state, const struct pkg_specifier *spec)
{
    wcr_emit(state, WCR_EVENT_ERROR,
             "[ERROR] install: no build of '%s'%s%s for %s/%s (see 'wcr info %s', force one with %s#<machine>)",
             spec->name, spec->version ? " version " : "", spec->version ? spec->version : "",
             spec->machine ? spec->machine : host_machine_name(),
             spec->arch ? spec->arch : host_arch_name(), spec->name, spec->name);
}

static int wcr_fetch_metadata(const wcr_state *state, wcr_conn *conn,
                              const struct pkg_specifier *spec,
                              char **out_address, char **out_sha256,
                              char *out_location_hash, size_t location_hash_sz,
                              char ***out_depends, size_t *out_depends_count,
                              char **out_version)
{
    char *listing;
    char *metadata;

    *out_address = NULL;
    *out_sha256 = NULL;
    *out_depends = NULL;
    *out_depends_count = 0;
    *out_version = NULL;
    out_location_hash[0] = '\0';

    listing = wcr_get_package_listing(conn, spec->name);
    if (!listing) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wcr_fetch_metadata: get_package_listing failed for '%s'", spec->name);
        return -1;
    }

    wcr_emit(state, WCR_EVENT_DEBUG, "[DEBUG] wcr_fetch_metadata: package_listing=\n%s", listing);

    if (select_variant_wcr(listing, spec, out_location_hash, location_hash_sz) != 0) {
        report_no_variant(state, spec);
        free(listing);
        return -1;
    }
    free(listing);

    wcr_emit(state, WCR_EVENT_DEBUG, "[DEBUG] wcr_fetch_metadata: using location_hash=%s", out_location_hash);

    metadata = wcr_get_package_metadata(conn, spec->name, out_location_hash);
    if (!metadata) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wcr_fetch_metadata: get_package_metadata failed");
        return -1;
    }

    wcr_emit(state, WCR_EVENT_DEBUG, "[DEBUG] wcr_fetch_metadata: metadata=%s", metadata);

    if (json_extract_string(metadata, "address", out_address) != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wcr_fetch_metadata: cannot extract 'address'");
        free(metadata);
        return -1;
    }

    if (json_extract_string(metadata, "SHA256", out_sha256) != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] wcr_fetch_metadata: cannot extract 'SHA256'");
        free(*out_address);
        *out_address = NULL;
        free(metadata);
        return -1;
    }

    if (json_extract_string_array(metadata, "depends", out_depends, out_depends_count) != 0) {
        free(*out_address);
        *out_address = NULL;
        free(*out_sha256);
        *out_sha256 = NULL;
        free(metadata);
        return -1;
    }

    json_extract_string(metadata, "version", out_version);

    free(metadata);
    return 0;
}

typedef struct {
    char **names;                   /* packages already visited, dependencies included */
    size_t count;
    protocol_type proto;
    const char *source_uri;
    const wcr_install_opts *opts;   /* shared by the package and its dependencies */
    const char *arch;               /* forced with name@arch#machine: dependencies follow */
    const char *machine;
    int fetch_only;                 /* download + unpack into preview/, no deps, no wizard */
} wcr_install_ctx;

/* everything known about the build to install */
struct resolved_pkg_s {
    char *address;
    char *sha256;
    char *version;
    char location_hash[256];        /* WCR protocol only */
    char **depends;
    size_t depends_count;
};

#define PREVIEW_SUBDIR "preview"
#define PKG_PATH_MAX   512

static void free_resolved(struct resolved_pkg_s *pkg)
{
    free(pkg->address);
    free(pkg->sha256);
    free(pkg->version);
    free_string_array(pkg->depends, pkg->depends_count);
    memset(pkg, 0, sizeof(*pkg));
}

static char *preview_dir(const wcr_state *state, const char *name)
{
    char subdir[PKG_PATH_MAX];

    (void)snprintf(subdir, sizeof(subdir), "%s/%s", PREVIEW_SUBDIR, name);
    return get_cache_path(state, subdir);
}

static void install_ctx_cleanup(wcr_install_ctx *ctx)
{
    size_t i;

    for (i = 0; i < ctx->count; i++)
        free(ctx->names[i]);
    free(ctx->names);
}

static int install_ctx_has(const wcr_install_ctx *ctx, const char *name)
{
    size_t i;

    for (i = 0; i < ctx->count; i++) {
        if (strcmp(ctx->names[i], name) == 0)
            return 1;
    }
    return 0;
}

static int install_ctx_add(wcr_install_ctx *ctx, const char *name)
{
    char **grown = (char **)realloc(ctx->names, (ctx->count + 1) * sizeof(*grown));

    if (!grown)
        return -1;
    ctx->names = grown;
    grown[ctx->count] = strdup(name);
    if (!grown[ctx->count])
        return -1;
    ctx->count++;
    return 0;
}

/* ── Steps shared by both protocols ──────────────────────────────────────── */

static int resolve_wcr(const wcr_state *state, const wcr_install_ctx *ctx,
                       const struct pkg_specifier *spec, struct resolved_pkg_s *out)
{
    wcr_conn *conn = wcr_connect_source(state, ctx->source_uri);
    int rc;

    if (!conn)
        return -1;
    rc = wcr_fetch_metadata(state, conn, spec, &out->address, &out->sha256,
                            out->location_hash, sizeof(out->location_hash),
                            &out->depends, &out->depends_count, &out->version);
    wcr_close(conn);
    return rc;
}

/* path of the metadata of the best build, through the list then the register of the package */
static int locate_http(const wcr_state *state, protocol_type proto, const char *source_uri,
                       const struct pkg_specifier *spec, char **out_location)
{
    char *list_path = source_list_path(state, source_uri, SOURCE_LIST_EXT);
    char *register_path = NULL;
    char *checksum = NULL;
    char *content = NULL;
    int rc = -1;

    /* first use of the source: fetch its list */
    if (list_path && !path_exists(list_path) && sync_list_locked(state, proto, source_uri) != 0)
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] install: cannot get the package list of %s", source_uri);
    else if (list_path && find_package_in_list(list_path, spec->name, &register_path, &checksum, NULL) == 0)
        rc = fetch_register(state, proto, source_uri, register_path, &content);
    if (rc == 0) {
        rc = select_variant_register(content, spec, out_location);
        if (rc != 0)
            report_no_variant(state, spec);
    }
    free(list_path);
    free(register_path);
    free(checksum);
    free(content);
    return rc;
}

static int resolve_http(const wcr_state *state, const wcr_install_ctx *ctx,
                        const struct pkg_specifier *spec, struct resolved_pkg_s *out)
{
    char *location = NULL;
    int rc = locate_http(state, ctx->proto, ctx->source_uri, spec, &location);

    if (rc == 0)
        rc = fetch_metadata(state, ctx->proto, ctx->source_uri, location, &out->address, &out->sha256,
                            &out->depends, &out->depends_count, &out->version);
    free(location);
    return rc;
}

static int download_wcr(const wcr_state *state, const wcr_install_ctx *ctx, const char *name,
                        const struct resolved_pkg_s *pkg, const char *path)
{
    wcr_conn *conn = wcr_connect_source(state, ctx->source_uri);
    int rc;

    if (!conn)
        return -1;
    rc = wcr_download_file(conn, name, pkg->location_hash, path);
    wcr_close(conn);
    return rc;
}

static int download_http(const wcr_state *state, const wcr_install_ctx *ctx, const struct resolved_pkg_s *pkg, const char *path)
{
    char *url = build_url(ctx->source_uri, pkg->address);
    int rc = url ? download_to_file(wcr_state_find_source(state, ctx->source_uri), ctx->proto, url, path) : -1;

    free(url);
    return rc;
}

/* 1 if the file is there with the expected SHA-256 */
static int archive_matches(const char *path, const char *expected)
{
    char *actual;
    int match;

    if (!path_exists(path))
        return 0;
    actual = calculate_sha256_file(path);
    match = actual && strcmp(actual, expected) == 0;
    free(actual);
    return match;
}

/* where the archive of this address is kept; the address comes from the source: only a plain name is used */
static char *archive_path(const wcr_state *state, const char *address)
{
    const char *slash = strrchr(address, '/');
    const char *name = slash ? slash + 1 : address;

    if (is_safe_identifier(name))
        return get_cache_path(state, name);
    wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] install: invalid archive address '%s'", address);
    return NULL;
}

/* archive in the cache, downloaded unless a verified copy is already there; NULL on failure */
static char *fetch_archive(const wcr_state *state, const wcr_install_ctx *ctx, const char *name,
                           const struct resolved_pkg_s *pkg)
{
    char *path = archive_path(state, pkg->address);
    int rc;

    if (!path)
        return NULL;
    if (archive_matches(path, pkg->sha256)) {
        wcr_emit(state, WCR_EVENT_INFO, "[INFO] install: %s already in cache", name);
        return path;
    }

    wcr_emit(state, WCR_EVENT_INFO, "[INFO] install: downloading %s", name);
    rc = ctx->proto == PROT_WCR ? download_wcr(state, ctx, name, pkg, path) : download_http(state, ctx, pkg, path);
    if (rc == 0 && !archive_matches(path, pkg->sha256)) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] install: SHA256 mismatch for '%s', the archive is refused (expected=%s)",
                 name, pkg->sha256);
        (void)remove(path);
        rc = -1;
    }
    if (rc == 0) {
        wcr_emit(state, WCR_EVENT_INFO, "[INFO] install: SHA256 verified ok");
        return path;
    }
    free(path);
    return NULL;
}

static int unpack_preview(const wcr_state *state, const char *archive, const char *name)
{
    char *dest = preview_dir(state, name);
    int rc = -1;

    if (dest && (!path_exists(dest) || remove_tree(dest) == 0))
        rc = extract_archive_to(state, archive, dest);
    free(dest);
    return rc;
}

/* ── Installation of one verified archive ────────────────────────────────── */

/* unpacks next to the final folder: a bad archive or a full disk changes nothing */
static char *unpack_new(const wcr_state *state, const char *archive, const char *name, const struct resolved_pkg_s *pkg)
{
    char *dir = package_side_dir(state, PACKAGE_NEW_PREFIX, name, pkg->version);

    if (dir && (!path_exists(dir) || remove_tree(dir) == 0)
        && extract_archive_to(state, archive, dir) == 0
        && save_depends(dir, pkg->depends, pkg->depends_count) == 0)
        return dir;
    wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] install: cannot unpack '%s'", name);
    if (dir)
        (void)remove_tree(dir);
    free(dir);
    return NULL;
}

/* moves the unpacked files in place and runs the procedure; on failure nothing of the package is left */
static int deploy(const wcr_state *state, const char *unpacked, struct package_ref_s *ref, const wcr_install_opts *opts)
{
    char *dir = new_package_dir(state, ref->name, ref->version);
    int rc = -1;

    if (!dir)
        return -1;
    ref->dir = dir;
    if ((!path_exists(dir) || remove_tree(dir) == 0) && replace_file(unpacked, dir) == 0)
        rc = wizard_install(state, ref, opts);
    if (rc != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] install: install procedure failed for '%s'", ref->name);
        (void)remove_tree(dir);
    }
    ref->dir = NULL;
    free(dir);
    return rc;
}

/* takes out what the new version replaces: opts->replace_version (upgrade), then the same version (reinstall) */
static int deploy_over(const wcr_state *state, const char *unpacked, struct package_ref_s *ref,
                       const wcr_install_opts *opts, int is_dep)
{
    struct replaced_package_s upgraded = {0};
    struct replaced_package_s same = {0};
    int rc = replace_begin(state, ref->name, opts->replace_version, &upgraded);

    if (rc == 0 && replace_begin(state, ref->name, ref->version, &same) != 0) {
        replace_undo(state, ref->name, &upgraded);
        rc = -1;
    }
    if (rc != 0)
        return -1;
    if (upgraded.version)
        is_dep = upgraded.is_dependency;    /* an upgrade does not change why it is there */
    if (same.version)
        is_dep = is_dep && same.is_dependency;

    rc = deploy(state, unpacked, ref, opts);
    if (rc == 0)
        rc = record_installed(state, ref->name, ref->version, is_dep);
    if (rc == 0) {
        replace_commit(state, &upgraded);
        replace_commit(state, &same);
    } else {
        replace_undo(state, ref->name, &upgraded);
        replace_undo(state, ref->name, &same);
    }
    return rc;
}

static int install_archive(const wcr_state *state, const wcr_install_ctx *ctx, const char *archive,
                           const char *name, const struct resolved_pkg_s *pkg, int is_dep)
{
    struct package_ref_s ref = {name, pkg->version, NULL};
    struct wizard_answers_s kept = {0};
    wcr_install_opts opts = {0};
    char *unpacked;
    int rc = 0;

    if (ctx->opts)
        opts = *ctx->opts;
    if (is_dep) {
        /* dependencies share the prefix but not the answers (their options differ) */
        opts.option_values = NULL;
        opts.option_values_count = 0;
        opts.procedure = NULL;
        opts.replace_version = NULL;
    }
    unpacked = unpack_new(state, archive, name, pkg);
    if (!unpacked)
        return -1;
    if (opts.replace_version)
        rc = wizard_keep_answers(state, name, opts.replace_version, &opts, &kept);
    if (rc == 0 && !wcr_is_cancelled())
        rc = deploy_over(state, unpacked, &ref, &opts, is_dep);
    else
        rc = -1;
    if (path_exists(unpacked))
        (void)remove_tree(unpacked);
    wizard_free_answers(&kept);
    free(unpacked);
    return rc;
}

static int install_one(const wcr_state *state, wcr_install_ctx *ctx, const char *package_spec, int is_dep);

/* installs what is missing among the dependencies of this list; owner is the package that needs them */
static int install_dependencies(const wcr_state *state, wcr_install_ctx *ctx, const char *owner,
                                char *const *depends, size_t count);

/* version of an installed dependency ("name" or "name:version"), NULL if it is missing */
static char *installed_dependency(const wcr_state *state, const char *package_spec, char **out_name)
{
    struct pkg_specifier spec;
    wcr_installed_pkg found = {0};

    *out_name = NULL;
    if (pkg_specifier_parse(package_spec, &spec) != 0)
        return NULL;
    (void)find_installed(state, spec.name, spec.version, &found);
    pkg_specifier_free(&spec);
    *out_name = found.name;
    return found.version;
}

/* an installed dependency may itself miss something, removed since: repairs it */
static int complete_dependency(const wcr_state *state, wcr_install_ctx *ctx, const char *name, const char *version)
{
    char **depends = NULL;
    size_t count = 0;
    char *dir;
    int rc;

    if (install_ctx_has(ctx, name))
        return 0;
    if (install_ctx_add(ctx, name) != 0)
        return -1;
    dir = installed_package_dir(state, name, version);
    rc = dir ? load_depends(dir, &depends, &count) : -1;
    if (rc == 0)
        rc = install_dependencies(state, ctx, name, depends, count);
    free_string_array(depends, count);
    free(dir);
    return rc;
}

static int install_dependency(const wcr_state *state, wcr_install_ctx *ctx, const char *owner, const char *package_spec)
{
    char *name = NULL;
    char *version = installed_dependency(state, package_spec, &name);
    int rc;

    if (version) {
        wcr_emit(state, WCR_EVENT_INFO, "[INFO] install: dependency '%s' already installed", package_spec);
        rc = complete_dependency(state, ctx, name, version);
    } else {
        wcr_emit(state, WCR_EVENT_INFO, "[INFO] install: dependency '%s' required by '%s'", package_spec, owner);
        rc = install_one(state, ctx, package_spec, 1);
    }
    if (rc != 0)
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] install: failed to install dependency '%s'", package_spec);
    free(name);
    free(version);
    return rc;
}

static int install_dependencies(const wcr_state *state, wcr_install_ctx *ctx, const char *owner,
                                char *const *depends, size_t count)
{
    size_t i;

    for (i = 0; i < count; i++) {
        if (install_dependency(state, ctx, owner, depends[i]) != 0)
            return -1;
    }
    return 0;
}

static int install_resolved(const wcr_state *state, wcr_install_ctx *ctx, const char *name,
                            const struct resolved_pkg_s *pkg, int is_dep)
{
    char *archive;
    int rc;

    if (!ctx->fetch_only && install_dependencies(state, ctx, name, pkg->depends, pkg->depends_count) != 0)
        return -1;
    archive = fetch_archive(state, ctx, name, pkg);
    if (!archive)
        return -1;
    rc = ctx->fetch_only ? unpack_preview(state, archive, name)
                         : install_archive(state, ctx, archive, name, pkg, is_dep);
    free(archive);
    return rc;
}

static int copy_field(char **field, const char *value)
{
    if (*field || !value)
        return 0;
    *field = strdup(value);
    return *field ? 0 : -1;
}

static int install_spec(const wcr_state *state, wcr_install_ctx *ctx, const struct pkg_specifier *spec, int is_dep)
{
    struct resolved_pkg_s pkg = {0};
    int rc;

    if (install_ctx_has(ctx, spec->name)) {
        wcr_emit(state, WCR_EVENT_DEBUG, "[DEBUG] install: skipping already-visited '%s'", spec->name);
        return 0;
    }
    if (install_ctx_add(ctx, spec->name) != 0)
        return -1;

    wcr_emit(state, WCR_EVENT_INFO, "[INFO] install: resolving '%s'", spec->name);
    rc = ctx->proto == PROT_WCR ? resolve_wcr(state, ctx, spec, &pkg) : resolve_http(state, ctx, spec, &pkg);
    if (rc == 0 && !is_safe_identifier(pkg.version)) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] install: '%s' has an invalid version in its metadata", spec->name);
        rc = -1;
    }
    if (rc == 0)
        rc = install_resolved(state, ctx, spec->name, &pkg, is_dep);
    if (rc == 0 && !ctx->fetch_only)
        wcr_emit(state, WCR_EVENT_INFO, "[INFO] install: '%s' %s installed successfully", spec->name, pkg.version);
    free_resolved(&pkg);
    return rc;
}

static int install_one(const wcr_state *state, wcr_install_ctx *ctx, const char *package_spec, int is_dep)
{
    struct pkg_specifier spec;
    int rc = -1;

    if (pkg_specifier_parse(package_spec, &spec) != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] install: invalid package specifier '%s'", package_spec);
        return -1;
    }
    if (!is_dep) {
        ctx->arch = spec.arch;
        ctx->machine = spec.machine;
    }
    if (copy_field(&spec.arch, ctx->arch) == 0 && copy_field(&spec.machine, ctx->machine) == 0)
        rc = install_spec(state, ctx, &spec, is_dep);
    pkg_specifier_free(&spec);
    return rc;
}

static int variants_wcr(const wcr_state *state, const char *source_uri,
                        const char *package_name,
                        wcr_pkg_variant **out, size_t *out_count)
{
    wcr_conn *conn = wcr_connect_source(state, source_uri);
    char *listing;
    int rc;

    if (!conn)
        return -1;
    listing = wcr_get_package_listing(conn, package_name);
    wcr_close(conn);
    if (!listing)
        return -1;

    rc = parse_wcr_listing_variants(listing, out, out_count);
    free(listing);
    return rc;
}

static int variants_http(const wcr_state *state, protocol_type proto,
                         const char *source_uri, const char *package_name,
                         wcr_pkg_variant **out, size_t *out_count)
{
    char *list_path = source_list_path(state, source_uri, SOURCE_LIST_EXT);
    char *register_path = NULL;
    char *checksum = NULL;
    char *content = NULL;
    int rc = -1;

    if (list_path && path_exists(list_path)
        && find_package_in_list(list_path, package_name, &register_path, &checksum, NULL) == 0)
        rc = fetch_register(state, proto, source_uri, register_path, &content);
    if (rc == 0)
        rc = parse_register_variants(content, out, out_count);
    free(list_path);
    free(register_path);
    free(checksum);
    free(content);
    return rc;
}

int list_package_variants(const wcr_state *state, protocol_type proto,
                          const char *source_uri, const char *package_name,
                          wcr_pkg_variant **out, size_t *out_count)
{
    *out = NULL;
    *out_count = 0;

    if (!state || !source_uri || !package_name)
        return -1;

    if (proto == PROT_WCR)
        return variants_wcr(state, source_uri, package_name, out, out_count);

    if (curl_global_init(CURL_GLOBAL_DEFAULT) != 0)
        return -1;

    {
        int rc = variants_http(state, proto, source_uri, package_name, out, out_count);
        curl_global_cleanup();
        return rc;
    }
}

static int metadata_wcr(const wcr_state *state, const char *source_uri,
                        const struct pkg_specifier *spec, wcr_pkg_metadata *out)
{
    wcr_conn *conn = wcr_connect_source(state, source_uri);
    char location_hash[256] = {0};
    char *metadata = NULL;
    char *listing;
    int rc = -1;

    if (!conn)
        return -1;
    listing = wcr_get_package_listing(conn, spec->name);
    if (listing && select_variant_wcr(listing, spec, location_hash, sizeof(location_hash)) == 0)
        metadata = wcr_get_package_metadata(conn, spec->name, location_hash);
    wcr_close(conn);
    if (metadata)
        rc = json_parse_metadata(metadata, out);
    free(listing);
    free(metadata);
    return rc;
}

static int metadata_http(const wcr_state *state, protocol_type proto,
                         const char *source_uri, const struct pkg_specifier *spec,
                         wcr_pkg_metadata *out)
{
    char *location = NULL;
    char *url = NULL;
    char *metadata = NULL;
    int rc = -1;

    if (locate_http(state, proto, source_uri, spec, &location) == 0)
        url = build_url(source_uri, location);
    if (url)
        metadata = download_to_string(wcr_state_find_source(state, source_uri), proto, url);
    if (metadata)
        rc = json_parse_metadata(metadata, out);
    free(location);
    free(url);
    free(metadata);
    return rc;
}

int get_package_metadata(const wcr_state *state, protocol_type proto,
                         const char *source_uri, const char *package_spec,
                         wcr_pkg_metadata *out)
{
    struct pkg_specifier spec;
    int rc;

    memset(out, 0, sizeof(*out));
    if (!state || !source_uri || !package_spec)
        return -1;

    if (pkg_specifier_parse(package_spec, &spec) != 0)
        return -1;

    if (proto == PROT_WCR) {
        rc = metadata_wcr(state, source_uri, &spec, out);
        pkg_specifier_free(&spec);
        return rc;
    }

    if (curl_global_init(CURL_GLOBAL_DEFAULT) != 0) {
        pkg_specifier_free(&spec);
        return -1;
    }

    rc = metadata_http(state, proto, source_uri, &spec, out);
    pkg_specifier_free(&spec);
    curl_global_cleanup();
    return rc;
}

void free_package_metadata(wcr_pkg_metadata *meta)
{
    if (!meta)
        return;
    free(meta->name);
    free(meta->version);
    free(meta->arch);
    free(meta->machine);
    free(meta->description);
    free(meta->address);
    free(meta->sha256);
    free(meta->md5);
    free_string_array(meta->depends, meta->depends_count);
    memset(meta, 0, sizeof(*meta));
}

int verify_cached_package(const wcr_state *state, protocol_type proto,
                          const char *source_uri, const char *package_spec,
                          wcr_hash_check *out)
{
    wcr_pkg_metadata meta;
    char *cache_path;

    memset(out, 0, sizeof(*out));
    out->match = -1;

    if (!state || !source_uri || !package_spec)
        return -1;

    if (get_package_metadata(state, proto, source_uri, package_spec, &meta) != 0) {
        wcr_emit(state, WCR_EVENT_ERROR,
                 "[ERROR] verify_cached_package: cannot fetch metadata for '%s'", package_spec);
        return -1;
    }

    if (!meta.sha256 || !meta.address) {
        wcr_emit(state, WCR_EVENT_ERROR,
                 "[ERROR] verify_cached_package: metadata missing SHA256 or address");
        free_package_metadata(&meta);
        return -1;
    }

    out->expected = strdup(meta.sha256);
    cache_path = archive_path(state, meta.address);
    free_package_metadata(&meta);

    if (!cache_path || !out->expected) {
        free(cache_path);
        free_hash_check(out);
        return -1;
    }

    out->actual = calculate_sha256_file(cache_path);
    free(cache_path);

    if (!out->actual) {
        out->match = -1;
        return 0;
    }

    out->match = (strcmp(out->expected, out->actual) == 0) ? 1 : 0;
    return 0;
}

void free_hash_check(wcr_hash_check *check)
{
    if (!check)
        return;
    free(check->expected);
    free(check->actual);
    memset(check, 0, sizeof(*check));
}

int install_package(const wcr_state *state, protocol_type proto, const char *source_uri, const char *package_name)
{
    return install_package_opts(state, proto, source_uri, package_name, NULL);
}

/* install, or (fetch_only) just download + unpack the package for preview */
static int install_dispatch(const wcr_state *state, protocol_type proto, const char *source_uri,
                            const char *package_name, const wcr_install_opts *opts, int fetch_only)
{
    wcr_install_ctx ctx = {0};
    struct operation_s *operation;
    int rc;

    ctx.proto = proto;
    ctx.source_uri = source_uri;
    ctx.opts = opts;
    ctx.fetch_only = fetch_only;

    if (proto != PROT_WCR && curl_global_init(CURL_GLOBAL_DEFAULT) != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] install_package: curl_global_init failed");
        return -1;
    }
    operation = operation_begin(state);
    rc = operation ? install_one(state, &ctx, package_name, 0) : -1;
    operation_end(operation);
    if (proto != PROT_WCR)
        curl_global_cleanup();
    install_ctx_cleanup(&ctx);
    return rc;
}

int install_package_opts(const wcr_state *state, protocol_type proto, const char *source_uri,
                         const char *package_name, const wcr_install_opts *opts)
{
    if (!state || !source_uri || !package_name) {
        wcr_emit(NULL, WCR_EVENT_ERROR, "[ERROR] install_package: state, source_uri or package_name is NULL");
        return -1;
    }
    wcr_emit(state, WCR_EVENT_INFO, "[INFO] install_package: source_uri=%s package=%s proto=%d", source_uri, package_name, proto);
    return install_dispatch(state, proto, source_uri, package_name, opts, 0);
}

int get_package_options(const wcr_state *state, protocol_type proto, const char *source_uri,
                        const char *package_name, const char *prefix,
                        wcr_pkg_option **out, size_t *out_count)
{
    struct pkg_specifier spec;
    char *dir;
    int rc;

    if (!state || !source_uri || !package_name || !out || !out_count)
        return -1;
    *out = NULL;
    *out_count = 0;

    if (install_dispatch(state, proto, source_uri, package_name, NULL, 1) != 0)
        return -1;
    if (pkg_specifier_parse(package_name, &spec) != 0)
        return -1;

    dir = preview_dir(state, spec.name);
    rc = dir ? wizard_list_options(state, dir, NULL, spec.name, prefix, out, out_count) : -1;

    free(dir);
    pkg_specifier_free(&spec);
    return rc;
}

/* F30: options declared by a user procedure (no download needed) */
int get_procedure_options(const wcr_state *state, const char *package_name, const char *procedure,
                          const char *prefix, wcr_pkg_option **out, size_t *out_count)
{
    struct pkg_specifier spec;
    char *base_dir;
    int rc;

    if (!state || !package_name || !procedure || !out || !out_count)
        return -1;
    if (pkg_specifier_parse(package_name, &spec) != 0)
        return -1;
    base_dir = get_cache_path(state, PREVIEW_SUBDIR);
    rc = base_dir ? wizard_list_options(state, base_dir, procedure, spec.name, prefix, out, out_count) : -1;
    free(base_dir);
    pkg_specifier_free(&spec);
    return rc;
}

void free_package_options(wcr_pkg_option *list, size_t count)
{
    size_t i;

    if (!list)
        return;
    for (i = 0; i < count; i++) {
        free(list[i].name);
        free(list[i].type);
        free(list[i].prompt);
        free(list[i].default_value);
    }
    free(list);
}
