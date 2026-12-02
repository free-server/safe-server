# Certificate renewal

Scheduled renewal uses the existing HTTP server's `misc/redirect` webroot.
The renewal wrapper explicitly selects webroot authentication, including for
older certificates whose saved configuration still says `standalone`. It no
longer stops proxy services or competes with the website watchdog for port 80.
Initial certificate issuance in the installer still uses standalone mode.

The domain's public TCP port 80 must serve
`misc/redirect/.well-known/acme-challenge/`. With the default website settings
this is the Python HTTP server. If `miscWebsitePortHttp` is changed (for example,
to 8080), configure the server listening on public port 80 to serve or proxy this
path to that webroot. An arbitrary listener on port 80 is not sufficient.

## Apply to an existing installation

After deploying these source files to the configured `binDir`, run:

```sh
sudo /bin/bash /opt/free-server/git-repo/free-server/bin/renew-letsencrypt.sh --dry-run
sudo /bin/bash /opt/free-server/git-repo/free-server/bin/cron-renew-letsencrypt.sh
```

The dry run uses the Let's Encrypt staging service and does not replace the
production certificate or run the deploy hook. Fix any validation errors before
installing the schedule. No forced production renewal is needed to migrate:
the scheduled wrapper overrides the authenticator on every attempt.

On systemd hosts, the scheduler setup installs
`/etc/systemd/system/certbot.service.d/free-server.conf`, reloads systemd, enables
`certbot.timer`, and replaces the old weekly cron entry with a comment. The
package's `/etc/cron.d/certbot` already skips execution on systemd hosts.

On non-systemd hosts, `/etc/cron.d/renew_letsencrypt` runs the wrapper twice a day
at 00:18 and 12:18 in the server's timezone. The package cron file is backed up
as `certbot.disabled` and replaced with a comment to avoid duplicate renewal.
This setup targets the apt-installed Certbot used by this project's installer.

Certbot errors and its exit status reach cron/systemd directly. The deploy hook
restarts nghttpx/squid and the Python HTTPS server only after successful renewal;
the HTTP challenge server keeps running. These restarts can briefly interrupt
proxy/HTTPS connections. No-op renewals, failures, and dry runs do not restart
services. Additional certificate consumers need their own deploy action.
Certbot logs hook errors but may still exit successfully after issuance, so
check `/var/log/letsencrypt/letsencrypt.log` for deployment failures as well.

```sh
sudo systemctl cat certbot.service
sudo systemctl list-timers certbot.timer
sudo journalctl -u certbot.service --since '2 days ago'
```

## Regression checks

```sh
python3 -m unittest discover -s tests -v
```

Tests use temporary fixtures and mocked service/Certbot commands. They do not
modify `/etc`, contact Let's Encrypt, or restart running services. A successful
staging dry run on the deployment host is still required to verify public DNS,
firewall rules, and HTTP challenge routing.
