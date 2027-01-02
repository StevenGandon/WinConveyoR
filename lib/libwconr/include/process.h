#ifndef PROCESS_H_
    #define PROCESS_H_

    /*
     * Runs a program with an argument vector (NULL terminated, argv[0] is looked
     * up in PATH) and waits for it. No shell is involved: arguments are never
     * interpreted. Returns 0 if the program exited with status 0, -1 otherwise.
     */
    int run_process(const char *const argv[]);

    /* same, output discarded (probing optional tools such as systemctl) */
    int run_process_quiet(const char *const argv[]);

#endif /* !PROCESS_H_ */
