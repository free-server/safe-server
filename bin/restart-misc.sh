#!/bin/bash

source /opt/.global-utils.sh

exitOnFreeServerUpdating

if [[ "${1:-}" != "--https-only" ]]; then
    killProcessesByPattern SimpleHTTPServer
    killProcessesByPattern 'http[.]server'
fi
killProcessesByPattern http-server.py

sleep 3

if [[ "${1:-}" != "--https-only" ]]; then
    cd "${miscDir}/redirect/" || exit 1
    python3 -m http.server "${miscWebsitePortHttp}" >> /dev/null 2>&1 &
fi

cd "${miscDir}" || exit 1
python3 http-server.py "${freeServerName}" "${miscWebsitePortHttps}" "${letsEncryptKeyPath}" "${letsEncryptCertPath}" >> /dev/null 2>&1 &
