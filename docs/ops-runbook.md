# Operations Runbook

Last updated: 2026-07-22.

This runbook covers production checks for `tomilov.com` on the Timeweb VPS.

## Production Config

- Local deploy config: `.deploy/deploy.env` (ignored by Git)
- Deploy user: `tomilov-deploy` or another least-privilege SSH user from `SERVER`
- Site symlink: `$REMOTE_ROOT/current`
- Release storage: `$REMOTE_STORAGE_ROOT/releases`
- Shared Telegram data: `$REMOTE_STORAGE_ROOT/shared/assets/telegram`
- Shared photo data: `$REMOTE_STORAGE_ROOT/shared/assets/photos`
- Shared Barcelona Guide images: `$REMOTE_STORAGE_ROOT/shared/assets/barcelona-guide`
- Telegram env: production env file based on `ops/telegram-live-importer.env.example`
- Photo upload env: production env file based on `ops/photo-upload.env.example`
- Telegram service: `tomilov-telegram-live.service`
- Photo service: `tomilov-photo-upload.service`
- Nginx compression and security policy: `ops/nginx-site-production.conf.example`

Install the exact production config from a Timeweb root console with `sudo /var/www/tomilov.com/current/tools/install-nginx-hardening.sh`. Run it after a full release deploy. The installer backs up the site configuration and snippets, validates and reloads Nginx, then runs `python3 tools/check-production.py --strict --llm`. It restores the previous configuration if validation, reload, or public checks fail. Locations with their own `add_header` directives include the shared header snippet because nginx does not inherit parent headers into such locations.

### Production HTTPS and WebSocket

The production Nginx main configuration includes `/etc/nginx/tomilov-edge-stream.conf`, tracked as `ops/nginx-edge-stream.conf.example`. Its public TCP 443 listener sends TLS to the site at `127.0.0.1:9443` and existing plaintext WebSocket connections to Xray at `127.0.0.1:9444`. Both loopback listeners accept PROXY protocol from the frontend. The Xray WebSocket inbound is managed by x-ui. Keep its loopback binding and enabled `acceptProxyProtocol` when editing that inbound. HTTP-01 validation continues on port 80.

On November 27, 2026 Nginx failed at startup while resolving the Timeweb S3 upstream. Xray then owned public 443 and could only serve its plaintext WebSocket listener there. The December 1 repair separated the listener ownership and installed the systemd drop-in `/etc/systemd/system/nginx.service.d/20-network-startup.conf`, tracked as `ops/nginx-network-startup.conf.example`. Nginx waits for the network and retries a failed startup. The root-only configuration and x-ui database rollback from before the repair are in `/var/backups/tomilov-https-20261201.*`.

Use the current HTTPS template for hardening installs. A copy of the installer from before the repair can reintroduce a conflicting public HTTPS listener. After a listener or certificate change, check both hostname certificates over HTTPS, the appcast, and the existing WebSocket upgrade to HTTP 101 on port 443.

## Ubuntu Maintenance

Run routine package maintenance from the Timeweb root console:

```sh
sudo /var/www/tomilov.com/current/tools/update-ubuntu-safely.sh
```

The script validates package state, SSH, netplan, nginx, site services, and the
public site before making changes. It stores root-only configuration and package
state under `/var/backups/tomilov-ubuntu-update/`, keeps existing configuration
files during package upgrades, never removes packages, and never reboots
automatically. After upgrading, it repeats the full validation and reports
whether a reboot is required. Provider-held packages such as
`qemu-guest-agent` remain held unless the provider explicitly says otherwise.

## After Deploy

Load local deploy config before running SSH snippets:

```sh
set -a
source .deploy/deploy.env
set +a
```

Before deploy, check static integrity and confirm that source changes are committed and pushed:

```sh
python3 tools/check-site.py
python3 tools/check-secrets.py
git status --short --branch
git ls-remote origin refs/heads/main
```

Do not deploy uncommitted source files. Production shared data may be newer than the Git snapshot, but the deployed application code and curated static content must exist on GitHub.

Check public crawl surfaces:

```sh
curl -sS -o /dev/null -w '%{http_code} %{content_type}\n' https://tomilov.com/sitemap.xml
curl -sS -o /dev/null -w '%{http_code} %{content_type}\n' https://tomilov.com/feed.xml
curl -sS -o /dev/null -w '%{http_code} %{content_type}\n' https://tomilov.com/screenshots/feed.xml
curl -sS -o /dev/null -w '%{http_code} %{content_type}\n' https://tomilov.com/photos/feed.xml
```

Expected result: `200 text/xml` for each feed and sitemap.

Check service state:

```sh
ssh -i "$DEPLOY_KEY" -o IdentitiesOnly=yes "$SERVER" \
  "systemctl is-active tomilov-telegram-live.service tomilov-photo-upload.service"
```

Expected result:

```text
active
active
```

## Public Markdown

A full deploy runs `tools/publish_markdown.py` against the public sitemap after generating HTML from the production manifests. The release contains `/index.md`, `/en.md`, and a `.md` sibling for each listed page. Live Telegram and photo refreshes update their Markdown copies with the HTML and remove the counterpart of a removed page. `/llms.txt` is the curated index. `/llms-full.txt` combines that index with the About page so readers can start with a single download.

Use `python3 tools/check-production.py --strict --llm` to verify the public HTTP behavior after installing the Nginx configuration. A request for `/about/` with `Accept: text/markdown` returns the same content as `/about.md`. The access log at `/var/log/nginx/tomilov.com.access.log` appends the response MIME type to the combined format. Count `text/markdown` responses and requests for `/llms.txt` or `/llms-full.txt` separately to track actual usage.

## Telegram Live Import

The live path is:

Telegram channel update -> `/telegram/webhook` -> `tomilov-telegram-live.service` -> shared `posts.json` and S3 media -> `tools/generate_telegram_seo.py`.

Rich Messages require Telegram Bot API 10.2 or newer. Check the local server version after Telegram platform updates:

```sh
/usr/local/bin/telegram-bot-api --version
```

Upgrade the pinned official build as root, then restart the live importer so both services use the new schema:

```sh
sudo /var/www/tomilov.com/current/tools/update-telegram-bot-api.sh
sudo systemctl restart tomilov-telegram-live.service
```

The upgrade script builds before stopping the service, backs up the current binary, verifies 10.2, and restores the backup automatically if startup fails.

Check the service:

```sh
ssh -i "$DEPLOY_KEY" -o IdentitiesOnly=yes "$SERVER" \
  "systemctl status tomilov-telegram-live.service --no-pager -l"
```

Check recent logs:

```sh
ssh -i "$DEPLOY_KEY" -o IdentitiesOnly=yes "$SERVER" \
  "journalctl -u tomilov-telegram-live.service -n 80 --no-pager"
```

Check that the production generator works with the server Python and `www-data` permissions:

```sh
ssh -i "$DEPLOY_KEY" -o IdentitiesOnly=yes "$SERVER" \
  "cd '$REMOTE_ROOT/current' && python3 -m py_compile tools/generate_telegram_seo.py tools/telegram_live_importer.py && python3 tools/generate_telegram_seo.py"
```

If a new Telegram post appears in `/screenshots/` but its permanent page is missing:

1. Check logs for `Telegram SEO generation failed`.
2. Run the generator command above.
3. Check `https://tomilov.com/screenshots/<id>/`.
4. Restart the service if the importer is stale:

```sh
ssh -i "$DEPLOY_KEY" -o IdentitiesOnly=yes "$SERVER" \
  "sudo -n systemctl restart tomilov-telegram-live.service && systemctl is-active tomilov-telegram-live.service"
```

## Photo Upload

The photo path is:

Apple Shortcut -> `/photos/upload` -> `tomilov-photo-upload.service` -> shared `photos.json` and original file -> `tools/generate_photo_seo.py`.

The uploader detects Apple/ISO 21496 HDR gain maps automatically. `X-Photo-HDR` is an optional manual override, not a requirement for iPhone HDR JPEGs. Full and photo-only deploys run `tools/backfill_photo_hdr.py --strict` before preview generation, so older originals with missing HDR flags are repaired without transcoding.

Check the service:

```sh
ssh -i "$DEPLOY_KEY" -o IdentitiesOnly=yes "$SERVER" \
  "systemctl status tomilov-photo-upload.service --no-pager -l"
```

Check recent logs:

```sh
ssh -i "$DEPLOY_KEY" -o IdentitiesOnly=yes "$SERVER" \
  "journalctl -u tomilov-photo-upload.service -n 80 --no-pager"
```

Run a photo-only SEO refresh without deploying code:

```sh
PHOTOS_ONLY=1 ./tools/deploy-site.sh
```

## Full Deploy Variants

Normal deploy:

```sh
./tools/deploy-site.sh
```

Deploy code and generated pages without re-syncing Telegram media:

```sh
SKIP_MEDIA_SYNC=1 ./tools/deploy-site.sh
```

Pull server Telegram media into the local mirror:

```sh
SYNC_MEDIA_FROM_REMOTE=1 ./tools/deploy-site.sh
```

Push an intentional local Telegram import to production:

```sh
PULL_REMOTE_POSTS=0 PUSH_LOCAL_TELEGRAM=1 ./tools/deploy-site.sh
```

## XML Validation

Validate generated XML locally:

```sh
python3 -c "from xml.etree import ElementTree as ET; [ET.parse(p) for p in ['sitemap.xml','feed.xml','screenshots/feed.xml','photos/feed.xml']]; print('xml_ok')"
```

Validate production XML by checking HTTP responses first; malformed XML should also show up in Search Console or RSS readers.

## Telegram retry recovery (2026-11-04)

Both live services must use `MEDIA_GENERATION_LOCK=/var/lib/tomilov-media/generation.lock`.
Provision the parent directory and a regular 0644 lock once; never unlink or
replace an active lock. The code opens it read-only for `flock`, so a root-created
file is usable by `www-data` without broad write permissions. Pause both writers
when changing this path. The legacy `/tmp` default is supported for development.

Telegram `progress/<update_id>.json` records the prepared media, exact manifest
SHA-256 and completed S3 publication. A generation failure resumes only SEO.
`inbox` preserves pending payloads before processing; `completed` is written only
after SEO succeeds. A completed-but-still-pending update is not replayed. Keep all
three trees and progress state during rollback; never clear pending to restore
health. If a manifest changes outside the serial worker while an update is
unfinished, processing stops for operator review instead of overwriting it.

S3 `.verified.json` receipts bind a full GET/SHA-256 verification to the source
checksum, size, bucket, endpoint and remote ETag/version. Retries use HEAD only
when that exact receipt still matches. Metadata alone is insufficient; missing
receipts/validators or changed versions require a full check. ETag is a version
validator, not the integrity checksum. Unchanged mutable manifests can also be
reused. Receipts need persistent `MEDIA_STATE_DIR`; do not purge it as cache.

`/health` returns 503 for a pending item older than 15 minutes or a worker error.
It includes update/stage, last completion, bounded retry delay (30–900 seconds)
and per-process S3 counters. `verifiedBytes` counts completed verification GET
bodies; `uploadedBodyBytes` counts successful PUT bodies, not provider-billed
traffic or failed request bytes. Counters reset on service restart. The health
timer retains 503 diagnostics in `/var/lib/tomilov-media/health.json`.
Telegram notifications were added after this recovery; see the configuration below.

For a targeted code rollback, stop both services, restore the previous release
symlink and backed-up environment, then restart both. Preserve the latest shared
manifests and all queue/progress/receipt files; never restore an older posts.json
over newly published posts. Old importer code does not use progress checkpoints
and can resume the original expensive retry behavior: diagnose before restarting.


## Private Telegram monitoring alerts (2026-11-04)

The health timer now runs every minute (`AccuracySec=5s`). It reports service
unavailability, importer errors, pending age over 15 minutes, and existing disk,
temporary-storage and cache thresholds. Importer `last-error.json` is durable;
a short failure remains visible in health after recovery/restart, so a successful
retry between polling checks does not silently hide it.

Install `ops/media-alerts.env.example` as `/etc/tomilov-media-alerts.env` with
root:root ownership and mode 0600. The real credentials stay on the server.
Production uses the existing Downloader bot and its sole authorized private user;
notification delivery calls Telegram HTTPS directly and does not depend on either
bot process being alive. No `getUpdates`, webhook or channel configuration changes
are needed. Rotate this private alert token copy when rotating the bot token.

An initial fault sends immediately at the next check. An unchanged ongoing fault
reminds at most once per hour; a materially changed set of conditions is reported.
Recovery requires two consecutive healthy checks. Short-lived failures without an
ongoing incident are reported at most hourly. State is persisted in
`/var/lib/tomilov-media/telegram-alert-state.json` (0600) and protected against
overlapping invocations. Failure to deliver does not acknowledge the incident;
the next eligible check retries, respecting Telegram rate limits. A network
failure after Telegram accepted a message can still produce a duplicate: the API
has no transaction shared with local state. Neither tokens nor upstream error
bodies are logged.

`health.json` includes alert delivery status, and delivery failure fails the
systemd unit. A total host/network failure cannot report itself through this
same-host monitor; that requires an independent external uptime checker.

To test delivery, run `tools/check_media_runtime.py --test-alert` with the private
alert environment through an isolated systemd unit with the same sandbox. It
sends two explicitly labelled test messages (fault/recovery), uses
`telegram-alert-test.json`, and never changes the real queue or health state.
Normal healthy checks send nothing. Preserve alert state across releases and
restarts; deleting it can repeat incident notifications.
