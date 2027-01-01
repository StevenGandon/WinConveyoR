#include "operation.h"
#include "file_utils.h"
#include "wcr_event_internal.h"

#include <signal.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
    #include <windows.h>
#else
    #include <errno.h>
    #include <fcntl.h>
    #include <sys/file.h>
    #include <time.h>
    #include <unistd.h>
#endif

#define MS_PER_SEC 1000
#define NS_PER_MS  1000000L

/* set from a signal handler, or from another thread */
static volatile sig_atomic_t g_cancelled = 0;

void wcr_cancel(void)
{
    g_cancelled = 1;
}

int wcr_is_cancelled(void)
{
    return g_cancelled != 0;
}

#ifdef _WIN32

struct operation_s {
    HANDLE file;
};

static int open_lock(struct operation_s *operation, const char *path)
{
    operation->file = CreateFileA(path, GENERIC_READ | GENERIC_WRITE,
                                  FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                                  NULL, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    return operation->file == INVALID_HANDLE_VALUE ? -1 : 0;
}

/* 0 locked, 1 used by another operation, -1 error */
static int try_lock(const struct operation_s *operation)
{
    OVERLAPPED range;

    memset(&range, 0, sizeof(range));
    if (LockFileEx(operation->file, LOCKFILE_EXCLUSIVE_LOCK | LOCKFILE_FAIL_IMMEDIATELY, 0, 1, 0, &range))
        return 0;
    return GetLastError() == ERROR_LOCK_VIOLATION ? 1 : -1;
}

static void close_lock(struct operation_s *operation)
{
    (void)CloseHandle(operation->file);
}

static void wait_ms(long duration)
{
    Sleep((DWORD)duration);
}

#else

struct operation_s {
    int file;
};

static int open_lock(struct operation_s *operation, const char *path)
{
    /* not inherited: a program started by a package must not keep the lock */
    operation->file = open(path, O_RDWR | O_CREAT | O_CLOEXEC, 0600);
    return operation->file < 0 ? -1 : 0;
}

/* 0 locked, 1 used by another operation, -1 error */
static int try_lock(const struct operation_s *operation)
{
    if (flock(operation->file, LOCK_EX | LOCK_NB) == 0)
        return 0;
    return (errno == EWOULDBLOCK || errno == EINTR) ? 1 : -1;
}

static void close_lock(struct operation_s *operation)
{
    (void)close(operation->file);
}

static void wait_ms(long duration)
{
    struct timespec delay = {duration / MS_PER_SEC, (duration % MS_PER_SEC) * NS_PER_MS};

    (void)nanosleep(&delay, NULL);
}

#endif

static int wait_lock(const wcr_state *state, const struct operation_s *operation)
{
    long waited = 0;
    int rc = try_lock(operation);

    if (rc == 1)
        wcr_emit(state, WCR_EVENT_WARNING, "[WARNING] another WinConveyoR operation is running, waiting for its end");
    while (rc == 1 && !wcr_is_cancelled() && waited < (long)OPERATION_LOCK_TIMEOUT_SEC * MS_PER_SEC) {
        wait_ms(OPERATION_POLL_MS);
        waited += OPERATION_POLL_MS;
        /* lets the caller handle its signals */
        wcr_emit_progress(state, 0, 0, "%s", "waiting");
        rc = try_lock(operation);
    }
    return rc;
}

struct operation_s *operation_begin(const wcr_state *state)
{
    struct operation_s *operation;
    char *path;
    int rc;

    if (wcr_is_cancelled())
        return NULL;
    path = get_cache_path(state, OPERATION_LOCK_FILE);
    operation = (struct operation_s *)calloc(1, sizeof(*operation));
    if (!path || !operation || open_lock(operation, path) != 0) {
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] cannot write in %s", state->cache_path);
        free(path);
        free(operation);
        return NULL;
    }
    free(path);

    rc = wait_lock(state, operation);
    if (rc == 0 && !wcr_is_cancelled())
        return operation;
    if (!wcr_is_cancelled())
        wcr_emit(state, WCR_EVENT_ERROR, "[ERROR] another WinConveyoR operation is still running, try again later");
    operation_end(operation);
    return NULL;
}

void operation_end(struct operation_s *operation)
{
    if (!operation)
        return;
    close_lock(operation);      /* releases the lock */
    free(operation);
}
