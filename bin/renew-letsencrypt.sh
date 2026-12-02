#!/bin/bash

source /opt/.global-utils.sh


exitOnFreeServerUpdating

if [[ -z $freeServerName ]]; then
    echoS "freeServerName is empty. Stop renewing Let's Encrypt Cert." "stderr"
    exit 1
fi


if [[ ! -s $letsEncryptCertPath ]]; then
    echoS "[Let's Encrypt] $letsEncryptCertPath is not a file" "stderr"
    exit 1
fi

if [[ ! -s $letsEncryptKeyPath ]]; then
    echoS "[Let's Encrypt] $letsEncryptKeyPath is not a file" "stderr"
    exit 1
fi


echoS "Start to Renew Let's Encrypt Cert."

# The HTTP server already serves this directory. Standalone validation would
# compete with it (and its watchdog) for port 80. Explicitly override legacy
# certificates' saved standalone authenticator on every scheduled invocation.
webroot="${miscDir}/redirect"
if [[ ! -d "$webroot" ]]; then
    echoS "[Let's Encrypt] Webroot $webroot does not exist" "stderr"
    exit 1
fi

# exec preserves Certbot's exit status and stderr for cron/systemd. A deploy
# hook runs only when a certificate changes, never on a no-op or failed renewal.
exec certbot renew --agree-tos -n \
    --cert-name "$freeServerName" \
    --webroot --webroot-path "$webroot" \
    --deploy-hook "/bin/bash \"${binDir}/deploy-letsencrypt.sh\"" "$@"
