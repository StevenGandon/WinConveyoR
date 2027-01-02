#ifndef NET_COMPAT_H_
    #define NET_COMPAT_H_

    /* the few socket differences between Winsock and POSIX used by wcr_client.c */

    #ifdef _WIN32
        #include <winsock2.h>
        #include <ws2tcpip.h>

        typedef SOCKET wcr_socket;
        typedef int wcr_socklen;

        #define WCR_INVALID_SOCKET  INVALID_SOCKET
        #define NET_EINTR           WSAEINTR
        #define NET_ETIMEDOUT       WSAETIMEDOUT
        #define NET_SEND_FLAGS      0
    #else
        #include <netdb.h>
        #include <arpa/inet.h>
        #include <netinet/in.h>
        #include <sys/select.h>
        #include <sys/socket.h>
        #include <errno.h>

        typedef int wcr_socket;
        typedef socklen_t wcr_socklen;

        #define WCR_INVALID_SOCKET  (-1)
        #define NET_EINTR           EINTR
        #define NET_ETIMEDOUT       ETIMEDOUT
        #ifdef MSG_NOSIGNAL
            #define NET_SEND_FLAGS  MSG_NOSIGNAL    /* peer gone = error, not SIGPIPE */
        #else
            #define NET_SEND_FLAGS  0
        #endif
    #endif

    int net_init(void);                                 /* paired with net_cleanup */
    void net_cleanup(void);
    void net_close(wcr_socket sock);
    int net_last_error(void);
    void net_set_error(int code);
    int net_in_progress(int code);                      /* non-blocking connect pending */
    int net_set_blocking(wcr_socket sock, int blocking);
    int net_set_timeouts(wcr_socket sock, int seconds); /* send + receive */
    const char *net_error_text(int code, char *buf, size_t size);

#endif /* !NET_COMPAT_H_ */
