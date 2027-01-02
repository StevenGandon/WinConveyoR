#include "net_compat.h"

#include <stdio.h>
#include <string.h>

#ifdef _WIN32

int net_init(void)
{
    WSADATA data;

    return WSAStartup(MAKEWORD(2, 2), &data) == 0 ? 0 : -1;
}

void net_cleanup(void)
{
    (void)WSACleanup();
}

void net_close(wcr_socket sock)
{
    (void)closesocket(sock);
}

int net_last_error(void)
{
    return WSAGetLastError();
}

void net_set_error(int code)
{
    WSASetLastError(code);
}

int net_in_progress(int code)
{
    return code == WSAEWOULDBLOCK || code == WSAEINPROGRESS;
}

int net_set_blocking(wcr_socket sock, int blocking)
{
    u_long non_blocking = blocking ? 0 : 1;

    return ioctlsocket(sock, (long)FIONBIO, &non_blocking) == 0 ? 0 : -1;
}

int net_set_timeouts(wcr_socket sock, int seconds)
{
    DWORD ms = (DWORD)seconds * 1000;

    if (setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, (const char *)&ms, sizeof(ms)) != 0)
        return -1;
    return setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, (const char *)&ms, sizeof(ms)) == 0 ? 0 : -1;
}

const char *net_error_text(int code, char *buf, size_t size)
{
    DWORD len = FormatMessageA(FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS,
                               NULL, (DWORD)code, 0, buf, (DWORD)size, NULL);

    if (len == 0)
        (void)snprintf(buf, size, "error %d", code);
    buf[strcspn(buf, "\r\n")] = '\0';
    return buf;
}

#else

    #include <fcntl.h>
    #include <sys/time.h>
    #include <unistd.h>

int net_init(void)
{
    return 0;
}

void net_cleanup(void)
{
}

void net_close(wcr_socket sock)
{
    (void)close(sock);
}

int net_last_error(void)
{
    return errno;
}

void net_set_error(int code)
{
    errno = code;
}

int net_in_progress(int code)
{
    return code == EINPROGRESS;
}

int net_set_blocking(wcr_socket sock, int blocking)
{
    int flags = fcntl(sock, F_GETFL, 0);

    if (flags < 0)
        return -1;
    flags = blocking ? (flags & ~O_NONBLOCK) : (flags | O_NONBLOCK);
    return fcntl(sock, F_SETFL, flags) < 0 ? -1 : 0;
}

int net_set_timeouts(wcr_socket sock, int seconds)
{
    struct timeval tv = {.tv_sec = seconds, .tv_usec = 0};

    if (setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv)) < 0)
        return -1;
    return setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv)) < 0 ? -1 : 0;
}

const char *net_error_text(int code, char *buf, size_t size)
{
    (void)snprintf(buf, size, "%s", strerror(code));
    return buf;
}

#endif
