#ifndef OPERATION_H_
    #define OPERATION_H_

    #include "libwconr.h"

    #define OPERATION_LOCK_FILE        ".lock"
    #define OPERATION_POLL_MS          200
    #define OPERATION_LOCK_TIMEOUT_SEC 600

    /*
     * Everything that changes the cache folder (install, uninstall, sync, clean) runs one at a
     * time, across threads and processes: the client, the interface and the daemon share it.
     * operation_begin waits for the running one and returns NULL if it lasts too long or if
     * wcr_cancel was called. It does not nest.
     */
    struct operation_s;

    struct operation_s *operation_begin(const wcr_state *state);
    void operation_end(struct operation_s *operation);

#endif /* !OPERATION_H_ */
