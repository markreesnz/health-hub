# Finance in the cloud

The Finance app (Akahu sync, saved state, daily snapshots) and the Finance MCP connector,
packaged as one small always-on service so that Claude no longer depends on the Home
Assistant Green. Same code, same data files, same tools.

```
Claude ──HTTPS + OAuth──► :8080  Finance MCP connector (finance_connector/server)
                                   │ http://127.0.0.1:8765 (loopback only)
                                   ▼
                                 Finance app (financial/akahu-proxy.py) ──► api.akahu.io
                                   │
                                 /data volume: financial/, finance_connector/, jobs/, auth/
```

* **Sign-in:** the connector is its own OAuth server. Only Claude's callback addresses can
  register, and only the GitHub account in `ALLOWED_GITHUB_LOGIN` / `ALLOWED_GITHUB_ID` gets a
  token. Tokens are stored as hashes; refresh tokens rotate. See `cloud_auth.py`.
* **Secrets:** Akahu and GitHub credentials are host secrets (environment variables). The
  Finance app never sees the GitHub secret; the connector never sees the Akahu tokens.
* **Shadow mode:** `FINANCE_READ_ONLY=1` (the default in `fly.toml`) lets reads and refresh run
  but refuses saved edits, for the side-by-side run.
* **No data, no start:** the Finance app only starts once `current-state.json` has been
  imported, so it can never initialise an empty dataset in the cloud.
* The Home Assistant add-ons are unchanged (`FIN_HOST` and the new server modes are opt-in).

## 1. One-time setup (Mark)

1. Create a Fly.io account with a card, and install `flyctl` on the Mac (`brew install flyctl`,
   then `fly auth login`).
2. Choose an app name (globally unique), e.g. `mr-finance-xxxx`, and put it in `fly.toml`
   in place of `APP_NAME` (two places).
3. GitHub → Settings → Developer settings → OAuth Apps → New: homepage
   `https://APP_NAME.fly.dev`, callback `https://APP_NAME.fly.dev/github/callback`.
   Keep the client id and generate a client secret.
4. From the repository root:
   ```sh
   fly apps create APP_NAME
   fly volumes create finance_data --app APP_NAME --region syd --size 1 --snapshot-retention 14
   fly secrets set --app APP_NAME --stage \
     GITHUB_CLIENT_ID=... GITHUB_CLIENT_SECRET=... \
     ALLOWED_GITHUB_LOGIN=markreesnz ALLOWED_GITHUB_ID=<your numeric GitHub id>
   fly secrets set --app APP_NAME --stage AKAHU_APP_TOKEN=... AKAHU_USER_TOKEN=...
   fly deploy . --config finance_cloud/fly.toml --dockerfile finance_cloud/Dockerfile
   ```
   The Akahu tokens are the two values in the Financial Planner add-on's Configuration tab.
   Type or paste them only into your own terminal.

## 2. Copy the data

1. Make a tarball of the Home Assistant `/share/financial` and `/share/finance_connector`
   folders (Samba share add-on from Finder, or the Terminal & SSH add-on:
   `cd /share && tar czf /share/finance-share.tar.gz financial finance_connector`).
2. Upload and load it:
   ```sh
   fly ssh console --app APP_NAME -C "mkdir -p /data/upload"
   fly ssh sftp shell --app APP_NAME     # put finance-share.tar.gz /data/upload/finance-share.tar.gz
   fly ssh console --app APP_NAME -C "python3 /usr/local/bin/import_data.py /data/upload/finance-share.tar.gz"
   fly machine restart --app APP_NAME
   ```
   The import prints the revision, counts and a SHA-256 of `current-state.json` to compare.
   Delete the tarball from the Mac and `/data/upload` afterwards.

## 3. Side-by-side run (a few days)

* Add a second custom connector in Claude: URL `https://APP_NAME.fly.dev/mcp`, then sign in
  with GitHub. Keep the Home Assistant connector as the one routines use.
* Home Assistant stays the copy of record: edits happen there; the cloud copy refuses them.
* Each day, refresh the cloud copy and compare with Home Assistant: revision lineage,
  transaction count and the latest dates per account, account balances, fortnight totals,
  category totals for the last 90 days, snapshots and planning files.

## 4. Cutover (only after parity holds)

1. Pause the money routines for the hour.
2. Re-copy the final Home Assistant data (`import_data.py ... --replace`; the old cloud copy is
   moved aside, never deleted) and re-run the comparison.
3. Set `FINANCE_READ_ONLY = "0"` in `fly.toml` and deploy.
4. In Claude, point the money routines at the new connector and disconnect the Home Assistant
   one. Then stop (do not uninstall) the Financial Planner and Finance Connector add-ons and
   turn off their Start on boot.

## Rollback

Start the two add-ons again and reconnect the Home Assistant connector. Its data is as at
cutover; edits made in the cloud since then are listed by `finance_edit_history` and can be
re-applied. Nothing on Home Assistant is deleted until the cloud copy has run cleanly through
Nottingham settlement (31 March 2027).

## Backups

* Fly volume snapshots: daily, kept 14 days (`fly volumes snapshots list`).
* The app's own daily state backups in `/data/financial/backups`, and edit backups in
  `/data/finance_connector/edit-backups`.
* Off-host: `fly ssh sftp get` a copy to the Mac occasionally, or add a scheduled export later.

## Tests

```sh
python -m pytest finance_cloud/test_cloud_auth.py      # sign-in flow, shadow mode, token rotation
```
