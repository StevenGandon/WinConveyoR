#ifndef SYNC_PACKAGE_LIST_H_
    #define SYNC_PACKAGE_LIST_H_

    #include "libwconr.h"

    /* sync_package_list, for a caller that already began an operation */
    int sync_list_locked(const wcr_state *state, protocol_type proto, const char *source_uri);

#endif /* !SYNC_PACKAGE_LIST_H_ */
