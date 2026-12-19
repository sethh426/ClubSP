# PORT private deployment (Ubuntu VPS)
 
This is a **separate backend**. Do not deploy it using the public Vite/rsync pipeline or replace the existing nationwideport.com Nginx site. Never put the database, Gmail OAuth credentials, session material or contracts under the website's document root.

## 1. Provision the isolated service

Prerequisites: confirm the selected pull-request commit passed GitHub Actions (including the optional PORT WebAuthn tests); have root/sudo access to the intended VPS, Python 3.11+, python3-venv, Git, curl and systemd. Use the existing VPS shell. The public ClubSP repository contains code, not runtime business data.

Clone the reviewed branch into a new checkout as your normal Ubuntu user, inspect the commit, then run the one-time installer:

```bash
git clone --branch feature/port-control-tower-readonly --single-branch https://github.com/sethh426/ClubSP.git port-intelligence-deploy
cd port-intelligence-deploy
git rev-parse HEAD
# Confirm this exact HEAD has green Actions and matches the reviewed release.
sudo bash scripts/install_port_private.sh
```

The installer asks for explicit confirmation and a unique 24-character-or-longer passphrase. Save the separate one-time enrollment token privately. It provisions a dedicated non-login service account, root-owned versioned application files, a private mode-0700 state directory, and a service bound to **127.0.0.1:8765**. It will refuse to overwrite an existing or partly installed service. It does not modify Nginx, DNS, firewall, Gmail, or the existing public website. No public access is created by installation. 

Check:

```bash
sudo systemctl status port-intelligence --no-pager
curl -s -H 'Host: admin.nationwideport.com' http://127.0.0.1:8765/api/health
curl -i -H 'Host: admin.nationwideport.com' http://127.0.0.1:8765/api/port/desk
```

Expected: health HTTP 200; private desk HTTP 401. Never expose port 8765 directly.

## 2. Private HTTPS and owner enrollment

Select an authenticated VPN/private ingress arrangement for your iPhone and other owner devices. Configure private DNS for **admin.nationwideport.com** pointing to the VPN ingress, obtain a valid TLS certificate for exactly that hostname (e.g. DNS-validated ACME), and review `deploy/port-admin-nginx.conf.example` with the actual VPN device address(es). The example defaults to denying **all** traffic. Do not broaden the allowlist to the Internet or to anonymous proxies. Ensure other daemons and public vhosts cannot proxy to the loopback backend. Validate Nginx with `sudo nginx -t` before reloading it. Do not alter the existing public virtual host. The example is not pre-configured with the user's VPN, certificate or DNS.

On your own passkey-capable device, open the private HTTPS URL and enter your owner password and the one-time enrollment token. Enroll the platform passkey. The server stores a scrypt password hash and the WebAuthn **public** key, not facial biometrics or the password. Enrollment and every subsequent login require device user verification; password alone cannot create a session. The enrollment verifier is removed after enrollment. Device user verification may use biometrics or a device passcode; the website cannot attest that only a particular face was used. Enrollment is single credential; keep device recovery information secure and plan supervised credential recovery offline. Do not expose enrollment publicly.

Verify an unauthenticated read and cross-origin POST both fail; verify sign-out revokes the current session. A server restart revokes all sessions. Sessions expire in one hour. Verify an actual iPhone passkey ceremony and retained credential after restart before importing real personal or contract data. Code tests include synthetic WebAuthn key/signature fixtures; they are not a real iPhone enrollment.

## 3. Gmail

The mailbox is pinned for PORT-generated outreach to nationwideport@gmail.com. Use a private Google Cloud OAuth web client with redirect URI exactly:

```
https://admin.nationwideport.com/auth/gmail/callback
```

Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in the root-only service environment file with `sudoedit /etc/port-intelligence/port.env`. Do not share them in chat or put them in GitHub. Restart the service and use the existing owner's connection / enable-send UI. The user must authorize the Google account personally. The code requests read and send separately. No automated commercial email is enabled; each send requires an approved draft and explicit confirmation. Gmail tokens remain private filesystem records; enable verified encrypted state storage and encrypted backups before storing real credentials. Review scope, retention, opt-out and Google API user-data requirements. External callback in private mode must match the fixed PORT origin; its OAuth state is bound to the browser and single-use.

## 4. Verify operational sources and launch

Run the real official parcel query and notice sources from the private VPS. Keep real parcel/contact evidence in SQLite. Don't treat sale notices, historical prices, public ownership records or builder association membership as offers or outreach authorization. Confirm legal authority, source evidence and contact permissions manually; use reviewed state-specific agreement documents and a closing professional. The pilot does not generate or execute binding agreements automatically, does not send without approval, and does not contain a nationwide automated source scheduler.

Back up and test restore of the private state directory and credential files with restricted encrypted storage. Do not write secrets into public branch content. Inspect logs for operational errors, but never enable query-string logging on the OAuth callback. Updating releases requires reviewing the new commit, running tests, backing up state, installing a new versioned release, then atomically switching the service symlink and restarting; it is not connected to public website auto-deploy. For rollback, stop the service and restore the previous reviewed release and a compatible private DB backup as appropriate.
