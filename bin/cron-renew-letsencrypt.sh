#!/bin/bash

source /opt/.global-utils.sh
set -e

if [[ -d /run/systemd/system ]]; then
    # The package timer otherwise invokes bare `certbot renew`, bypassing the
    # webroot override and deploy hook in our renewal wrapper.
    install -d /etc/systemd/system/certbot.service.d
    cat > /etc/systemd/system/certbot.service.d/free-server.conf <<EOF
[Service]
Environment=HOME=/root
ExecStart=
ExecStart=/bin/bash "${binDir}/renew-letsencrypt.sh"
EOF
    systemctl daemon-reload
    systemctl enable --now certbot.timer
    # Replace the old weekly job only after the timer is successfully enabled.
    echo '# Renewal is managed by certbot.timer and free-server.conf.' > /etc/cron.d/renew_letsencrypt
else
    # On non-systemd hosts the package cron entry would bypass our wrapper.
    # Preserve it for rollback; .disabled files are ignored by cron.
    if [[ -f /etc/cron.d/certbot && ! -f /etc/cron.d/certbot.disabled ]]; then
        cp -p /etc/cron.d/certbot /etc/cron.d/certbot.disabled
    fi
    echo '# Renewal is managed by /etc/cron.d/renew_letsencrypt.' > /etc/cron.d/certbot
    cat > /etc/cron.d/renew_letsencrypt <<EOF
SHELL=/bin/sh
PATH=/usr/local/sbin:/usr/local/bin:/sbin:/bin:/usr/sbin:/usr/bin
18 0,12 * * * root /bin/bash "${binDir}/renew-letsencrypt.sh"
EOF
fi
