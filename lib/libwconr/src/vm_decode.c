#include "vm_internal.h"

/* number of elements that follow. An array announces it in 4 bytes: a damaged one could ask for
 * gigabytes, so the elements must fit in what is left of the section */
static int vm_decode_count(const unsigned char *data, uint64_t size, uint64_t *ip, int is_array, size_t width,
                           uint32_t *count)
{
    *count = 1;
    if (*ip > size)
        return (-1);
    if (is_array) {
        if (size - *ip < 4)
            return (-1);
        *count = wizard_be32(data + *ip);
        *ip += 4;
    }
    return (*count > (size - *ip) / width ? -1 : 0);
}

static int vm_decode_str(const struct _wizard_ctx_s *ctx, const unsigned char *data, uint64_t *ip,
                         struct vm_arg_value *out)
{
    const char *s;
    uint32_t slen;
    uint32_t i;

    out->v.str.data = (char **)calloc(out->count, sizeof(char *));
    out->v.str.lens = (uint32_t *)calloc(out->count, sizeof(uint32_t));
    if (!out->v.str.data || !out->v.str.lens)
        return (-1);

    for (i = 0; i < out->count; i++) {
        if (wizard_get_string(ctx, wizard_be32(data + *ip), &s, &slen) != 0)
            return (-1);
        *ip += 4;
        out->v.str.data[i] = (char *)malloc((size_t)slen + 1);
        if (!out->v.str.data[i])
            return (-1);
        memcpy(out->v.str.data[i], s, slen);
        out->v.str.data[i][slen] = '\0';
        out->v.str.lens[i] = slen;
    }
    return (0);
}

static int vm_decode_int(const unsigned char *data, uint64_t *ip, size_t width, struct vm_arg_value *out)
{
    void *values = calloc(out->count, width);
    uint32_t i;

    if (!values)
        return (-1);
    out->v.u8 = (uint8_t *)values;
    for (i = 0; i < out->count; i++, *ip += width) {
        switch (width) {
            case 1:  out->v.u8[i] = data[*ip]; break;
            case 2:  out->v.u16[i] = wizard_be16(data + *ip); break;
            case 4:  out->v.u32[i] = wizard_be32(data + *ip); break;
            default: out->v.u64[i] = wizard_be64(data + *ip); break;
        }
    }
    return (0);
}

/* bytes of one element in the section, 0 for an unknown type */
static size_t vm_type_width(enum vm_base_type base)
{
    switch (base) {
        case VM_BASE_U8:  return (1);
        case VM_BASE_U16: return (2);
        case VM_BASE_STR:
        case VM_BASE_U32: return (4);
        case VM_BASE_U64: return (8);
    }
    return (0);
}

int vm_decode_arg(const struct _wizard_ctx_s *ctx,
                  const unsigned char *data, uint64_t size,
                  uint64_t *ip, struct vm_arg_type type,
                  struct vm_arg_value *out)
{
    size_t width = vm_type_width(type.base);
    int rc;

    if (!ctx || !data || !ip || !out)
        return (-1);

    memset(out, 0, sizeof(*out));
    out->type = type;
    if (width == 0 || vm_decode_count(data, size, ip, type.is_array, width, &out->count) != 0) {
        out->count = 0;
        return (-1);
    }
    if (out->count == 0)
        return (0);

    rc = type.base == VM_BASE_STR ? vm_decode_str(ctx, data, ip, out) : vm_decode_int(data, ip, width, out);
    if (rc != 0) {
        vm_free_args(out, 1);
        memset(out, 0, sizeof(*out));       /* nothing left to free for the caller */
        out->type = type;
    }
    return (rc);
}

void vm_free_args(struct vm_arg_value *args, uint32_t count)
{
    uint32_t i;
    uint32_t j;

    if (!args)
        return;

    for (i = 0; i < count; i++) {
        switch (args[i].type.base) {
            case VM_BASE_STR:
                if (args[i].v.str.data) {
                    for (j = 0; j < args[i].count; j++)
                        if (args[i].v.str.data[j])
                            (void)free(args[i].v.str.data[j]);
                    (void)free(args[i].v.str.data);
                }
                if (args[i].v.str.lens)
                    (void)free(args[i].v.str.lens);
                break;
            case VM_BASE_U8:
                if (args[i].v.u8)
                    (void)free(args[i].v.u8);
                break;
            case VM_BASE_U16:
                if (args[i].v.u16)
                    (void)free(args[i].v.u16);
                break;
            case VM_BASE_U32:
                if (args[i].v.u32)
                    (void)free(args[i].v.u32);
                break;
            case VM_BASE_U64:
                if (args[i].v.u64)
                    (void)free(args[i].v.u64);
                break;
        }
    }
}
