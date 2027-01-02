/* The operands of the instructions come from the network as well: each type is
 * decoded, and what does not fit in the section is refused without anything
 * left to free. */
#include <criterion/criterion.h>
#include <criterion/redirect.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

#include "vm_internal.h"
#include "wizard_install_info.h"

#define FIXTURE TEST_FIXTURES_DIR "/integration_demo.WIZARD"

static struct _wizard_ctx_s *ctx;

static void setup(void) {
  ctx = wizard_open(FIXTURE);
  cr_assert_not_null(ctx);
}

static void teardown(void) { wizard_close(ctx); }

TestSuite(vm_decode, .init = setup, .fini = teardown);

static int decode(enum vm_base_type base, int is_array,
                  const unsigned char *data, uint64_t size,
                  struct vm_arg_value *out, uint64_t *ip) {
  struct vm_arg_type type = {base, is_array};

  *ip = 0;
  return (vm_decode_arg(ctx, data, size, ip, type, out));
}

static void refuse(enum vm_base_type base, int is_array,
                   const unsigned char *data, uint64_t size) {
  struct vm_arg_value out;
  uint64_t ip;

  cr_expect_eq(decode(base, is_array, data, size, &out, &ip), -1,
               "type %d, array %d, %d bytes", (int)base, is_array, (int)size);
  cr_expect_eq(out.count, 0);
  cr_expect_null(out.v.str.data);
  cr_expect_null(out.v.str.lens);
  vm_free_args(&out, 1);
}

Test(vm_decode, reads_the_integers) {
  static const unsigned char data[] = {0x01, 0x02, 0x03, 0x04,
                                       0x05, 0x06, 0x07, 0x08};
  struct vm_arg_value out;
  uint64_t ip;

  cr_assert_eq(decode(VM_BASE_U8, 0, data, sizeof(data), &out, &ip), 0);
  cr_expect_eq(out.v.u8[0], 0x01);
  cr_expect_eq(ip, 1);
  vm_free_args(&out, 1);
  cr_assert_eq(decode(VM_BASE_U16, 0, data, sizeof(data), &out, &ip), 0);
  cr_expect_eq(out.v.u16[0], 0x0102);
  cr_expect_eq(ip, 2);
  vm_free_args(&out, 1);
  cr_assert_eq(decode(VM_BASE_U32, 0, data, sizeof(data), &out, &ip), 0);
  cr_expect_eq(out.v.u32[0], 0x01020304);
  cr_expect_eq(ip, 4);
  vm_free_args(&out, 1);
  cr_assert_eq(decode(VM_BASE_U64, 0, data, sizeof(data), &out, &ip), 0);
  cr_expect_eq(out.v.u64[0], 0x0102030405060708);
  cr_expect_eq(ip, 8);
  vm_free_args(&out, 1);
}

Test(vm_decode, reads_the_arrays) {
  static const unsigned char numbers[] = {0, 0, 0, 2, 0x01, 0x02, 0x03, 0x04};
  static const unsigned char strings[] = {0, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0};
  struct vm_arg_value out;
  uint64_t ip;

  cr_assert_eq(decode(VM_BASE_U16, 1, numbers, sizeof(numbers), &out, &ip), 0);
  cr_expect_eq(out.count, 2);
  cr_expect_eq(out.v.u16[1], 0x0304);
  cr_expect_eq(ip, sizeof(numbers));
  vm_free_args(&out, 1);
  cr_assert_eq(decode(VM_BASE_STR, 1, strings, sizeof(strings), &out, &ip), 0);
  cr_expect_eq(out.count, 2);
  cr_expect_str_eq(out.v.str.data[0], out.v.str.data[1]);
  cr_expect_eq(strlen(out.v.str.data[1]), out.v.str.lens[1]);
  cr_expect_eq(ip, sizeof(strings));
  vm_free_args(&out, 1);
}

Test(vm_decode, reads_an_empty_array) {
  static const unsigned char data[4] = {0};
  struct vm_arg_value out;
  uint64_t ip;

  cr_assert_eq(decode(VM_BASE_STR, 1, data, sizeof(data), &out, &ip), 0);
  cr_expect_eq(out.count, 0);
  cr_expect_eq(ip, 4);
  vm_free_args(&out, 1);
}

Test(vm_decode, refuses_what_does_not_fit) {
  /* an array of 3 elements, then the bytes of a part of them */
  static const unsigned char data[] = {0, 0, 0, 3, 0, 0, 0,
                                       0, 0, 0, 0, 0, 0, 0};
  static const unsigned char huge[] = {0xff, 0xff, 0xff, 0xff, 0, 0,
                                       0,    0,    0,    0,    0, 0};
  static const struct {
    enum vm_base_type base;
    uint64_t width;
  } types[] = {{VM_BASE_STR, 4},
               {VM_BASE_U8, 1},
               {VM_BASE_U16, 2},
               {VM_BASE_U32, 4},
               {VM_BASE_U64, 8}};
  size_t i;
  uint64_t size;

  for (i = 0; i < sizeof(types) / sizeof(types[0]); i++) {
    for (size = 0; size < types[i].width; size++)
      refuse(types[i].base, 0, data, size);
    for (size = 0; size < 4 + 3 * types[i].width && size <= sizeof(data);
         size++)
      refuse(types[i].base, 1, data, size);
    refuse(types[i].base, 1, huge, sizeof(huge));
  }
  refuse((enum vm_base_type)42, 0, data, sizeof(data));
}

Test(vm_decode, refuses_an_unknown_string) {
  static const unsigned char data[] = {0, 0, 0,    2,    0,    0,
                                       0, 0, 0xff, 0xff, 0xff, 0xff};

  refuse(VM_BASE_STR, 1, data, sizeof(data));
  refuse(VM_BASE_STR, 0, data + 8, 4);
}

Test(vm_decode, refuses_a_position_after_the_end) {
  static const unsigned char data[8] = {0};
  struct vm_arg_type type = {VM_BASE_U8, 0};
  struct vm_arg_value out;
  uint64_t ip = sizeof(data) + 1;

  cr_expect_eq(vm_decode_arg(ctx, data, sizeof(data), &ip, type, &out), -1);
  cr_expect_eq(vm_decode_arg(ctx, NULL, 0, &ip, type, &out), -1);
  vm_free_args(NULL, 3);
}

/* ── vm_parse.c ── */

static int parse(const char *xml, struct vm_iset_s *iset) {
  char path[] = "/tmp/iset-test-XXXXXX";
  int fd = mkstemp(path);
  int rc;

  cr_assert_geq(fd, 0);
  cr_assert_eq(write(fd, xml, strlen(xml)), (ssize_t)strlen(xml));
  (void)close(fd);
  rc = vm_parse_xml(path, iset);
  (void)unlink(path);
  return (rc);
}

Test(vm_parse, refuses_what_is_not_an_instruction_set) {
  static const char *const files[] = {
      "",
      "not xml",
      "<wizard>",
      "<wizard/>",
      "<other version=\"0\"/>",
      "<instructions/>",
      "<instructions version=\"0\"/>",
  };
  struct vm_iset_s iset;
  size_t i;

  cr_redirect_stderr();
  for (i = 0; i < sizeof(files) / sizeof(files[0]); i++)
    cr_expect_eq(parse(files[i], &iset), -1, "%s", files[i]);
  cr_expect_eq(vm_parse_xml("/does/not/exist.xml", &iset), -1);
}

/* ── wizard_install_info.c ── */

Test(install_info, refuses_a_path_that_does_not_fit) {
  char folder[] = "/tmp/info-test-XXXXXX";
  char path[64];
  char value[8];
  FILE *fp;

  cr_assert_not_null(mkdtemp(folder));
  (void)snprintf(path, sizeof(path), "%s/%s", folder, WIZARD_INSTALL_INFO);
  fp = fopen(path, "w");
  cr_assert_not_null(fp);
  (void)fprintf(fp, "%s/opt/ab\n%s/opt/abcdef\n", WIZARD_BASE_PREFIX_KEY,
                WIZARD_PREFIX_KEY);
  (void)fclose(fp);
  cr_expect_eq(
      wizard_info_load(folder, WIZARD_BASE_PREFIX_KEY, value, sizeof(value)),
      0);
  cr_expect_str_eq(value, "/opt/ab");
  /* "/opt/ab" would be the folder of something else */
  cr_expect_eq(
      wizard_info_load(folder, WIZARD_PREFIX_KEY, value, sizeof(value)), -1);
  (void)unlink(path);
  (void)rmdir(folder);
}
