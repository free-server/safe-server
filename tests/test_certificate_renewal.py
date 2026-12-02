"""Run the renewal scripts with isolated filesystem and command fixtures."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import time
import unittest


REPO = Path(__file__).resolve().parents[1]


class RenewalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='renewal test ')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        (self.root / 'misc/redirect').mkdir(parents=True)
        self.lineage = self.root / 'live/example.test'
        self.lineage.mkdir(parents=True)
        for name in ('fullchain.pem', 'privkey.pem'):
            (self.lineage / name).write_text('fixture certificate\n')
        (self.root / 'SPDY.conf').write_text('fixture\n')
        self.events = self.root / 'events'
        self.env = dict(os.environ, FIXTURE=str(self.root),
                        PATH=str(self.bin) + ':/usr/bin:/bin')
        self.utils = self.root / 'utils.sh'
        self.utils.write_text('''
export binDir="$FIXTURE/bin"
export miscDir="$FIXTURE/misc"
export freeServerName=example.test
export letsEncryptCertFolder="$FIXTURE/live/example.test"
export letsEncryptCertPath="$letsEncryptCertFolder/fullchain.pem"
export letsEncryptKeyPath="$letsEncryptCertFolder/privkey.pem"
export SPDYConfig="$FIXTURE/SPDY.conf"
export miscWebsitePortHttp=80 miscWebsitePortHttps=443
exitOnFreeServerUpdating() { return 0; }
echoS() { echo "$*"; }
prepareLetEncryptEnv() { echo forbidden-stop >> "$FIXTURE/events"; }
afterLetEncryptEnv() { echo forbidden-restore >> "$FIXTURE/events"; }
killProcessesByPattern() { printf 'kill:%s\\n' "$1" >> "$FIXTURE/events"; }
''')
        self.write_command('certbot', '''#!/usr/bin/python3
import json, os, subprocess, sys
from pathlib import Path
root = Path(os.environ['FIXTURE'])
args = sys.argv[1:]
(root / 'certbot-args').write_text(json.dumps(args))
mode = os.environ.get('CERTBOT_MODE', 'noop')
if mode == 'fail':
    print('fixture validation failure', file=sys.stderr)
    sys.exit(7)
if mode == 'renew' and '--dry-run' not in args:
    env = dict(os.environ, RENEWED_LINEAGE=str(root / 'live/example.test'))
    subprocess.check_call(args[args.index('--deploy-hook') + 1], shell=True, env=env)
''')
        for name in ('restart-spdy-nghttpx-squid.sh', 'restart-misc.sh', 'systemctl', 'python3'):
            self.write_command(name, '''#!/usr/bin/python3
import os, sys
from pathlib import Path
name = Path(sys.argv[0]).name
with open(Path(os.environ['FIXTURE']) / 'events', 'a') as f:
    f.write(name + ':' + ' '.join(sys.argv[1:]) + '\\n')
if os.environ.get('FAIL_COMMAND') == name:
    sys.exit(9)
''')
        self.write_command('sleep', '#!/bin/sh\nexit 0\n')
        self.stage('bin/renew-letsencrypt.sh')
        self.stage('bin/deploy-letsencrypt.sh')

    def write_command(self, name, text):
        path = self.bin / name
        path.write_text(text)
        path.chmod(0o755)
        return path

    def stage(self, relative, scheduler=False):
        text = (REPO / relative).read_text()
        text = text.replace('source /opt/.global-utils.sh',
                            'source ' + shlex.quote(str(self.utils)))
        if scheduler:
            text = text.replace('/etc/', shlex.quote(str(self.root / 'etc') + '/'))
            text = text.replace('/run/systemd/system', shlex.quote(str(self.root / 'systemd')))
        return self.write_command(Path(relative).name, text)

    def run_script(self, name, *args, **env):
        return subprocess.run(['/bin/bash', str(self.bin / name)] + list(args),
                              env=dict(self.env, **env), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True,
                              timeout=10)

    def calls(self):
        return self.events.read_text().splitlines() if self.events.exists() else []

    def test_failed_renewal_preserves_status_and_stderr_without_stopping_services(self):
        result = self.run_script('renew-letsencrypt.sh', CERTBOT_MODE='fail')
        self.assertEqual(result.returncode, 7)
        self.assertIn('fixture validation failure', result.stderr)
        self.assertEqual(self.calls(), [])

    def test_noop_uses_webroot_and_does_not_restart_services(self):
        result = self.run_script('renew-letsencrypt.sh')
        self.assertEqual(result.returncode, 0, result.stderr)
        args = json.loads((self.root / 'certbot-args').read_text())
        self.assertIn('--webroot', args)
        self.assertEqual(args[args.index('--webroot-path') + 1],
                         str(self.root / 'misc/redirect'))
        self.assertEqual(args[args.index('--cert-name') + 1], 'example.test')
        # Certbot 0.31 validates the first whitespace-delimited word literally.
        self.assertEqual(args[args.index('--deploy-hook') + 1].split()[0], '/bin/bash')
        self.assertEqual(self.calls(), [])

    def test_success_deploys_certificate_even_without_matching_stdout(self):
        result = self.run_script('renew-letsencrypt.sh', CERTBOT_MODE='renew')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), ['restart-spdy-nghttpx-squid.sh:',
                                       'restart-misc.sh:--https-only'])

    def test_dry_run_is_forwarded_and_does_not_deploy(self):
        result = self.run_script('renew-letsencrypt.sh', '--dry-run', CERTBOT_MODE='renew')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--dry-run', json.loads((self.root / 'certbot-args').read_text()))
        self.assertEqual(self.calls(), [])

    def test_missing_webroot_fails_before_certbot(self):
        (self.root / 'misc/redirect').rmdir()
        result = self.run_script('renew-letsencrypt.sh')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / 'certbot-args').exists())

    def test_deploy_ignores_other_lineages_and_manual_invocation(self):
        for lineage in ('', '/etc/letsencrypt/live/other.example'):
            result = self.run_script('deploy-letsencrypt.sh', RENEWED_LINEAGE=lineage)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [])

    def test_deploy_attempts_https_even_if_proxy_restart_fails(self):
        result = self.run_script('deploy-letsencrypt.sh',
                                 RENEWED_LINEAGE=str(self.lineage),
                                 FAIL_COMMAND='restart-spdy-nghttpx-squid.sh')
        self.assertEqual(result.returncode, 1)
        self.assertIn('restart-misc.sh:--https-only', self.calls())

    def test_https_only_restart_keeps_http_challenge_server(self):
        self.stage('bin/restart-misc.sh')
        result = self.run_script('restart-misc.sh', '--https-only')
        self.assertEqual(result.returncode, 0, result.stderr)
        # The server is started in the background; wait for our mock to log.
        deadline = time.monotonic() + 2
        while not any(c.startswith('python3:') for c in self.calls()) and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual([c for c in self.calls() if c.startswith('kill:')],
                         ['kill:http-server.py'])
        self.assertTrue(any(c.startswith('python3:http-server.py ') for c in self.calls()))
        self.assertFalse(any('-m http.server' in c for c in self.calls()))

    def prepare_scheduler(self, systemd):
        (self.root / 'etc/cron.d').mkdir(parents=True)
        (self.root / 'etc/cron.d/certbot').write_text('package cron\n')
        (self.root / 'etc/cron.d/renew_letsencrypt').write_text('legacy cron\n')
        if systemd:
            (self.root / 'systemd').mkdir()
        self.stage('bin/cron-renew-letsencrypt.sh', scheduler=True)

    def test_systemd_uses_wrapper_and_removes_weekly_job(self):
        self.prepare_scheduler(systemd=True)
        result = self.run_script('cron-renew-letsencrypt.sh')
        self.assertEqual(result.returncode, 0, result.stderr)
        override = (self.root / 'etc/systemd/system/certbot.service.d/free-server.conf').read_text()
        self.assertIn('Environment=HOME=/root', override)
        self.assertIn('ExecStart=\nExecStart=/bin/bash "' + str(self.bin / 'renew-letsencrypt.sh') + '"', override)
        self.assertTrue((self.root / 'etc/cron.d/renew_letsencrypt').read_text().startswith('#'))
        self.assertEqual((self.root / 'etc/cron.d/certbot').read_text(), 'package cron\n')
        self.assertEqual(self.calls(), ['systemctl:daemon-reload',
                                       'systemctl:enable --now certbot.timer'])

    def test_timer_setup_failure_is_visible_and_keeps_legacy_job(self):
        self.prepare_scheduler(systemd=True)
        result = self.run_script('cron-renew-letsencrypt.sh', FAIL_COMMAND='systemctl')
        self.assertEqual(result.returncode, 9)
        self.assertEqual((self.root / 'etc/cron.d/renew_letsencrypt').read_text(), 'legacy cron\n')

    def test_cron_fallback_has_one_twice_daily_job_and_preserves_backup(self):
        self.prepare_scheduler(systemd=False)
        for _ in range(2):
            result = self.run_script('cron-renew-letsencrypt.sh')
            self.assertEqual(result.returncode, 0, result.stderr)
        cron_dir = self.root / 'etc/cron.d'
        self.assertEqual((cron_dir / 'certbot.disabled').read_text(), 'package cron\n')
        self.assertTrue((cron_dir / 'certbot').read_text().startswith('#'))
        self.assertIn('18 0,12 * * * root /bin/bash', (cron_dir / 'renew_letsencrypt').read_text())
        self.assertEqual(self.calls(), [])


if __name__ == '__main__':
    unittest.main()
