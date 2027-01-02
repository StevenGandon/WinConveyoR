#include "wizard_install_info.h"
#include "file_utils.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static FILE *open_info(const char *pkg_dir, const char *mode)
{
    char path[WIZARD_INFO_LINE_MAX];
    int n = snprintf(path, sizeof(path), "%s/%s", pkg_dir, WIZARD_INSTALL_INFO);

    if (n < 0 || (size_t)n >= sizeof(path))
        return (NULL);
    return (fopen(path, mode));
}

static void strip_eol(char *line)
{
    line[strcspn(line, "\r\n")] = '\0';
}

static void save_answers(FILE *fp, const wcr_install_opts *opts)
{
    size_t i;

    if (!opts || !opts->option_values)
        return;
    for (i = 0; i < opts->option_values_count; i++) {
        if (opts->option_values[i] && !strpbrk(opts->option_values[i], "\r\n"))
            (void)fprintf(fp, "%s%s\n", WIZARD_ANSWER_KEY, opts->option_values[i]);
    }
}

int wizard_info_save(const char *pkg_dir, struct _wizard_vm_s *vm, const struct wizard_info_s *info)
{
    const char *value;
    FILE *fp;
    size_t i;
    int failed;

    fp = open_info(pkg_dir, "w");
    if (!fp)
        return (-1);
    (void)fprintf(fp, "%s%s\n%s%s\n", WIZARD_PREFIX_KEY, info->prefix, WIZARD_BASE_PREFIX_KEY, info->base_prefix);
    for (i = 0; i < info->options_count; i++) {
        value = wizard_vm_get_var(vm, info->options[i].name);
        if (value)
            (void)fprintf(fp, "%s%s=%s\n", WIZARD_VAR_KEY, info->options[i].name, value);
    }
    save_answers(fp, info->opts);
    failed = ferror(fp);            /* any of the writes above */
    return (fclose(fp) == 0 && !failed ? 0 : -1);
}

int wizard_info_load(const char *pkg_dir, const char *key, char *out, size_t size)
{
    char line[WIZARD_INFO_LINE_MAX];
    size_t key_len = strlen(key);
    FILE *fp;
    int found = 0;

    fp = open_info(pkg_dir, "r");
    if (!fp)
        return (-1);
    while (!found && fgets(line, sizeof(line), fp)) {
        if (strncmp(line, key, key_len) != 0)
            continue;
        strip_eol(line);
        /* half of a path is another path */
        if ((size_t)snprintf(out, size, "%s", line + key_len) >= size)
            break;
        found = 1;
    }
    (void)fclose(fp);
    return (found ? 0 : -1);
}

int wizard_info_load_answers(const char *pkg_dir, char ***out, size_t *out_count)
{
    char line[WIZARD_INFO_LINE_MAX];
    size_t key_len = strlen(WIZARD_ANSWER_KEY);
    char **grown;
    FILE *fp;
    int rc = 0;

    *out = NULL;
    *out_count = 0;
    fp = open_info(pkg_dir, "r");
    if (!fp)
        return (0);
    while (rc == 0 && fgets(line, sizeof(line), fp)) {
        if (strncmp(line, WIZARD_ANSWER_KEY, key_len) != 0)
            continue;
        strip_eol(line);
        grown = (char **)realloc(*out, (*out_count + 1) * sizeof(*grown));
        if (!grown) {
            rc = -1;
            break;
        }
        *out = grown;
        grown[*out_count] = strdup(line + key_len);
        rc = grown[*out_count] ? 0 : -1;
        *out_count += rc == 0;
    }
    if (ferror(fp))
        rc = -1;
    (void)fclose(fp);
    return (rc);
}

/* "var.NAME=value" -> defines NAME in the VM */
static int load_var_line(struct _wizard_vm_s *vm, char *line)
{
    char *name = line + strlen(WIZARD_VAR_KEY);
    char *eq = strchr(name, '=');

    if (!eq)
        return (0);
    *eq = '\0';
    return (wizard_vm_set_var(vm, name, eq + 1));
}

int wizard_info_load_vars(const char *pkg_dir, struct _wizard_vm_s *vm)
{
    char line[WIZARD_INFO_LINE_MAX];
    size_t key_len = strlen(WIZARD_VAR_KEY);
    FILE *fp;
    int rc = 0;

    fp = open_info(pkg_dir, "r");
    if (!fp)
        return (0);
    while (rc == 0 && fgets(line, sizeof(line), fp)) {
        if (strncmp(line, WIZARD_VAR_KEY, key_len) != 0)
            continue;
        strip_eol(line);
        rc = load_var_line(vm, line);
    }
    if (ferror(fp))
        rc = -1;
    (void)fclose(fp);
    return (rc);
}
