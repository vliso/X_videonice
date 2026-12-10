// XVideo — Liquid Glass 前端交互逻辑（全媒体画廊 + 推文原格式复制 + 页内流式下载 Status Mark）

const urlInput = document.getElementById('urlInput');
const pasteBtn = document.getElementById('pasteBtn');
const clearBtn = document.getElementById('clearBtn');
const fetchBtn = document.getElementById('fetchBtn');
const errorMsg = document.getElementById('errorMsg');
const resultDrawer = document.getElementById('resultDrawer');
const tweetAvatar = document.getElementById('tweetAvatar');
const tweetAuthorName = document.getElementById('tweetAuthorName');
const tweetAuthorHandle = document.getElementById('tweetAuthorHandle');
const mediaSummaryBadge = document.getElementById('mediaSummaryBadge');
const tweetRawText = document.getElementById('tweetRawText');
const mediaGallery = document.getElementById('mediaGallery');
const downloadAllBtn = document.getElementById('downloadAllBtn');
const downloadAllLabel = document.getElementById('downloadAllLabel');
const copyRawTextBtn = document.getElementById('copyRawTextBtn');
const copyRawTextLabel = document.getElementById('copyRawTextLabel');
const copyAllLinksBtn = document.getElementById('copyAllLinksBtn');
const copyAllLinksLabel = document.getElementById('copyAllLinksLabel');
const recentHistoryEl = document.getElementById('recentHistory');
const themeToggle = document.getElementById('themeToggle');
const addShortcutBtn = document.getElementById('addShortcutBtn');
const shortcutModal = document.getElementById('shortcutModal');
const closeShortcutModal = document.getElementById('closeShortcutModal');
const shortcutApiUrl = document.getElementById('shortcutApiUrl');
const copyShortcutApiBtn = document.getElementById('copyShortcutApiBtn');
const openShortcutsAppBtn = document.getElementById('openShortcutsAppBtn');
const toastEl = document.getElementById('toast');

let isLoading = false;
let isBatchDownloading = false;
let currentTweet = null;
let currentMedia = [];
let mediaControllers = [];
let iosShortcutUrl = '';
let toastTimer = null;

const ARC_CIRCUMFERENCE = 2 * Math.PI * 9; // r=9 -> 56.5487

const SUPPORTED_DOMAINS = [
    'x.com',
    'www.x.com',
    'mobile.x.com',
    'twitter.com',
    'www.twitter.com',
    'mobile.twitter.com',
];

const HISTORY_KEY = 'xvideo_recent_links_v1';
const THEME_KEY = 'xvideo_theme_v1';

function init() {
    initTheme();
    initSpecularGlow();
    initShortcutConfig();
    renderHistory();

    pasteBtn.addEventListener('click', handlePaste);
    clearBtn.addEventListener('click', handleClear);
    fetchBtn.addEventListener('click', handleFetch);
    themeToggle.addEventListener('click', toggleTheme);
    copyRawTextBtn.addEventListener('click', handleCopyRawTweet);
    copyAllLinksBtn.addEventListener('click', handleCopyAllLinks);
    downloadAllBtn.addEventListener('click', handleDownloadAll);
    addShortcutBtn.addEventListener('click', handleShortcutClick);
    closeShortcutModal.addEventListener('click', hideShortcutModal);
    copyShortcutApiBtn.addEventListener('click', handleCopyShortcutApi);
    openShortcutsAppBtn.addEventListener('click', () => {
        navigator.clipboard?.writeText(shortcutApiUrl.textContent).catch(() => {});
        showToast('已复制接口地址，正在唤起 Apple 快捷指令');
    });
    shortcutModal.addEventListener('click', (e) => {
        if (e.target === shortcutModal) hideShortcutModal();
    });

    urlInput.addEventListener('input', syncClearBtn);
    urlInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') handleFetch();
    });

    urlInput.focus();
}

function initTheme() {
    const saved = localStorage.getItem(THEME_KEY);
    if (saved === 'light' || saved === 'dark') {
        document.documentElement.setAttribute('data-theme', saved);
    } else {
        const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
        document.documentElement.setAttribute('data-theme', prefersDark ? 'dark' : 'light');
    }

    if (window.matchMedia) {
        window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (e) => {
            if (!localStorage.getItem(THEME_KEY)) {
                document.documentElement.setAttribute('data-theme', e.matches ? 'dark' : 'light');
            }
        });
    }
}

function toggleTheme() {
    const current = document.documentElement.getAttribute('data-theme') || 'dark';
    const next = current === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    localStorage.setItem(THEME_KEY, next);
    showToast(next === 'light' ? '已切换纯白浅色模式' : '已切换纯黑深色模式');
}

function initSpecularGlow() {
    const cards = document.querySelectorAll('.glass-card');
    cards.forEach((card) => {
        card.addEventListener('pointermove', (e) => {
            const rect = card.getBoundingClientRect();
            const x = ((e.clientX - rect.left) / rect.width) * 100;
            const y = ((e.clientY - rect.top) / rect.height) * 100;
            card.style.setProperty('--mx', `${x.toFixed(1)}%`);
            card.style.setProperty('--my', `${y.toFixed(1)}%`);
        });
    });
}

async function initShortcutConfig() {
    const downloadApi = `${window.location.origin}/download?url=`;
    shortcutApiUrl.textContent = downloadApi;

    try {
        const res = await fetch('/api/config');
        if (res.ok) {
            const cfg = await res.json();
            if (cfg.ios_shortcut_url) {
                iosShortcutUrl = cfg.ios_shortcut_url;
                addShortcutBtn.href = iosShortcutUrl;
                addShortcutBtn.target = '_blank';
            }
        }
    } catch {
        // 回退到本地引导弹窗
    }
}

function handleShortcutClick(e) {
    if (iosShortcutUrl) return;
    e.preventDefault();
    shortcutModal.style.display = 'flex';
}

function hideShortcutModal() {
    shortcutModal.style.display = 'none';
}

async function handleCopyShortcutApi() {
    try {
        await navigator.clipboard.writeText(shortcutApiUrl.textContent);
        showToast('快捷指令下载地址已复制');
    } catch {
        showToast('复制失败');
    }
}

function syncClearBtn() {
    clearBtn.style.display = urlInput.value.trim() ? 'grid' : 'none';
}

function handleClear() {
    urlInput.value = '';
    syncClearBtn();
    hideError();
    urlInput.focus();
}

async function handlePaste() {
    try {
        const text = await navigator.clipboard.readText();
        urlInput.value = text.trim();
        syncClearBtn();
        urlInput.focus();
    } catch {
        showError('浏览器未授予剪贴板权限，请使用 Ctrl+V 手动粘贴链接');
    }
}

async function handleFetch() {
    if (isLoading) return;

    const url = urlInput.value.trim();
    if (!url) {
        showError('请输入 X / Twitter 推文链接');
        return;
    }
    if (!isValidUrl(url)) {
        showError('请输入有效的 X / Twitter 推文链接（需包含 /status/）');
        return;
    }

    setLoading(true);
    hideError();
    hideResult();

    try {
        const response = await fetch(`/extract?url=${encodeURIComponent(url)}`);
        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || '解析失败');
        }
        if (!data.success) {
            throw new Error('未能提取到推文内容');
        }

        const histTitle = (data.tweet?.raw_text || data.video?.title || '推文媒体').split('\n')[0];
        saveHistory(url, histTitle);
        renderFullResult(data);
    } catch (err) {
        showError(err.message || '网络请求失败，请稍后重试');
    } finally {
        setLoading(false);
    }
}

function isValidUrl(url) {
    try {
        const urlObj = new URL(url);
        return (
            SUPPORTED_DOMAINS.includes(urlObj.hostname.toLowerCase()) &&
            urlObj.pathname.includes('/status/')
        );
    } catch {
        return false;
    }
}

function setLoading(loading) {
    isLoading = loading;
    fetchBtn.disabled = loading;
    const btnText = fetchBtn.querySelector('.btn-text');
    const btnLoading = fetchBtn.querySelector('.btn-loading');
    btnText.style.display = loading ? 'none' : 'inline';
    btnLoading.style.display = loading ? 'inline-flex' : 'none';
}

function showError(msg) {
    errorMsg.textContent = msg;
    errorMsg.style.display = 'flex';
}

function hideError() {
    errorMsg.style.display = 'none';
}

function hideResult() {
    resultDrawer.classList.remove('is-open');
    resultDrawer.setAttribute('aria-hidden', 'true');
    document.body.classList.remove('has-result');
}

function openResultDrawer() {
    document.body.classList.add('has-result');
    resultDrawer.setAttribute('aria-hidden', 'false');
    requestAnimationFrame(() => {
        resultDrawer.classList.add('is-open');
    });
}

function renderFullResult(data) {
    currentTweet = data.tweet || {
        author_name: data.video?.uploader || 'X 用户',
        author_handle: '',
        author_avatar: '',
        raw_text: data.video?.title || '',
        original_url: data.original_url,
    };
    currentMedia = Array.isArray(data.media) ? data.media : [];
    mediaControllers = [];

    // 1. 作者头像与信息
    tweetAuthorName.textContent = currentTweet.author_name || 'X 推文';
    tweetAuthorHandle.textContent = currentTweet.author_handle ? `@${currentTweet.author_handle}` : '';

    if (currentTweet.author_avatar) {
        tweetAvatar.onload = () => { tweetAvatar.style.display = 'block'; };
        tweetAvatar.onerror = () => { tweetAvatar.style.display = 'none'; };
        tweetAvatar.src = currentTweet.author_avatar;
    } else {
        tweetAvatar.style.display = 'none';
        tweetAvatar.removeAttribute('src');
    }

    // 2. 推文原格式正文（完整保留换行与段落）
    const raw = (currentTweet.raw_text || '').trim();
    if (raw) {
        tweetRawText.textContent = raw;
        tweetRawText.style.display = 'block';
    } else {
        tweetRawText.style.display = 'none';
    }

    // 3. 统计徽章（视频 / 实况动图 / 原图）
    const vCount = currentMedia.filter((m) => m.kind === 'video').length;
    const gCount = currentMedia.filter((m) => m.kind === 'gif').length;
    const pCount = currentMedia.filter((m) => m.kind === 'photo').length;
    const summaryParts = [];
    if (vCount) summaryParts.push(`${vCount} 视频`);
    if (gCount) summaryParts.push(`${gCount} 实况动图`);
    if (pCount) summaryParts.push(`${pCount} 原图`);
    mediaSummaryBadge.textContent = summaryParts.join(' · ') || '纯文字推文';

    // 4. 渲染统一全媒体画廊
    mediaGallery.textContent = '';
    mediaGallery.classList.toggle('single-item', currentMedia.length === 1);

    currentMedia.forEach((item) => {
        const { tileEl, startDownload } = createMediaTile(item);
        mediaGallery.appendChild(tileEl);
        mediaControllers.push({ item, startDownload });
    });

    // 5. 底部批量下载 & 复制原格式按钮状态
    if (currentMedia.length >= 2) {
        downloadAllBtn.style.display = 'inline-flex';
        downloadAllLabel.textContent = `下载全部 (${currentMedia.length})`;
    } else {
        downloadAllBtn.style.display = 'none';
    }
    copyAllLinksBtn.style.display = currentMedia.length > 0 ? 'inline-flex' : 'none';
    copyAllLinksLabel.textContent = currentMedia.length > 1 ? '复制全部直链' : '复制直链';
    copyRawTextLabel.textContent = '复制推文原格式';

    // 触发抽屉式缓慢向下展开动画
    openResultDrawer();
}

function getKindMeta(kind) {
    if (kind === 'gif') return { badge: '实况动图', action: '下载实况 MP4' };
    if (kind === 'photo') return { badge: '高清原图', action: '下载原图' };
    return { badge: '高清视频', action: '流式下载 MP4' };
}

function createMediaTile(item) {
    const meta = getKindMeta(item.kind);
    const tile = document.createElement('div');
    tile.className = 'media-tile';

    // 封面预览区（通过 /media-proxy 加载保证不裂图）
    const preview = document.createElement('div');
    preview.className = 'media-preview';

    const img = document.createElement('img');
    img.className = 'media-thumb';
    img.alt = `${meta.badge} #${item.index + 1}`;

    const fallback = document.createElement('div');
    fallback.className = 'thumb-fallback';
    fallback.innerHTML = item.kind === 'photo'
        ? '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M21 19V5a2 2 0 00-2-2H5a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2zM8.5 13.5l2.5 3 3.5-4.5 4.5 6H5l3.5-4.5z"/></svg>'
        : '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>';

    if (item.thumbnail) {
        img.onload = () => {
            img.classList.add('loaded');
            fallback.style.display = 'none';
        };
        img.onerror = () => {
            img.classList.remove('loaded');
            fallback.style.display = 'grid';
        };
        img.src = item.thumbnail;
    }

    const kindBadge = document.createElement('span');
    kindBadge.className = 'media-kind-badge';
    kindBadge.textContent = currentMedia.length > 1 ? `${meta.badge} #${item.index + 1}` : meta.badge;

    const badges = document.createElement('div');
    badges.className = 'media-badges';

    const resBadge = document.createElement('span');
    resBadge.className = 'glass-badge';
    resBadge.textContent = item.width && item.height ? `${item.width} × ${item.height}` : '';

    const durBadge = document.createElement('span');
    durBadge.className = 'glass-badge';
    durBadge.textContent = item.duration ? formatDuration(item.duration) : '';

    badges.append(resBadge, durBadge);
    preview.append(img, fallback, kindBadge, badges);

    // 底部按钮区：Star Border 页内流式下载（带 Status Mark）+ 复制单条直链
    const actions = document.createElement('div');
    actions.className = 'media-tile-actions';

    const dlBtn = document.createElement('button');
    dlBtn.type = 'button';
    dlBtn.className = 'star-border-btn primary-star media-tile-download cursor-target';
    dlBtn.innerHTML = `
        <span class="star-inner">
            <span class="status-mark" data-state="idle" aria-hidden="true">
                <span class="sm-slot sm-slot-idle">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4"/>
                        <polyline points="7 10 12 15 17 10"/>
                        <line x1="12" y1="15" x2="12" y2="3"/>
                    </svg>
                </span>
                <span class="sm-slot sm-slot-loading">
                    <svg class="sm-svg-ring" viewBox="0 0 24 24">
                        <circle class="sm-track" cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2.2"/>
                        <circle class="sm-arc" cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/>
                    </svg>
                </span>
                <span class="sm-slot sm-slot-success">
                    <svg class="sm-success" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">
                        <circle cx="12" cy="12" r="9"/>
                        <path class="sm-check" d="M8.2 12.4l2.5 2.5 5.3-5.6"/>
                    </svg>
                </span>
                <span class="sm-slot sm-slot-error">
                    <svg class="sm-error" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round">
                        <circle cx="12" cy="12" r="9"/>
                        <path d="M9 9l6 6M15 9l-6 6"/>
                    </svg>
                </span>
            </span>
            <span class="dl-label">${meta.action}</span>
        </span>
    `;

    const statusMark = dlBtn.querySelector('.status-mark');
    const progressArc = dlBtn.querySelector('.sm-arc');
    const dlLabel = dlBtn.querySelector('.dl-label');
    let downloading = false;
    let resetTimer = null;

    function setTileStatus(state, text, ratio = null) {
        clearTimeout(resetTimer);
        statusMark.setAttribute('data-state', state);
        dlLabel.textContent = text;
        if (state === 'loading') {
            if (ratio === null) {
                statusMark.classList.add('indeterminate');
                progressArc.style.strokeDashoffset = (ARC_CIRCUMFERENCE * 0.72).toFixed(2);
            } else {
                statusMark.classList.remove('indeterminate');
                const clamped = Math.max(0.05, Math.min(1, ratio));
                progressArc.style.strokeDashoffset = (ARC_CIRCUMFERENCE * (1 - clamped)).toFixed(2);
            }
        } else {
            statusMark.classList.remove('indeterminate');
        }
    }

    async function startDownload() {
        if (downloading) return false;
        downloading = true;
        dlBtn.disabled = true;
        setTileStatus('loading', '连接中...', null);

        try {
            const resp = await fetch(item.download_url);
            if (!resp.ok) {
                const errText = await resp.text().catch(() => '');
                throw new Error(errText || `下载失败 (${resp.status})`);
            }

            const totalBytes = parseInt(resp.headers.get('Content-Length') || '0', 10);
            const filename = extractFilenameFromHeader(
                resp.headers.get('Content-Disposition'),
                `${currentTweet?.author_handle || 'xvideo'}_${item.index + 1}`,
                item.ext
            );

            let blob;
            if (resp.body && resp.body.getReader) {
                const reader = resp.body.getReader();
                const chunks = [];
                let received = 0;
                while (true) {
                    const { done, value } = await reader.read();
                    if (done) break;
                    chunks.push(value);
                    received += value.byteLength;
                    if (totalBytes > 0) {
                        const ratio = received / totalBytes;
                        setTileStatus('loading', `下载中 ${Math.min(99, Math.round(ratio * 100))}%`, ratio);
                    } else {
                        setTileStatus('loading', `下载中 ${(received / (1024 * 1024)).toFixed(1)} MB`, null);
                    }
                }
                blob = new Blob(chunks, { type: resp.headers.get('Content-Type') || 'application/octet-stream' });
            } else {
                blob = await resp.blob();
            }

            const blobUrl = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = blobUrl;
            a.download = filename;
            a.style.display = 'none';
            document.body.appendChild(a);
            a.click();
            a.remove();
            setTimeout(() => URL.revokeObjectURL(blobUrl), 10000);

            setTileStatus('success', '已保存');
            showToast(`已保存：${filename}`);
            resetTimer = setTimeout(() => setTileStatus('idle', meta.action), 3000);
            return true;
        } catch (err) {
            setTileStatus('error', '下载失败');
            showToast(err.message || '下载失败，请稍后重试');
            resetTimer = setTimeout(() => setTileStatus('idle', meta.action), 2600);
            return false;
        } finally {
            downloading = false;
            dlBtn.disabled = false;
        }
    }

    dlBtn.addEventListener('click', startDownload);

    const copyBtn = document.createElement('button');
    copyBtn.type = 'button';
    copyBtn.className = 'media-tile-copy cursor-target';
    copyBtn.title = '复制该媒体直链';
    copyBtn.setAttribute('aria-label', '复制该媒体直链');
    copyBtn.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1"/></svg>';
    copyBtn.addEventListener('click', async () => {
        if (!item.url) return;
        try {
            await navigator.clipboard.writeText(item.url);
            showToast(`已复制第 ${item.index + 1} 项直链`);
        } catch {
            showToast('复制失败');
        }
    });

    actions.append(dlBtn, copyBtn);
    tile.append(preview, actions);

    return { tileEl: tile, startDownload };
}

async function handleDownloadAll() {
    if (isBatchDownloading || !mediaControllers.length) return;
    isBatchDownloading = true;
    downloadAllBtn.disabled = true;

    let okCount = 0;
    for (let i = 0; i < mediaControllers.length; i++) {
        downloadAllLabel.textContent = `正在保存 (${i + 1}/${mediaControllers.length})...`;
        const ok = await mediaControllers[i].startDownload();
        if (ok) okCount++;
    }

    downloadAllLabel.textContent = `已完成 (${okCount}/${mediaControllers.length})`;
    showToast(`批量保存完成，可点击「复制推文原格式」复制文案`);
    setTimeout(() => {
        downloadAllLabel.textContent = `下载全部 (${mediaControllers.length})`;
        downloadAllBtn.disabled = false;
        isBatchDownloading = false;
    }, 2400);
}

async function handleCopyRawTweet() {
    if (!currentTweet) return;
    const parts = [];
    if (currentTweet.raw_text && currentTweet.raw_text.trim()) {
        parts.push(currentTweet.raw_text.trim());
    }
    const authorLine = currentTweet.author_name || currentTweet.author_handle
        ? `— ${currentTweet.author_name || ''}${currentTweet.author_handle ? ` (@${currentTweet.author_handle})` : ''}`.trim()
        : '';
    if (authorLine) parts.push('', authorLine);
    if (currentTweet.original_url) parts.push(currentTweet.original_url);

    const formatted = parts.join('\n').trim();
    if (!formatted) {
        showToast('无可复制的推文内容');
        return;
    }

    try {
        await navigator.clipboard.writeText(formatted);
        copyRawTextLabel.textContent = '已复制原格式';
        showToast('推文原格式内容已复制到剪贴板');
        setTimeout(() => {
            copyRawTextLabel.textContent = '复制推文原格式';
        }, 2000);
    } catch {
        showToast('复制失败，请手动选中复制');
    }
}

async function handleCopyAllLinks() {
    const links = currentMedia.map((m) => m.url).filter(Boolean);
    if (!links.length) return;
    try {
        await navigator.clipboard.writeText(links.join('\n'));
        copyAllLinksLabel.textContent = '已复制';
        showToast(`已复制 ${links.length} 条媒体直链`);
        setTimeout(() => {
            copyAllLinksLabel.textContent = links.length > 1 ? '复制全部直链' : '复制直链';
        }, 1800);
    } catch {
        showToast('复制失败');
    }
}

function extractFilenameFromHeader(disposition, fallbackTitle, fallbackExt = 'mp4') {
    if (disposition) {
        const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
        if (utf8Match && utf8Match[1]) {
            try {
                return decodeURIComponent(utf8Match[1]);
            } catch {
                // ignore
            }
        }
        const asciiMatch = disposition.match(/filename="([^"]+)"/i);
        if (asciiMatch && asciiMatch[1] && !asciiMatch[1].startsWith('-.')) {
            return asciiMatch[1];
        }
    }
    const clean = (fallbackTitle || 'xvideo').replace(/[\\/:*?"<>|]/g, '').trim().slice(0, 50) || 'xvideo';
    return `${clean}.${fallbackExt}`;
}

function loadHistory() {
    try {
        const raw = localStorage.getItem(HISTORY_KEY);
        return raw ? JSON.parse(raw) : [];
    } catch {
        return [];
    }
}

function saveHistory(url, title) {
    const list = loadHistory().filter((item) => item.url !== url);
    list.unshift({ url, title: (title || url).slice(0, 22) });
    localStorage.setItem(HISTORY_KEY, JSON.stringify(list.slice(0, 4)));
    renderHistory();
}

function renderHistory() {
    const list = loadHistory();
    if (!list.length) {
        recentHistoryEl.style.display = 'none';
        return;
    }
    recentHistoryEl.style.display = 'flex';
    recentHistoryEl.textContent = '';

    list.forEach((item) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'history-chip cursor-target';
        btn.textContent = item.title;
        btn.title = item.url;
        btn.addEventListener('click', () => {
            urlInput.value = item.url;
            syncClearBtn();
            handleFetch();
        });
        recentHistoryEl.appendChild(btn);
    });
}

function showToast(message) {
    toastEl.textContent = message;
    toastEl.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
        toastEl.classList.remove('show');
    }, 2400);
}

function formatDuration(seconds) {
    if (!seconds) return '';
    const totalSecs = Math.floor(seconds);
    const mins = Math.floor(totalSecs / 60);
    const secs = totalSecs % 60;
    if (mins === 0) return `${secs}s`;
    return `${mins}:${String(secs).padStart(2, '0')}`;
}

init();
