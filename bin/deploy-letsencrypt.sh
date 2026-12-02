#!/bin/bash

source /opt/.global-utils.sh

exitOnFreeServerUpdating

# Certbot may retain this hook in the lineage's renewal configuration. Ignore
# invocations for other certificates, including accidental manual invocation.
if [[ -z "${RENEWED_LINEAGE:-}" || "$RENEWED_LINEAGE" != "$letsEncryptCertFolder" ]]; then
    exit 0
fi

status=0
if [[ -f "$SPDYConfig" ]]; then
    "${binDir}/restart-spdy-nghttpx-squid.sh" || status=1
fi

# Keep HTTP challenge serving available; only HTTPS needs the new certificate.
"${binDir}/restart-misc.sh" --https-only || status=1

exit "$status"
