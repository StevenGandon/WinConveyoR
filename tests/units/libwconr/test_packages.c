/* names, versions and lists of packages: everything that comes from a mirror or from the user */
#include <criterion/criterion.h>
#include <limits.h>
#include <stdlib.h>
#include <string.h>

#include "libwconr.h"
#include "pkg_parsing.h"
#include "pkg_specifier.h"
#include "pkg_variant.h"
#include "str_utils.h"

#define COUNT_OF(array) (sizeof(array) / sizeof(*(array)))

#define REGISTER \
    "Architecture: any\nVersion: 9.0.0\nMachine: plan9\nLocation: /pkgs/plan9.json\n\n" \
    "Architecture: any\nVersion: 1.10.0\nMachine: any\nLocation: /pkgs/new.json\n\n" \
    "Architecture: any\nVersion: 1.9.0\nMachine: any\nLocation: /pkgs/old.json\n"

Test(version_compare, sorts_from_oldest_to_newest)
{
    static const char *const sorted[] = {
        "0.9", "1.0.0-alpha", "1.0.0-rc1", "1.0.0", "1.0.1", "1.9.0", "1.10.0", "2.0", "10.0"
    };
    size_t i;
    size_t j;

    for (i = 0; i < COUNT_OF(sorted); i++) {
        cr_assert_eq(wcr_version_compare(sorted[i], sorted[i]), 0);
        for (j = i + 1; j < COUNT_OF(sorted); j++) {
            cr_expect_lt(wcr_version_compare(sorted[i], sorted[j]), 0, "%s < %s", sorted[i], sorted[j]);
            cr_expect_gt(wcr_version_compare(sorted[j], sorted[i]), 0, "%s > %s", sorted[j], sorted[i]);
        }
    }
}

Test(version_compare, handles_numbers_of_any_length)
{
    cr_assert_lt(wcr_version_compare("1.99999999999999999999998", "1.99999999999999999999999"), 0);
    cr_assert_eq(wcr_version_compare("1.007", "1.7"), 0);
}

Test(parse_long, accepts_only_whole_numbers_in_range)
{
    long value = 0;

    cr_assert_eq(parse_long("42", 0, 100, &value), 0);
    cr_assert_eq(value, 42);
    cr_assert_neq(parse_long("", 0, 100, &value), 0);
    cr_assert_neq(parse_long("4x", 0, 100, &value), 0);
    cr_assert_neq(parse_long("101", 0, 100, &value), 0);
    cr_assert_neq(parse_long("-1", 0, 100, &value), 0);
    cr_assert_neq(parse_long("99999999999999999999999", 0, LONG_MAX, &value), 0);
}

Test(safe_identifier, refuses_what_could_leave_the_package_folder)
{
    static const char *const good[] = { "tool", "lib-foo_2", "1.0.0+build~1" };
    static const char *const bad[] = { "", ".", "..", ".hidden", "a/b", "a\\b", "C:", "a b", "a\"b", "a\nb", "caf\xc3\xa9" };
    size_t i;

    for (i = 0; i < COUNT_OF(good); i++)
        cr_expect(is_safe_identifier(good[i]), "%s", good[i]);
    for (i = 0; i < COUNT_OF(bad); i++)
        cr_expect_not(is_safe_identifier(bad[i]), "%s", bad[i]);
}

Test(specifier, splits_every_field)
{
    struct pkg_specifier spec;

    cr_assert_eq(pkg_specifier_parse("tool:1.2.3@x64#windows", &spec), 0);
    cr_assert_str_eq(spec.name, "tool");
    cr_assert_str_eq(spec.version, "1.2.3");
    cr_assert_str_eq(spec.arch, "x64");
    cr_assert_str_eq(spec.machine, "windows");
    pkg_specifier_free(&spec);

    cr_assert_eq(pkg_specifier_parse("tool#linux", &spec), 0);
    cr_assert_null(spec.version);
    cr_assert_null(spec.arch);
    cr_assert_str_eq(spec.machine, "linux");
    pkg_specifier_free(&spec);
}

Test(specifier, refuses_hostile_input)
{
    static const char *const bad[] = { "", ":1.0", "../etc", "a/b", "tool:../x", "tool:1@../x", "tool#a/b" };
    struct pkg_specifier spec;
    size_t i;

    cr_assert_eq(pkg_specifier_parse(NULL, &spec), -1);
    for (i = 0; i < COUNT_OF(bad); i++)
        cr_expect_eq(pkg_specifier_parse(bad[i], &spec), -1, "%s", bad[i]);
}

Test(variant, prefers_the_newest_build_that_runs_here)
{
    struct pkg_specifier spec;
    char *location = NULL;

    cr_assert_eq(pkg_specifier_parse("tool", &spec), 0);
    cr_assert_eq(select_variant_register(REGISTER, &spec, &location), 0);
    cr_assert_str_eq(location, "/pkgs/new.json");
    free(location);
    pkg_specifier_free(&spec);
}

Test(variant, obeys_the_specifier)
{
    struct pkg_specifier spec;
    char *location = NULL;

    cr_assert_eq(pkg_specifier_parse("tool:1.9.0", &spec), 0);
    cr_assert_eq(select_variant_register(REGISTER, &spec, &location), 0);
    cr_assert_str_eq(location, "/pkgs/old.json");
    free(location);
    pkg_specifier_free(&spec);

    location = NULL;
    cr_assert_eq(pkg_specifier_parse("tool:9.0.0", &spec), 0);
    cr_assert_neq(select_variant_register(REGISTER, &spec, &location), 0, "built for another system");
    pkg_specifier_free(&spec);
}

Test(variant, prefers_a_build_made_for_this_machine)
{
    struct pkg_specifier spec = { .name = (char *)"tool" };
    int exact = variant_rank(&spec, "1.0", host_arch_name(), host_machine_name());
    int any = variant_rank(&spec, "1.0", VARIANT_ANY, VARIANT_ANY);

    cr_assert_gt(exact, any);
    cr_assert(variant_is_better("1.0", exact, "1.0", any));
    cr_assert_not(variant_is_better("1.0", exact, "1.1", any), "the version comes first");
}

Test(register, lists_every_variant)
{
    struct wcr_pkg_variant_s *variants = NULL;
    size_t count = 0;

    cr_assert_eq(parse_register_variants(REGISTER, &variants, &count), 0);
    cr_assert_eq(count, 3);
    cr_assert_str_eq(variants[0].machine, "plan9");
    cr_assert_str_eq(variants[2].version, "1.9.0");
    free_variant_list(variants, count);
}

Test(metadata, reads_a_complete_document)
{
    struct wcr_pkg_metadata_s meta;

    memset(&meta, 0, sizeof(meta));
    cr_assert_eq(json_parse_metadata("{\"package\":\"app\",\"version\":\"1.0\",\"SHA256\":\"ab\","
                                     "\"depends\":[\"x\",\"y\"]}", &meta), 0);
    cr_assert_str_eq(meta.version, "1.0");
    cr_assert_eq(meta.depends_count, 2);
    cr_assert_str_eq(meta.depends[1], "y");
    free_package_metadata(&meta);
}

Test(metadata, survives_broken_documents)
{
    static const char *const documents[] = { "", "{", "[]", "null", "{\"depends\":[1]}", "{\"version\":{}}" };
    struct wcr_pkg_metadata_s meta;
    size_t i;

    for (i = 0; i < COUNT_OF(documents); i++) {
        memset(&meta, 0, sizeof(meta));
        if (json_parse_metadata(documents[i], &meta) == 0)
            free_package_metadata(&meta);
    }
}
