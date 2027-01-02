FROM httpd:2.4-alpine

COPY httpd.conf /usr/local/apache2/conf/httpd.conf
COPY start.sh /usr/local/bin/start.sh

# the lists, with the access key when the source is private
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s \
    CMD wget -q -O /dev/null --header "Authorization: Basic $(printf 'wcr:%s' "$WCR_ACCESS" | base64 | tr -d '\n')" \
        http://127.0.0.1/checksum.hsh || exit 1

EXPOSE 80

CMD ["sh", "/usr/local/bin/start.sh"]
