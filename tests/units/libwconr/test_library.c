/* state, files and programs, in a home folder made for each test */
#include <criterion/criterion.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "file_utils.h"
#include "libwconr.h"
#include "pkg_registry.h"
#include "process.h"

#define PATH_SIZE 512

static char home[] = "/tmp/wconr-test-XXXXXX";

static void setup(void)
{
    cr_assert_not_null(mkdtemp(home));
    cr_assert_eq(setenv("HOME", home, 1), 0);
    cr_assert_eq(unsetenv("WCR_ASSETS_PATH"), 0);
}

static void teardown(void)
{
    (void)remove_tree(home);
}

static const char *in_home(const char *name)
{
    static char path[PATH_SIZE];

    (void)snprintf(path, sizeof(path), "%s/%s", home, name);
    return path;
}

static void write_file(const char *path, const char *text)
{
    FILE *fp = fopen(path, "w");

    cr_assert_not_null(fp);
    cr_assert_geq(fputs(text, fp), 0);
    cr_assert_eq(fclose(fp), 0);
}

TestSuite(state, .init = setup, .fini = teardown);
TestSuite(files, .init = setup, .fini = teardown);

Test(state, keeps_the_sources)
{
    wcr_state *state = new_state();
    char path[PATH_SIZE];

    (void)snprintf(path, sizeof(path), "%s", in_home("config"));
    cr_assert_eq(wcr_state_add_source(state, PROT_HTTP, "http://a"), 0);
    cr_assert_eq(wcr_state_add_source(state, PROT_WCR, "b:1674"), 0);
    cr_assert_eq(wcr_source_set_auth(state, 1, "secret", NULL), 0);
    cr_assert_eq(wcr_state_remove_source(state, "http://a"), 0);
    cr_assert_neq(wcr_state_remove_source(state, "http://a"), 0);
    cr_assert_eq(write_state(state, path), 0);
    close_state(state);

    state = load_state(path);
    cr_assert_not_null(state);
    cr_assert_eq(state->sources_count, 1);
    cr_assert_str_eq(state->sources[0]->url, "b:1674");
    cr_assert_str_eq(state->sources[0]->access_key, "secret");
    close_state(state);
    cr_assert_null(load_state(in_home("missing")));
}

Test(state, lists_nothing_at_first)
{
    wcr_state *state = new_state();
    wcr_installed_pkg *list = NULL;
    size_t count = 1;

    cr_assert_eq(list_installed(state, &list, &count), 0);
    cr_assert_eq(count, 0);
    cr_assert_neq(uninstall_package(state, "nothing"), 0);
    close_state(state);
}

Test(state, search_keeps_the_newest_version_of_every_source)
{
    wcr_state *state = new_state();
    wcr_available_pkg *list = NULL;
    size_t count = 0;
    static const char *const urls[] = { "http://a", "http://b" };
    static const char *const lists[] = { "tool,1.9.0,/r,00\nbroken line\n", "tool,1.10.0,/r,00\nother,1.0,/r,00\n" };
    size_t i;

    for (i = 0; i < 2; i++) {
        char *path;

        cr_assert_eq(wcr_state_add_source(state, PROT_HTTP, urls[i]), 0);
        path = source_list_path(state, urls[i], SOURCE_LIST_EXT);
        cr_assert_not_null(path);
        cr_assert_eq(mkdir_p(in_home(".cache/wcr/lists")), 0);
        write_file(path, lists[i]);
        free(path);
    }
    cr_assert_eq(search_available(state, "too", &list, &count), 0);
    cr_assert_eq(count, 1);
    cr_assert_str_eq(list[0].version, "1.10.0");
    free_available_list(list, count);
    close_state(state);
}

Test(files, remove_tree_does_not_follow_links)
{
    cr_assert_eq(mkdir_p(in_home("kept")), 0);
    write_file(in_home("kept/file"), "x");
    cr_assert_eq(mkdir_p(in_home("tree/sub")), 0);
    cr_assert_eq(symlink("../../kept", in_home("tree/sub/link")), 0);
    cr_assert_eq(remove_tree(in_home("tree")), 0);
    cr_assert_not(path_exists(in_home("tree")));
    cr_assert(path_exists(in_home("kept/file")));
}

Test(files, prune_keeps_folders_with_files)
{
    cr_assert_eq(mkdir_p(in_home("tree/empty/deep")), 0);
    cr_assert_eq(mkdir_p(in_home("tree/used")), 0);
    write_file(in_home("tree/used/file"), "x");
    prune_empty_dirs(in_home("tree"));
    cr_assert_not(path_exists(in_home("tree/empty")));
    cr_assert(path_exists(in_home("tree/used/file")));
}

Test(process, reports_the_status_and_never_uses_a_shell)
{
    static const char *const ok[] = { "true", NULL };
    static const char *const failing[] = { "false", NULL };
    static const char *const missing[] = { "wcr-no-such-program", NULL };
    static const char *const quoted[] = { "test", "$(exit 1); \"a' b", "=", "$(exit 1); \"a' b", NULL };

    cr_assert_eq(run_process(ok), 0);
    cr_assert_eq(run_process(failing), -1);
    cr_assert_eq(run_process_quiet(missing), -1);
    cr_assert_eq(run_process(quoted), 0);
}
