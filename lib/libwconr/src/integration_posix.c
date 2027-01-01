#ifndef _WIN32

    #include "integration_backend.h"
    #include "file_utils.h"
    #include "process.h"
    #include "wcr_event_internal.h"

    #include <ctype.h>
    #include <errno.h>
    #include <stdio.h>
    #include <stdlib.h>
    #include <string.h>
    #include <sys/stat.h>
    #include <unistd.h>

    #define ENV_SCRIPTS_DIR  ".config/wcr/env.d"
    #define ENV_LOADER       ".config/wcr/env.sh"
    #define ENV_HOOK         "[ -f \"$HOME/.config/wcr/env.sh\" ] && . \"$HOME/.config/wcr/env.sh\""
    #define APPLICATIONS_DIR ".local/share/applications"
    #define USER_DIRS_FILE   ".config/user-dirs.dirs"
    #define DEFAULT_DESKTOP  "Desktop"
    #define USER_UNITS_DIR   ".config/systemd/user"
    #define SYSTEM_UNITS_DIR "/etc/systemd/system"
    #define EXECUTABLE_MODE  0755

static int home_path(char *out, size_t size, const char *relative)
{
    const char *home = getenv("HOME");

    return home && *home ? join_path(out, size, home, relative) : -1;
}

/* ── Environment: ~/.config/wcr/env.d/<package>.sh, loaded by the shells ─── */

static int env_script_path(const struct integration_ctx_s *ctx, char *out, size_t size)
{
    char dir[PATH_BUFFER_SIZE];
    char file[PATH_BUFFER_SIZE];

    if (home_path(dir, sizeof(dir), ENV_SCRIPTS_DIR) != 0 || mkdir_p(dir) != 0)
        return -1;
    (void)snprintf(file, sizeof(file), "%s@%s.sh", ctx->name, ctx->version);
    return join_path(out, size, dir, file);
}

static int write_env_loader(void)
{
    char path[PATH_BUFFER_SIZE];
    FILE *fp;

    if (home_path(path, sizeof(path), ENV_LOADER) != 0)
        return -1;
    if (path_exists(path))
        return 0;
    fp = fopen(path, "w");
    if (!fp)
        return -1;
    (void)fputs("# Written by WinConveyoR: variables of the installed packages\n"
                "if [ -d \"$HOME/" ENV_SCRIPTS_DIR "\" ]; then\n"
                "    for wcr_env in $(ls \"$HOME/" ENV_SCRIPTS_DIR "\"); do\n"
                "        . \"$HOME/" ENV_SCRIPTS_DIR "/$wcr_env\"\n"
                "    done\n"
                "    unset wcr_env\n"
                "fi\n",
                fp);
    return close_written(fp);
}

static int file_contains(const char *path, const char *text)
{
    char *content = read_file_text(path);
    int found = content && strstr(content, text);

    free(content);
    return found;
}

/* makes a shell startup file load the variables; only creates it when asked to */
static int hook_shell(const char *file, int create)
{
    char path[PATH_BUFFER_SIZE];
    FILE *fp;

    if (home_path(path, sizeof(path), file) != 0)
        return -1;
    if (!path_exists(path) && !create)
        return 0;
    if (file_contains(path, ENV_LOADER))
        return 0;
    fp = fopen(path, "a");
    if (!fp)
        return -1;
    (void)fputs("\n# WinConveyoR packages\n" ENV_HOOK "\n", fp);
    return close_written(fp);
}

static int hook_shells(void)
{
    #ifdef __APPLE__
    const int create_zprofile = 1;      /* zsh is the default shell */
    #else
    const int create_zprofile = 0;
    #endif

    if (write_env_loader() != 0 || hook_shell(".profile", 1) != 0)
        return -1;
    /* these replace ~/.profile when they exist, or are the only ones read by a terminal */
    (void)hook_shell(".bash_profile", 0);
    (void)hook_shell(".bashrc", 0);
    (void)hook_shell(".zshrc", 0);
    (void)hook_shell(".zprofile", create_zprofile);
    return 0;
}

/* single quotes: nothing is interpreted by the shell */
static void write_shell_quoted(FILE *fp, const char *value)
{
    (void)fputc('\'', fp);
    for (; *value; value++) {
        if (*value == '\'')
            (void)fputs("'\\''", fp);
        else
            (void)fputc(*value, fp);
    }
    (void)fputc('\'', fp);
}

static FILE *open_env_script(const struct integration_ctx_s *ctx)
{
    char path[PATH_BUFFER_SIZE];

    if (env_script_path(ctx, path, sizeof(path)) != 0 || hook_shells() != 0) {
        wcr_emit(ctx->state, WCR_EVENT_ERROR, "[ERROR] integration: cannot write the variables of '%s' in the home folder", ctx->name);
        return NULL;
    }
    return fopen(path, "a");
}

int backend_env(const struct integration_ctx_s *ctx, const char *name, const char *value)
{
    FILE *fp = open_env_script(ctx);

    if (!fp)
        return -1;
    (void)fprintf(fp, "export %s=", name);
    write_shell_quoted(fp, value);
    (void)fputc('\n', fp);
    if (close_written(fp) != 0)
        return -1;
    return journal_append(ctx, INTEGRATION_ENV, name, value, NULL);
}

int backend_path_add(const struct integration_ctx_s *ctx, const char *path)
{
    FILE *fp = open_env_script(ctx);

    if (!fp)
        return -1;
    (void)fputs("wcr_dir=", fp);
    write_shell_quoted(fp, path);
    (void)fprintf(fp, "\ncase \":$PATH:\" in *\":$wcr_dir:\"*) ;; *) export PATH=\"%s\" ;; esac\nunset wcr_dir\n",
                  ctx->side_by_side ? "$PATH:$wcr_dir" : "$wcr_dir:$PATH");
    if (close_written(fp) != 0)
        return -1;
    return journal_append(ctx, INTEGRATION_PATH, path, NULL);
}

/* the script holds every variable of the package: the first line reverted removes it */
static int revert_env(const struct integration_ctx_s *ctx)
{
    char path[PATH_BUFFER_SIZE];

    if (env_script_path(ctx, path, sizeof(path)) != 0)
        return -1;
    return (unlink(path) == 0 || errno == ENOENT) ? 0 : -1;
}

int backend_registry(const struct integration_ctx_s *ctx, const char *key, const char *name,
                     const char *type, const char *value)
{
    (void)type;
    (void)value;
    wcr_emit(ctx->state, WCR_EVENT_DEBUG, "[DEBUG] integration: registry value %s\\%s ignored on this system", key, name);
    return 0;
}

/* ── Shortcuts: .desktop entries ─────────────────────────────────────────── */

/* the desktop folder has a localised name ("Bureau"), given by xdg-user-dirs */
static int desktop_dir(char *out, size_t size)
{
    static const char key[] = "XDG_DESKTOP_DIR=\"$HOME/";
    char path[PATH_BUFFER_SIZE];
    char relative[PATH_BUFFER_SIZE] = DEFAULT_DESKTOP;
    char *content = NULL;
    const char *found = NULL;

    if (home_path(path, sizeof(path), USER_DIRS_FILE) == 0)
        content = read_file_text(path);
    if (content)
        found = strstr(content, key);
    if (found) {
        found += sizeof(key) - 1;
        (void)snprintf(relative, sizeof(relative), "%.*s", (int)strcspn(found, "\"\n"), found);
    }
    free(content);
    return home_path(out, size, relative);
}

/* Exec= has its own quoting rules (Desktop Entry Specification) */
static void write_exec_quoted(FILE *fp, const char *value)
{
    (void)fputc('"', fp);
    for (; *value; value++) {
        if (strchr("\"`$\\", *value))
            (void)fputs(*value == '\\' ? "\\\\\\" : "\\\\", fp);
        if (*value == '%')
            (void)fputc('%', fp);
        (void)fputc(*value, fp);
    }
    (void)fputc('"', fp);
}

static int write_desktop_entry(const char *path, const struct shortcut_s *shortcut)
{
    FILE *fp = fopen(path, "w");

    if (!fp)
        return -1;
    (void)fprintf(fp, "[Desktop Entry]\nType=Application\nName=%s\nExec=", shortcut->name);
    write_exec_quoted(fp, shortcut->target);
    if (*shortcut->args)
        (void)fprintf(fp, " %s", shortcut->args);
    if (*shortcut->icon)
        (void)fprintf(fp, "\nIcon=%s", shortcut->icon);
    (void)fputs("\nTerminal=false\n", fp);
    if (close_written(fp) != 0)
        return -1;
    return chmod(path, EXECUTABLE_MODE);
}

int backend_shortcut(const struct integration_ctx_s *ctx, const struct shortcut_s *shortcut)
{
    char dir[PATH_BUFFER_SIZE];
    char file[PATH_BUFFER_SIZE];
    char path[PATH_BUFFER_SIZE];
    char *p;

    if (strpbrk(shortcut->args, "\r\n") || strpbrk(shortcut->icon, "\r\n") || strpbrk(shortcut->target, "\r\n"))
        return -1;
    (void)snprintf(file, sizeof(file), "wcr-%s.desktop", shortcut->name);
    for (p = file; *p; p++) {
        if (isspace((unsigned char)*p))
            *p = '-';
    }
    if ((strcmp(shortcut->location, SHORTCUT_DESKTOP) == 0 ? desktop_dir(dir, sizeof(dir))
                                                           : home_path(dir, sizeof(dir), APPLICATIONS_DIR))
            != 0
        || mkdir_p(dir) != 0 || join_path(path, sizeof(path), dir, file) != 0)
        return -1;
    if (path_exists(path)) {
        wcr_emit(ctx->state, WCR_EVENT_WARNING, "[WARNING] integration: shortcut %s already exists, kept as is", path);
        return 0;
    }
    if (write_desktop_entry(path, shortcut) != 0)
        return -1;
    wcr_emit(ctx->state, WCR_EVENT_INFO, "[INFO] integration: shortcut %s created", path);
    return journal_append(ctx, INTEGRATION_SHORTCUT, path, NULL);
}

/* ── Services: systemd units (of the user, or of the system for root) ────── */

    #ifdef __APPLE__

int backend_service(const struct integration_ctx_s *ctx, const char *name, const char *command,
                    const char *description)
{
    (void)command;
    (void)description;
    wcr_emit(ctx->state, WCR_EVENT_WARNING, "[WARNING] integration: services are not supported on macOS, '%s' skipped", name);
    return 0;
}

static int revert_service(const char *name, const char *path)
{
    (void)name;
    (void)path;
    return 0;
}

    #else

static int systemctl(const char *action, const char *option, const char *unit)
{
    const char *argv[6];
    size_t n = 0;

    argv[n++] = "systemctl";
    if (geteuid() != 0)
        argv[n++] = "--user";
    argv[n++] = action;
    if (option)
        argv[n++] = option;
    if (unit)
        argv[n++] = unit;
    argv[n] = NULL;
    return run_process_quiet(argv);
}

static int unit_path(char *out, size_t size, const char *unit)
{
    char dir[PATH_BUFFER_SIZE];

    if (geteuid() == 0)
        return join_path(out, size, SYSTEM_UNITS_DIR, unit);
    if (home_path(dir, sizeof(dir), USER_UNITS_DIR) != 0 || mkdir_p(dir) != 0)
        return -1;
    return join_path(out, size, dir, unit);
}

static int write_unit(const char *path, const char *name, const char *command, const char *description)
{
    FILE *fp = fopen(path, "w");

    if (!fp)
        return -1;
    (void)fprintf(fp, "[Unit]\nDescription=%s\n\n[Service]\nExecStart=", *description ? description : name);
    for (; *command; command++) {
        if (*command == '%')
            (void)fputc('%', fp);       /* % introduces a specifier in units */
        (void)fputc(*command, fp);
    }
    (void)fprintf(fp, "\nRestart=on-failure\n\n[Install]\nWantedBy=%s\n",
                  geteuid() == 0 ? "multi-user.target" : "default.target");
    return close_written(fp);
}

int backend_service(const struct integration_ctx_s *ctx, const char *name, const char *command,
                    const char *description)
{
    char unit[PATH_BUFFER_SIZE];
    char path[PATH_BUFFER_SIZE];

    (void)snprintf(unit, sizeof(unit), "%s.service", name);
    if (unit_path(path, sizeof(path), unit) != 0)
        return -1;
    if (path_exists(path)) {
        wcr_emit(ctx->state, WCR_EVENT_ERROR, "[ERROR] integration: a service named '%s' already exists (%s)", name, path);
        errno = 0;
        return -1;
    }
    if (write_unit(path, name, command, description) != 0
        || journal_append(ctx, INTEGRATION_SERVICE, name, path, NULL) != 0)
        return -1;
    (void)systemctl("daemon-reload", NULL, NULL);
    if (systemctl("enable", "--now", unit) != 0)
        wcr_emit(ctx->state, WCR_EVENT_WARNING, "[WARNING] integration: service '%s' written to %s but systemd could not start it", name, path);
    else
        wcr_emit(ctx->state, WCR_EVENT_INFO, "[INFO] integration: service '%s' started", name);
    return 0;
}

static int revert_service(const char *name, const char *path)
{
    char unit[PATH_BUFFER_SIZE];
    int rc;

    (void)snprintf(unit, sizeof(unit), "%s.service", name);
    (void)systemctl("disable", "--now", unit);
    rc = (unlink(path) == 0 || errno == ENOENT) ? 0 : -1;
    (void)systemctl("daemon-reload", NULL, NULL);
    return rc;
}

    #endif /* __APPLE__ */

/* ── Versioned commands: <bin>/<program>-<version> -> versioned prefix ───── */

struct launchers_s {
    const struct integration_ctx_s *ctx;
    const char *bin_dir;
};

static int make_launcher(const char *target_dir, const char *program, void *data)
{
    const struct launchers_s *launchers = data;
    const struct integration_ctx_s *ctx = launchers->ctx;
    char target[PATH_BUFFER_SIZE];
    char name[PATH_BUFFER_SIZE];
    char link[PATH_BUFFER_SIZE];
    struct stat st;

    if (join_path(target, sizeof(target), target_dir, program) != 0)
        return -1;
    if (stat(target, &st) != 0 || !S_ISREG(st.st_mode) || access(target, X_OK) != 0)
        return 0;
    (void)snprintf(name, sizeof(name), "%s-%s", program, ctx->version);
    if (join_path(link, sizeof(link), launchers->bin_dir, name) != 0)
        return -1;
    if (symlink(target, link) != 0) {
        wcr_emit(ctx->state, WCR_EVENT_WARNING, "[WARNING] integration: cannot create the command %s: %s", link, strerror(errno));
        return 0;
    }
    wcr_emit(ctx->state, WCR_EVENT_INFO, "[INFO] integration: command %s-%s available", program, ctx->version);
    return journal_append(ctx, INTEGRATION_LAUNCHER, link, NULL);
}

int backend_launchers(const struct integration_ctx_s *ctx, const char *bin_dir, const char *target_dir)
{
    struct launchers_s launchers = {ctx, bin_dir};

    return path_exists(target_dir) ? visit_dir(target_dir, make_launcher, &launchers) : 0;
}

/* ── Revert ──────────────────────────────────────────────────────────────── */

int backend_revert(const struct integration_ctx_s *ctx, char *const fields[], size_t count)
{
    const char *kind = fields[0];

    if (strcmp(kind, INTEGRATION_ENV) == 0 || strcmp(kind, INTEGRATION_PATH) == 0)
        return revert_env(ctx);
    if (strcmp(kind, INTEGRATION_SERVICE) == 0 && count >= 3)
        return revert_service(fields[1], fields[2]);
    if (strcmp(kind, INTEGRATION_SHORTCUT) == 0 || strcmp(kind, INTEGRATION_LAUNCHER) == 0)
        return (unlink(fields[1]) == 0 || errno == ENOENT) ? 0 : -1;
    return 0;
}

void backend_notify(void)
{
    /* shells read the variables when they start */
}

#else
typedef int integration_posix_unused;   /* an empty translation unit is not valid C */
#endif
