// Uniform auto-update — Iris-style: top-center ribbon + Updates section at
// the very bottom of Settings. Checks GitHub Releases for a newer FULL
// (non-prerelease) release with an installable .apk asset. Inert until the
// first full signed release exists. CURRENT_VERSION is stamped by the
// Android release workflow (0.1.<commit-count>) when bundling the APK.
export const GITHUB_REPO = 'marcusdhaynes/Confluence';
export const CURRENT_VERSION = '0.1.0';
const RELEASES_URL = `https://api.github.com/repos/${GITHUB_REPO}/releases?per_page=30`;
const dismissedKey = (v) => `updates:dismissed:${v}`;
// Web builds are always current: never check or show updates on plain web.
// Only a native shell (Tauri/Capacitor) wrapping this UI may run the check;
// no current Confluence native app loads web/ (Android is Java, desktop is
// tkinter with its own updater), so this stays inert until one does.
export function isNativeContext() {
  try {
    return '__TAURI_INTERNALS__' in window || '__TAURI__' in window ||
      window.Capacitor?.isNativePlatform?.() === true;
  } catch { return false; }
}

function parseSemver(v) {
  return String(v).replace(/^v/i, '').split('.').map((p) => parseInt(p, 10) || 0);
}
function isNewer(candidate, current) {
  const a = parseSemver(candidate), b = parseSemver(current);
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    const d = (a[i] || 0) - (b[i] || 0);
    if (d !== 0) return d > 0;
  }
  return false;
}
export async function checkForUpdate() {
  if (!isNativeContext()) return null;
  const res = await fetch(RELEASES_URL, { headers: { Accept: 'application/vnd.github+json' } });
  if (!res.ok) return null;
  const releases = await res.json();
  if (!Array.isArray(releases)) return null;
  for (const rel of releases) {
    if (rel?.draft || rel?.prerelease) continue;
    const tag = String(rel?.tag_name || '');
    if (!/^v\d+\.\d+\.\d+$/.test(tag) || !isNewer(tag, CURRENT_VERSION)) continue;
    const assets = Array.isArray(rel?.assets) ? rel.assets : [];
    const asset = assets.find((a) => /\.apk$/i.test(String(a?.name ?? '')) && a?.browser_download_url);
    if (!asset) continue;
    return {
      version: tag.replace(/^v/i, ''), tag,
      notes: String(rel?.body || ''),
      url: String(rel?.html_url || ''),
      downloadUrl: asset.browser_download_url,
    };
  }
  return null;
}
function isDismissed(v) { try { return localStorage.getItem(dismissedKey(v)) !== null; } catch { return false; } }
function dismiss(v) { try { localStorage.setItem(dismissedKey(v), '1'); } catch { /* ignore */ } }
function applyUpdate(info) {
  // Android still requires the user's install tap; hand the APK to the OS.
  if (info?.downloadUrl) window.open(info.downloadUrl, '_blank', 'noopener');
}

let latestInfo = null;
const sectionRenderers = [];
function showRibbon(info) {
  if (!info || isDismissed(info.version) || document.getElementById('somniel-update-ribbon')) return;
  const bar = document.createElement('div');
  bar.id = 'somniel-update-ribbon';
  bar.setAttribute('role', 'button');
  bar.textContent = `Update available · v${info.version}`;
  bar.style.cssText = 'position:fixed;top:0;left:50%;transform:translateX(-50%);z-index:99999;' +
    'background:#222;color:#fff;font:13px system-ui,sans-serif;padding:4px 28px 4px 14px;' +
    'border-radius:0 0 10px 10px;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.35)';
  const x = document.createElement('span');
  x.textContent = '×'; x.title = 'Dismiss this version';
  x.style.cssText = 'position:absolute;right:8px;top:2px;cursor:pointer;opacity:.8';
  x.addEventListener('click', (e) => { e.stopPropagation(); dismiss(info.version); bar.remove(); });
  bar.appendChild(x);
  bar.addEventListener('click', () => applyUpdate(info));
  document.body.appendChild(bar);
}
function updatesSection() {
  const sec = document.createElement('section');
  sec.id = 'somniel-updates';
  sec.innerHTML = '<h2>Updates</h2>' +
    `<p>Current version: v${CURRENT_VERSION}</p>` +
    '<p data-updates-status>Checking for updates…</p>' +
    '<p data-updates-notes style="white-space:pre-wrap"></p>' +
    '<button type="button" data-updates-check>Check for updates</button> ' +
    '<button type="button" data-updates-apply hidden>Update</button>';
  const status = sec.querySelector('[data-updates-status]');
  const notes = sec.querySelector('[data-updates-notes]');
  const apply = sec.querySelector('[data-updates-apply]');
  const render = () => {
    if (latestInfo) {
      status.textContent = `Update available: v${latestInfo.version}`;
      notes.textContent = latestInfo.notes;
      apply.hidden = false;
    } else {
      status.textContent = 'You are on the latest version.';
      notes.textContent = '';
      apply.hidden = true;
    }
  };
  sec.querySelector('[data-updates-check]').addEventListener('click', async () => {
    status.textContent = 'Checking for updates…';
    latestInfo = await checkForUpdate().catch(() => null);
    render(); showRibbon(latestInfo);
  });
  apply.addEventListener('click', () => applyUpdate(latestInfo));
  sectionRenderers.push(render);
  render();
  return sec;
}

function mountUpdates() {
  const settings = document.getElementById('settings');
  if (settings && !document.getElementById('somniel-updates')) settings.appendChild(updatesSection());
}

if (isNativeContext()) {
  mountUpdates();
  checkForUpdate().then((info) => { latestInfo = info; showRibbon(info); sectionRenderers.forEach((r) => r()); }).catch(() => {});
}
