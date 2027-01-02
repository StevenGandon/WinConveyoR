#include "process.h"

#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
    #include <windows.h>

/* worst case: every character escaped, plus quotes, space and terminator */
    #define QUOTED_MAX(len) ((len) * 2 + 4)

/* appends one argument quoted the way CommandLineToArgvW / the MSVC runtime parse it */
static char *append_quoted(char *out, const char *arg)
{
    size_t slashes = 0;
    const char *p;

    *out++ = '"';
    for (p = arg;; p++) {
        if (*p == '\\') {
            slashes++;
            continue;
        }
        if (*p == '\0' || *p == '"')
            slashes *= 2;           /* backslashes before a quote are escaped */
        while (slashes > 0) {
            *out++ = '\\';
            slashes--;
        }
        if (*p == '\0')
            break;
        if (*p == '"')
            *out++ = '\\';
        *out++ = *p;
    }
    *out++ = '"';
    return out;
}

static char *build_command_line(const char *const argv[])
{
    size_t size = 1;
    size_t i;
    char *line;
    char *out;

    for (i = 0; argv[i]; i++)
        size += QUOTED_MAX(strlen(argv[i]));
    line = (char *)malloc(size);
    if (!line)
        return NULL;
    out = line;
    for (i = 0; argv[i]; i++) {
        if (i > 0)
            *out++ = ' ';
        out = append_quoted(out, argv[i]);
    }
    *out = '\0';
    return line;
}

static int run(const char *const argv[], int quiet)
{
    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    DWORD exit_code = 1;
    char *line;
    BOOL ok;

    if (!argv || !argv[0])
        return -1;
    line = build_command_line(argv);
    if (!line)
        return -1;

    memset(&si, 0, sizeof(si));
    si.cb = sizeof(si);
    ok = CreateProcessA(NULL, line, NULL, NULL, FALSE, quiet ? CREATE_NO_WINDOW : 0,
                        NULL, NULL, &si, &pi);
    free(line);
    if (!ok)
        return -1;

    WaitForSingleObject(pi.hProcess, INFINITE);
    GetExitCodeProcess(pi.hProcess, &exit_code);
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    return exit_code == 0 ? 0 : -1;
}

#else
    #include <errno.h>
    #include <fcntl.h>
    #include <sys/wait.h>
    #include <unistd.h>

    #define EXEC_FAILED 127

static void silence_output(void)
{
    int fd = open("/dev/null", O_WRONLY);

    if (fd < 0)
        return;
    (void)dup2(fd, STDOUT_FILENO);
    (void)dup2(fd, STDERR_FILENO);
    (void)close(fd);
}

static int run(const char *const argv[], int quiet)
{
    pid_t pid;
    int status = 0;

    if (!argv || !argv[0])
        return -1;
    pid = fork();
    if (pid < 0)
        return -1;
    if (pid == 0) {
        if (quiet)
            silence_output();
        execvp(argv[0], (char *const *)argv);
        _exit(EXEC_FAILED);
    }
    while (waitpid(pid, &status, 0) < 0) {
        if (errno != EINTR)
            return -1;
    }
    errno = 0;
    return (WIFEXITED(status) && WEXITSTATUS(status) == 0) ? 0 : -1;
}

#endif

int run_process(const char *const argv[])
{
    return run(argv, 0);
}

int run_process_quiet(const char *const argv[])
{
    return run(argv, 1);
}
