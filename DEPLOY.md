# Deploy UmaMap

The website is a folder of static files. We build it on this Mac and upload it to Cloudflare Pages. It needs no server, database or GitHub repository. Once deployed, anyone with the address can open it.

Deploying needs the owner's approval each time.

## 1. Steps
Use one terminal window for all steps, and start in the repository's root folder.

**Build and check.** On a new computer, run `npm ci` in `umamap/web` first.
```bash
cd umamap/web
npm run build
DIST="$PWD/dist"
find "$DIST" \( -name '._*' -o -name '.DS_Store' -o -name '.env*' -o -name '*.map' -o -name '*.sqlite*' -o -name '*.db' \)
```
The last command must print nothing. If it lists only `._*` or `.DS_Store` files, delete them and run it again. If it lists anything else, stop.

**Sign in (once).** This prints a link and a code, and tries to open the link in the browser. Check that the page shows the same code, then approve. If wrangler offers to install Cloudflare skills for AI tools, answer `n`, because the default is yes.
```bash
export WRANGLER_SEND_METRICS=false
cd "$(mktemp -d)"
npx --yes wrangler@4.177.0 login --device --use-keyring --scopes account:read user:read pages:write
npx --yes wrangler@4.177.0 whoami
```
Stay in this empty folder for the next steps. Inside the repository, wrangler would send the last commit message to Cloudflare with the upload.

The project `umamap` already exists. The owner created it in the Cloudflare dashboard and linked it to the GitHub repository wiliwangka/UmaMap. Its live address is https://umamap.pages.dev.

**Deploy.**
```bash
npx --yes wrangler@4.177.0 pages deploy "$DIST" --project-name umamap --branch main
```
It ends with "Deployment complete!" and a separate address for this one upload. Visitors use the main address. Any `--branch` other than `main` creates a preview and leaves the live site alone.

If a command fails or asks something this page does not mention, stop.

## 2. Cost
$0 once and $0 a month. [Requests to static files are free and unlimited](https://developers.cloudflare.com/pages/functions/pricing/).

| [Free plan limit](https://developers.cloudflare.com/pages/platform/limits/) | UmaMap on 2026-12-24 |
|---|---|
| 20,000 files | 19 |
| 25 MiB per file | largest is 5 MB |
| 500 builds a month | none, because we build on this Mac |

Adding server code (Pages Functions) would bring in a daily request limit. The site has none.

## 3. Keys
None. The sign-in is kept in the macOS keychain. To remove it, run `npx --yes wrangler@4.177.0 logout`.

## 4. Rollback
There is no database, so there are no data changes to undo. Visitors' saved places live in their own browsers, and nothing below deletes them.

### Go back to an earlier deployment
Wrangler has no rollback command for Pages, so use the [dashboard](https://developers.cloudflare.com/pages/configuration/rollbacks/):
1. Open https://dash.cloudflare.com, then Workers & Pages, `umamap`, Deployments.
2. Under All deployments, open the three-dot menu of the version you want.
3. Choose "Rollback to this deployment" and confirm.

This needs at least two production deployments. Cloudflare deletes a deployment once it is older than 30 days and no longer among the newest 100.

To go back to earlier code from the terminal, rebuild an earlier commit and deploy it. This keeps today's map data, which git does not hold since 2027-01-02. To go back to earlier data, use the dashboard. Start in the repository's root folder:
```bash
DATA="$PWD/umamap/web/public/data/umamap.json"
OLD="$(mktemp -d)"
git archive COMMIT umamap/web | tar -x -C "$OLD"
cp "$DATA" "$OLD/umamap/web/public/data/"
cd "$OLD/umamap/web" && npm ci && npm run build
DIST="$OLD/umamap/web/dist"
```
Replace `COMMIT` with the commit's id. Then run the `find` check, `cd "$(mktemp -d)"` and the deploy command from section 1.

### Take the site offline
The site installs a service worker, which keeps a copy of the site in each visitor's browser so it also opens without a connection. After an update or a rollback, visitors get the right version on their next visit. **If you only delete the project, people who have visited before keep seeing their old copy**, and we can no longer change that. So first replace the site with a page that removes the copy. Run this in the project's root folder:
```bash
OFF="$(mktemp -d)"
cat > "$OFF/index.html" <<'END'
<!doctype html>
<meta charset="utf-8">
<title>UmaMap</title>
<p>UmaMap is offline.</p>
END
cp web/public/404.html "$OFF/404.html"
cat > "$OFF/sw.js" <<'END'
self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (e) => e.waitUntil((async () => {
  for (const key of await caches.keys()) await caches.delete(key)
  await self.registration.unregister()
})()))
END
cd "$(mktemp -d)"
npx --yes wrangler@4.177.0 pages deploy "$OFF" --project-name umamap --branch main
```
Earlier uploads stay reachable at their own addresses until the project is deleted. To bring the site back, deploy it again.

Leave the offline page up for a few weeks, because it only reaches people who come back. Then delete the project:
```bash
npx --yes wrangler@4.177.0 pages project delete umamap
```
This cannot be undone. In a terminal it asks first, but when a script or an agent runs it, it deletes without asking.

## 5. Checks after deployment
A new address can take a few minutes to start working.
```bash
SITE=https://umamap.pages.dev
ASSET=$(curl -s "$SITE/" | grep -oE '/assets/index-[^"]+\.js' | head -1)
for p in / /data/umamap.json /sw.js /manifest.webmanifest "$ASSET" /no-such-page; do
  echo "== $p"
  curl -sS -o /dev/null -D - "$SITE$p" | grep -iE '^(HTTP|content-type|cache-control)'
done
curl -sS -o /dev/null -D - "$SITE/" | grep -iE '^(content-security-policy|x-content-type-options|referrer-policy|permissions-policy)'
```

| Path | Status | Content-Type | Cache-Control |
|---|---|---|---|
| `/` | 200 | `text/html` | `public, max-age=0, must-revalidate` |
| `/data/umamap.json` | 200 | `application/json` | `public, max-age=300, must-revalidate` |
| `/sw.js` | 200 | `application/javascript` | `no-cache` |
| `/manifest.webmanifest` | 200 | `application/manifest+json` | `public, max-age=0, must-revalidate` |
| `/assets/index-….js` | 200 | `application/javascript` | `public, max-age=0, must-revalidate` |
| `/no-such-page` | 404 | `text/html` | `no-store` |

The last command must print all four headers, with the values in `web/public/_headers`.

For a few seconds after an upload, a new file can still be missing on some of Cloudflare's servers. Without `web/public/404.html`, Pages would answer with the home page and status 200, and the browser or the site's offline copy could keep that as the map file. For the same reason `_headers` sets no long storage time for `/assets/`. The deployments up to `4b71c70d` do not have this fix. Going back to one of them can bring the fault back. The protection starts only with the upload **after** the one that adds `404.html`, because servers that have not switched yet still answer in the old way. So if the live version has no `404.html`, first upload that same version with `404.html` and `_headers` added, wait until `/assets/no-such-file.js` answers 404 every time, and then upload the new one.

Check that the live data is the data you built. Both lines must show the same code:
```bash
curl -s "$SITE/data/umamap.json" | shasum -a 256
shasum -a 256 < "$DIST/data/umamap.json"
```

Then open the site on a phone and a computer. The map must draw, the list must fill, a reel link must open, and all three languages must work.

## 6. Update the site
1. Update the data as described in [README.md](README.md), with `area` last.
2. Look at the site locally and commit the change.
3. Get approval, then repeat "Build and check", `cd "$(mktemp -d)"`, "Deploy" and section 5. Sign in again only if wrangler asks. Do not create the project again.

Visitors get the new version on their next visit.

## 7. Automatic deployments from GitHub
Not in use. On 2026-12-23 the dashboard said the project was disconnected from the Git account. The linked repository now holds this folder. To use it, reconnect it in the dashboard and first set the root directory to `web`, the build command to `npm run build` and the output directory to `dist`. A push to the production branch would then replace the live site. This has not been tried. Since 2027-01-02 the repository leaves out the map data (`web/public/data/umamap.json`), so a build from GitHub would go live without restaurants and show a loading error. Keep uploading from this Mac.

## 8. History
- 2026-12-23: first deployment, by direct upload from commit `c08a04f`, approved by the owner. 29 places and 35 reels. The checks in section 5 passed, and the site was tried in Chrome's and Safari's engines at phone size.
- 2026-12-23: second deployment (`dc6c2794`) from commit `1806af1`, approved by the owner. 63 places and 68 reels.
- 2026-12-23: third deployment (`4b71c70d`) from commit `9738a3b`, approved by the owner. 550 places and 448 reels. A browser that opened the site about ten seconds after the upload got the home page instead of the map file and kept it: "The map did not load". New visitors were fine a few minutes later. Wait a few minutes before opening the site after an upload.
- 2026-12-23: fourth and fifth deployment, approved by the owner. `846bbf45` is the third version (commit `9738a3b`) with only `404.html` and the new `_headers` added, so that the next upload was protected. `a6527c2f` from commit `5b77ed9` followed a few minutes later: 812 places and 628 reels. Every live file matched the build, and the site was opened in Chrome's and Safari's engines in all three languages: map drawn, list filled, no fault.
