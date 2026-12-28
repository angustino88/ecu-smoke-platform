#!/bin/sh
# With a certificate in CERTS_PATH, the server only speaks HTTPS.
set -e
if [ -f /etc/nginx/certs/server.crt ]; then kind=https; else kind=http; fi
cp "/etc/nginx/$kind.conf" /etc/nginx/conf.d/default.conf
echo "Web server with $kind"
