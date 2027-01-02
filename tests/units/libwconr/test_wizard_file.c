/* .WIZARD files come from the network: a damaged one is refused, it never crashes the client.
 * fixtures/integration_demo.WIZARD is built with
 *   wcrpackager.py --wizard examples/integration_demo/config-1.0.0.yaml <file> */
#include <criterion/criterion.h>
#include <criterion/redirect.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

#include "wizard_options.h"
#include "wizard_private.h"

#define FIXTURE TEST_FIXTURES_DIR "/integration_demo.WIZARD"
#define FIXTURE_MAX 65536

static unsigned char content[FIXTURE_MAX];
static size_t content_size;

static void load_fixture(void)
{
    FILE *fp = fopen(FIXTURE, "rb");

    cr_assert_not_null(fp);
    content_size = fread(content, 1, sizeof(content), fp);
    (void)fclose(fp);
    cr_assert_gt(content_size, WIZARD_HEADER_SIZE);
}

/* reads everything a file declares, without running it */
static void read_all(struct _wizard_vm_s *vm, const unsigned char *data, size_t size)
{
    char path[] = "/tmp/wizard-test-XXXXXX";
    int fd = mkstemp(path);
    struct _wizard_ctx_s *ctx;
    struct wizard_option_s *options = NULL;
    size_t count = 0;
    uint64_t i;

    cr_assert_geq(fd, 0);
    cr_assert_eq(write(fd, data, size), (ssize_t)size);
    (void)close(fd);
    ctx = wizard_open(path);
    (void)unlink(path);
    if (!ctx)
        return;
    for (i = 0; i < wizard_get_section_count(ctx); i++) {
        const char *name;
        uint32_t len;

        (void)wizard_get_section_name(ctx, wizard_get_section(ctx, i), &name, &len);
        (void)wizard_vm_disasm(vm, ctx, wizard_get_section(ctx, i));
    }
    if (wizard_read_options(vm, ctx, &options, &count) == 0)
        wizard_free_options(options, count);
    wizard_close(ctx);
}

Test(wizard_file, reads_the_options)
{
    struct _wizard_vm_s *vm = wizard_vm_init(TEST_ASSETS_DIR);
    struct _wizard_ctx_s *ctx = wizard_open(FIXTURE);
    struct wizard_option_s *options = NULL;
    size_t count = 0;

    cr_assert_not_null(vm);
    cr_assert_not_null(ctx);
    cr_assert_eq(wizard_read_options(vm, ctx, &options, &count), 0);
    cr_assert_eq(count, 1);
    cr_assert_str_eq(options[0].name, "DATA_DIR");
    cr_assert_str_eq(options[0].type, WIZARD_OPTION_PATH);
    wizard_free_options(options, count);
    wizard_close(ctx);
    wizard_vm_close(vm);
}

Test(wizard_file, refuses_other_files)
{
    cr_assert_null(wizard_open("/does/not/exist"));
    cr_assert_null(wizard_open(TEST_ASSETS_DIR "/instructions_v0.xml"));
}

Test(wizard_file, survives_a_truncated_file)
{
    struct _wizard_vm_s *vm = wizard_vm_init(TEST_ASSETS_DIR);
    size_t size;

    cr_redirect_stdout();
    cr_redirect_stderr();
    load_fixture();
    for (size = 0; size < content_size; size++)
        read_all(vm, content, size);
    wizard_vm_close(vm);
}

Test(wizard_file, survives_a_damaged_byte_anywhere)
{
    static const unsigned char damages[] = { 0x00, 0x7f, 0xff };
    struct _wizard_vm_s *vm = wizard_vm_init(TEST_ASSETS_DIR);
    unsigned char saved;
    size_t i;
    size_t j;

    cr_redirect_stdout();
    cr_redirect_stderr();
    load_fixture();
    for (i = 0; i < content_size; i++) {
        saved = content[i];
        for (j = 0; j < sizeof(damages); j++) {
            content[i] = damages[j];
            read_all(vm, content, content_size);
        }
        content[i] = saved;
    }
    wizard_vm_close(vm);
}

Test(wizard_vm, expands_variables)
{
    struct _wizard_vm_s *vm = wizard_vm_init(TEST_ASSETS_DIR);
    char *text;

    cr_assert_eq(wizard_vm_set_var(vm, "PREFIX", "/opt"), 0);
    cr_assert_eq(wizard_vm_set_var(vm, "PREFIX", "/usr"), 0);
    text = wizard_vm_expand(vm, "${PREFIX}/bin:${PREFIX}");
    cr_assert_str_eq(text, "/usr/bin:/usr");
    free(text);
    cr_assert_null(wizard_vm_expand(vm, "${WCR_TEST_UNKNOWN_VARIABLE}"));
    cr_assert_neq(strlen(wizard_vm_error(vm)), 0);
    wizard_vm_close(vm);
}
