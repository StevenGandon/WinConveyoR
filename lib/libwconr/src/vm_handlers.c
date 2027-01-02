#include <errno.h>
#include <stdio.h>

#ifdef _WIN32
    #include <windows.h>
#else
    #include <pwd.h>
    #include <sys/stat.h>
#endif

/** @brief Highest valid permission bits (setuid/setgid/sticky + rwxrwxrwx). */
#define VM_MODE_MAX 07777
/** @brief Permission bits kept when a file is copied. */
#define VM_MODE_PERMISSIONS 0777
/** @brief Numeric base of a textual mode ("0755"). */
#define VM_MODE_BASE 8
/** @brief Windows: owner write bit, cleared means read-only. */
#define VM_MODE_OWNER_W 0200

#include "vm_internal.h"
#include "file_utils.h"
#include "process.h"

/* ── Copies ──────────────────────────────────────────────────────────────── */

#ifdef _WIN32

int vm_copy_file(const char *from, const char *to)
{
    return (CopyFileA(from, to, FALSE) ? 0 : -1);
}

#else

static int vm_copy_content(int fd_from, int fd_to)
{
    unsigned char buf[VM_BUF_SIZE];
    ssize_t nread;
    ssize_t nwritten;
    ssize_t w;

    while ((nread = read(fd_from, buf, sizeof(buf))) > 0) {
        nwritten = 0;
        while (nwritten < nread) {
            w = write(fd_to, buf + nwritten, (size_t)(nread - nwritten));
            if (w < 0)
                return (-1);
            nwritten += w;
        }
    }
    return (nread < 0 ? -1 : 0);
}

/* the permissions follow the file: a program stays executable */
int vm_copy_file(const char *from, const char *to)
{
    struct stat st;
    int fd_from = open(from, O_RDONLY);
    int fd_to;
    int rc;

    if (fd_from < 0)
        return (-1);
    if (fstat(fd_from, &st) != 0 || (unlink(to) != 0 && errno != ENOENT)) {   /* a running program can be replaced, not rewritten */
        (void)close(fd_from);
        return (-1);
    }
    fd_to = open(to, O_WRONLY | O_CREAT | O_EXCL, st.st_mode & VM_MODE_PERMISSIONS);
    if (fd_to < 0) {
        (void)close(fd_from);
        return (-1);
    }
    rc = vm_copy_content(fd_from, fd_to);
    (void)close(fd_from);
    if (close(fd_to) != 0)
        rc = -1;
    return (rc);
}

static int vm_copy_link(const char *from, const char *to)
{
    char target[VM_BUF_SIZE];
    ssize_t len = readlink(from, target, sizeof(target) - 1);

    if (len < 0)
        return (-1);
    target[len] = '\0';
    if (unlink(to) != 0 && errno != ENOENT)
        return (-1);
    return symlink(target, to);
}

#endif /* _WIN32 */

static int vm_copy_tree(const char *from, const char *to);

static int vm_copy_child(const char *dir, const char *name, void *data)
{
    char src_child[VM_BUF_SIZE];
    char dst_child[VM_BUF_SIZE];

    if (join_path(src_child, sizeof(src_child), dir, name) != 0
        || join_path(dst_child, sizeof(dst_child), (const char *)data, name) != 0)
        return (-1);
    return vm_copy_tree(src_child, dst_child);
}

static int vm_copy_tree(const char *from, const char *to)
{
#ifdef _WIN32
    DWORD attrs = GetFileAttributesA(from);

    if (attrs == INVALID_FILE_ATTRIBUTES)
        return (-1);
    if (!(attrs & FILE_ATTRIBUTE_DIRECTORY))
        return vm_copy_file(from, to);
#else
    struct stat st;

    if (lstat(from, &st) != 0)
        return (-1);
    if (S_ISLNK(st.st_mode))
        return vm_copy_link(from, to);
    if (!S_ISDIR(st.st_mode))
        return vm_copy_file(from, to);
#endif
    if (mkdir_p(to) != 0)
        return (-1);
    return visit_dir(from, vm_copy_child, (void *)to);
}

static int vm_handle_noop(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    (void)vm;
    (void)args;
    (void)count;
    return (0);
}

static int vm_handle_mkdir(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    (void)vm;
    (void)count;
    return mkdir_p(args[0].v.str.data[0]);
}

static int vm_handle_copy(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    (void)vm;
    (void)count;
    return vm_copy_file(args[0].v.str.data[0], args[1].v.str.data[0]);
}

static int vm_handle_run(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    uint32_t argc = args[1].count;
    const char **argv = (const char **)malloc(sizeof(*argv) * ((size_t)argc + 2));
    uint32_t i;
    int rc;

    (void)vm;
    (void)count;
    if (!argv)
        return (-1);
    argv[0] = args[0].v.str.data[0];
    for (i = 0; i < argc; i++)
        argv[i + 1] = args[1].v.str.data[i];
    argv[argc + 1] = NULL;
    rc = run_process(argv);
    (void)free(argv);
    return (rc);
}

static int vm_set_mode(const char *path, unsigned long mode)
{
#ifdef _WIN32
    DWORD attrs = GetFileAttributesA(path);

    if (attrs == INVALID_FILE_ATTRIBUTES)
        return (-1);
    if (mode & VM_MODE_OWNER_W)
        attrs &= ~(DWORD)FILE_ATTRIBUTE_READONLY;
    else
        attrs |= FILE_ATTRIBUTE_READONLY;
    return (SetFileAttributesA(path, attrs) ? 0 : -1);
#else
    return chmod(path, (mode_t)mode);
#endif
}

static int vm_handle_chmod(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    (void)vm;
    (void)count;
    return vm_set_mode(args[0].v.str.data[0], args[1].v.u16[0]);
}

static int vm_handle_chmod_str(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    const char *text = args[1].v.str.data[0];
    char *end = NULL;
    unsigned long mode;

    (void)vm;
    (void)count;
    mode = strtoul(text, &end, VM_MODE_BASE);
    if (end == text || *end != '\0' || mode > VM_MODE_MAX)
        return (-1);
    return vm_set_mode(args[0].v.str.data[0], mode);
}

static int vm_handle_chown(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    (void)vm;
    (void)count;
#ifdef _WIN32
    /* files belong to the user who installs them; ACLs are not translated */
    (void)args;
    return (0);
#else
    struct passwd *pw = getpwnam(args[1].v.str.data[0]);

    if (!pw)
        return (-1);
    return chown(args[0].v.str.data[0], pw->pw_uid, pw->pw_gid);
#endif
}

/* an uninstall must go on when the user already deleted something by hand */
static int vm_handle_remove(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    const char *path = args[0].v.str.data[0];

    (void)vm;
    (void)count;
#ifdef _WIN32
    if (DeleteFileA(path))
        return (0);
    return (GetLastError() == ERROR_FILE_NOT_FOUND || GetLastError() == ERROR_PATH_NOT_FOUND) ? 0 : -1;
#else
    return (unlink(path) == 0 || errno == ENOENT) ? 0 : -1;
#endif
}

/* a dangling link exists: path_exists() would follow it */
static int vm_is_missing(const char *path)
{
#ifdef _WIN32
    return GetFileAttributesA(path) == INVALID_FILE_ATTRIBUTES;
#else
    struct stat st;

    return lstat(path, &st) != 0 && errno == ENOENT;
#endif
}

static int vm_handle_remove_tree(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    const char *path = args[0].v.str.data[0];

    (void)vm;
    (void)count;
    return vm_is_missing(path) ? 0 : remove_tree(path);
}

static int vm_handle_copy_tree(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    (void)vm;
    (void)count;
    return vm_copy_tree(args[0].v.str.data[0], args[1].v.str.data[0]);
}

static int vm_handle_rmdir(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    const char *path = args[0].v.str.data[0];

    (void)vm;
    (void)count;
    if (vm_is_missing(path))
        return (0);
#ifdef _WIN32
    return (RemoveDirectoryA(path) ? 0 : -1);
#else
    return rmdir(path);
#endif
}

static int vm_handle_move(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    (void)vm;
    (void)count;
#ifdef _WIN32
    return (MoveFileA(args[0].v.str.data[0], args[1].v.str.data[0]) ? 0 : -1);
#else
    return rename(args[0].v.str.data[0], args[1].v.str.data[0]);
#endif
}

/* ── Integration with the system: see integration.h ──────────────────────── */

static int vm_handle_env(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    (void)count;
    if (!vm->integration)
        return (-1);
    return integration_env(vm->integration, args[0].v.str.data[0], args[1].v.str.data[0]);
}

static int vm_handle_path_add(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    (void)count;
    if (!vm->integration)
        return (-1);
    return integration_path_add(vm->integration, args[0].v.str.data[0]);
}

static int vm_handle_registry(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    (void)count;
    if (!vm->integration)
        return (-1);
    return integration_registry(vm->integration, args[0].v.str.data[0], args[1].v.str.data[0],
                                args[2].v.str.data[0], args[3].v.str.data[0]);
}

static int vm_handle_shortcut(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    struct shortcut_s shortcut = {
        .name = args[0].v.str.data[0],
        .target = args[1].v.str.data[0],
        .args = args[2].v.str.data[0],
        .icon = args[3].v.str.data[0],
        .location = args[4].v.str.data[0],
    };

    (void)count;
    if (!vm->integration)
        return (-1);
    return integration_shortcut(vm->integration, &shortcut);
}

static int vm_handle_service(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    (void)count;
    if (!vm->integration)
        return (-1);
    return integration_service(vm->integration, args[0].v.str.data[0], args[1].v.str.data[0],
                               args[2].v.str.data[0]);
}

static int vm_handle_watch(struct _wizard_vm_s *vm, struct vm_arg_value *args, uint32_t count)
{
    (void)count;
    if (!vm->integration)
        return (-1);
    return integration_watch(vm->integration, args[0].v.str.data[0], args[1].v.str.data[0]);
}

static const struct vm_handler_version *vm_get_versions(void)
{
    static const struct vm_handler_entry table_v0[] = {
        {"noop", vm_handle_noop},
        {"mkdir", vm_handle_mkdir},
        {"copy", vm_handle_copy},
        {"run", vm_handle_run},
        {"chmod", vm_handle_chmod},
        {"remove", vm_handle_remove},
        {"remove_tree", vm_handle_remove_tree},
        {"copy_tree", vm_handle_copy_tree},
        {"rmdir", vm_handle_rmdir},
        {"move", vm_handle_move},
        {"move_tree", vm_handle_move},
        {"chown", vm_handle_chown},
        {"chmod_str", vm_handle_chmod_str},
        {"env", vm_handle_env},
        {"path_add", vm_handle_path_add},
        {"registry", vm_handle_registry},
        {"shortcut", vm_handle_shortcut},
        {"service", vm_handle_service},
        {"watch", vm_handle_watch},
        {NULL, NULL}};
    static const struct vm_handler_version versions[] = {
        {0, table_v0},
        {0, NULL}};
    return (versions);
}

vm_handler_t vm_find_handler(uint16_t version, const char *name)
{
    const struct vm_handler_version *versions = vm_get_versions();
    const struct vm_handler_entry *table = NULL;
    size_t i;

    for (i = 0; versions[i].table != NULL; i++) {
        if (versions[i].version <= version)
            table = versions[i].table;
    }

    if (!table)
        return (NULL);

    for (i = 0; table[i].name != NULL; i++) {
        if (strcmp(table[i].name, name) == 0)
            return (table[i].handler);
    }

    return (NULL);
}
