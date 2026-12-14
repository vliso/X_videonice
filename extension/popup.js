// XVideo Helper Popup 状态读取
document.addEventListener('DOMContentLoaded', async () => {
    const versionEl = document.getElementById('versionLabel');
    const siteEl = document.getElementById('siteLabel');
    const countEl = document.getElementById('countLabel');
    const openSiteBtn = document.getElementById('openSiteBtn');

    const manifest = chrome.runtime.getManifest();
    versionEl.textContent = `v${manifest.version}`;

    const data = await chrome.storage.local.get({
        lastSiteOrigin: '',
        lastSiteUrl: '',
        downloadCount: 0,
    });

    countEl.textContent = String(data.downloadCount || 0);
    if (data.lastSiteOrigin) {
        siteEl.textContent = data.lastSiteOrigin.replace(/^https?:\/\//, '');
        siteEl.title = data.lastSiteOrigin;
        openSiteBtn.style.display = 'block';
        openSiteBtn.addEventListener('click', () => {
            chrome.tabs.create({ url: data.lastSiteUrl || data.lastSiteOrigin });
        });
    }
});
