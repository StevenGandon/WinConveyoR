#!/usr/bin/python3

from sys import argv, exit, stdout

from src import *


def main():
    style = Style.detect(stdout)

    if (len(argv) <= 1):
        print(style.warning("warning: no password specified, using 'None' as key password."))
    if (len(argv) > 2):
        print(style.error("too many arguments, usage: wcrgenkey [password]"))
        return (1)

    private_key = PrivateSecurityKey.generate()
    public_key = PublicSecurityKey.generate(private_key)

    private_key.write("private.pem", argv[1] if len(argv) > 1 else None)
    public_key.write("public.pem")

    print(style.ok("private.pem (keep it on the server)"))
    print(style.ok("public.pem (give it to the clients)"))
    return (0)

if (__name__ == "__main__"):
    exit(main())
