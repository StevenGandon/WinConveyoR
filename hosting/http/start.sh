#!/bin/sh
# Asks for the access key of the source (WCR_ACCESS, the one of the WCR protocol) when there is one.
set -eu

if [ -n "${WCR_ACCESS:-}" ]; then
    printf '%s\n' "$WCR_ACCESS" | htpasswd -niB wcr > /usr/local/apache2/conf/users
    chown root:www-data /usr/local/apache2/conf/users
    chmod 640 /usr/local/apache2/conf/users
    set -- -D PRIVATE_SOURCE
fi
# the other secrets of server.env are not for this server
unset WCR_ACCESS WCR_PASSWORD WCR_RSA_PASS
exec httpd-foreground "$@"
