// XVideo — Liquid Glass 前端交互逻辑（X 全媒体画廊 + YouTube 多画质/音频代理下载 + 页内 Status Mark）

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
const extensionBtn = document.getElementById('extensionBtn');
const extensionBtnLabel = document.getElementById('extensionBtnLabel');
const extensionModal = document.getElementById('extensionModal');
const closeExtensionModal = document.getElementById('closeExtensionModal');
const extensionModalDesc = document.getElementById('extensionModalDesc');
const downloadExtensionBtn = document.getElementById('downloadExtensionBtn');
const fallbackServerBtn = document.getElementById('fallbackServerBtn');
const toastEl = document.getElementById('toast');

let isLoading = false;
let isBatchDownloading = false;
let currentPlatform = 'x';
let currentTweet = null;
let currentMedia = [];
let mediaDownloads = [];
let iosShortcutUrl = '';
let extensionStoreUrl = '';
let extReady = false;
let extVersion = '';
let pendingYouTubeUrl = '';
let extReqSeq = 0;
const extPending = new Map();
let toastTimer = null;
let renderGeneration = 0;

const ARC_CIRCUMFERENCE = 2 * Math.PI * 9; // r=9 -> 56.5487

const X_DOMAINS = [
    'x.com',
    'www.x.com',
    'mobile.x.com',
    'twitter.com',
    'www.twitter.com',
    'mobile.twitter.com',
];

const YOUTUBE_DOMAINS = [
    'youtube.com',
    'www.youtube.com',
    'm.youtube.com',
    'music.youtube.com',
    'youtu.be',
    'www.youtu.be',
    'youtube-nocookie.com',
    'www.youtube-nocookie.com',
];

const YOUTUBE_ID_RE = /^[A-Za-z0-9_-]{11}$/;

const HISTORY_KEY = 'xvideo_recent_links_v1';

function init() {
    watchSystemTheme();
    initSpecularGlow();
    initShortcutConfig();
    initExtensionBridge();
    renderHistory();

    pasteBtn.addEventListener('click', handlePaste);
    clearBtn.addEventListener('click', handleClear);
    fetchBtn.addEventListener('click', () => handleFetch(false));
    themeToggle.addEventListener('click', toggleTheme);
    extensionBtn.addEventListener('click', () => openExtensionModal(false));
    closeExtensionModal.addEventListener('click', hideExtensionModal);
    extensionModal.addEventListener('click', (e) => {
        if (e.target === extensionModal) hideExtensionModal();
    });
    fallbackServerBtn.addEventListener('click', () => {
        hideExtensionModal();
        if (pendingYouTubeUrl) {
            urlInput.value = pendingYouTubeUrl;
            syncClearBtn();
            handleFetch(true);
        }
    });
    copyRawTextBtn.addEventListener('click', handleCopyRawTweet);
    copyAllLinksBtn.addEventListener('click', handleCopyAllLinks);
    downloadAllBtn.addEventListener('click', handleDownloadAll);
    addShortcutBtn.addEventListener('click', handleShortcutClick);
    closeShortcutModal.addEventListener('click', hideShortcutModal);
    copyShortcutApiBtn.addEventListener('click', handleCopyShortcutApi);
    openShortcutsAppBtn.addEventListener('click', handleCopyShortcutApi);
    shortcutModal.addEventListener('click', (e) => {
        if (e.target === shortcutModal) hideShortcutModal();
    });

    document.addEventListener('click', (event) => closeFormatMenus(event.target));
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
            closeFormatMenus();
            hideShortcutModal();
            hideExtensionModal();
        }
    });

    urlInput.addEventListener('input', syncClearBtn);
    urlInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') handleFetch(false);
    });

    urlInput.focus();
}

function closeFormatMenus(target = null) {
    document.querySelectorAll('.ytb-format-picker.is-open').forEach((picker) => {
        if (!picker.contains(target)) {
            picker.classList.remove('is-open');
            picker.querySelector('.ytb-format-trigger').setAttribute('aria-expanded', 'false');
        }
    });
}

// 首屏主题已在 HTML 加载样式前设置。
function watchSystemTheme() {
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
            if (cfg.extension_store_url) {
                extensionStoreUrl = cfg.extension_store_url;
                downloadExtensionBtn.href = extensionStoreUrl;
                downloadExtensionBtn.removeAttribute('download');
                downloadExtensionBtn.target = '_blank';
                downloadExtensionBtn.rel = 'noopener noreferrer';
                downloadExtensionBtn.querySelector('.star-inner span').textContent = '前往商店一键安装扩展';
            }
        }
    } catch {
        // 回退到本地引导弹窗
    }
}

function initExtensionBridge() {
    function markReady(ver) {
        if (extReady) return;
        extReady = true;
        extVersion = ver || '';
        extensionBtn.classList.add('is-connected');
        extensionBtnLabel.textContent = '本地代理已连接';
        extensionBtn.title = `XVideo Helper ${extVersion ? 'v' + extVersion + ' ' : ''}已连接：100% 走本机系统代理`;
    }

    if (document.documentElement.getAttribute('data-xvideo-ext') === 'ready') {
        markReady(document.documentElement.getAttribute('data-xvideo-ext-version') || '');
    }

    window.addEventListener('message', (event) => {
        if (event.source !== window || event.origin !== window.location.origin) return;
        const msg = event.data;
        if (!msg || msg.source !== 'xvideo-ext') return;

        if (msg.type === 'XVIDEO_EXT_READY') {
            markReady(msg.version || '');
            return;
        }

        if (msg.type === 'XVIDEO_EXT_PROGRESS') {
            const entry = extPending.get(msg.requestId);
            if (entry && entry.onProgress) {
                entry.onProgress(msg);
            }
            return;
        }

        if (msg.type === 'XVIDEO_EXT_RESPONSE') {
            const entry = extPending.get(msg.requestId);
            if (!entry) return;
            extPending.delete(msg.requestId);
            clearTimeout(entry.timer);
            if (msg.ok) {
                entry.resolve(msg.data);
            } else {
                entry.reject(new Error(msg.error || '本地代理扩展执行失败'));
            }
        }
    });

    window.postMessage({ source: 'xvideo-page', type: 'XVIDEO_EXT_PING' }, window.location.origin);
}

function extRequest(type, payload, onProgress = null, timeoutMs = 180000) {
    return new Promise((resolve, reject) => {
        const requestId = `xv_${Date.now()}_${++extReqSeq}`;
        const timer = setTimeout(() => {
            extPending.delete(requestId);
            reject(new Error('本地代理扩展响应超时，请刷新页面后重试'));
        }, timeoutMs);
        extPending.set(requestId, { resolve, reject, onProgress, timer });
        window.postMessage(
            { source: 'xvideo-page', type, requestId, ...payload },
            window.location.origin
        );
    });
}

function openExtensionModal(fromYouTube = false) {
    if (extReady && !fromYouTube) {
        showToast(`XVideo 本地代理扩展${extVersion ? ' v' + extVersion : ''}已连接，当前 100% 走本机代理`);
        return;
    }
    extensionModalDesc.textContent = fromYouTube
        ? '检测到 YouTube 视频链接。请先安装并启用 XVideo 本地代理扩展，刷新本页后即可 100% 走您本机的系统代理直接解析下载。'
        : '安装配套浏览器扩展后，YouTube 与 X 解析及下载将 100% 走您本机的系统代理流量，不经过服务器中转。';
    fallbackServerBtn.style.display = fromYouTube ? 'inline-flex' : 'none';
    extensionModal.style.display = 'flex';
}

function hideExtensionModal() {
    extensionModal.style.display = 'none';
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

async function handleFetch(forceServer = false) {
    if (isLoading) return;

    const url = urlInput.value.trim();
    if (!url) {
        showError('请输入 X / Twitter 推文或 YouTube 视频链接');
        return;
    }
    const platform = detectClientPlatform(url);
    if (!platform) {
        showError('请输入有效的 X 推文链接（含 /status/）或 YouTube 视频链接');
        return;
    }

    // 未安装扩展且用户输入 YouTube 链接时，弹出液态玻璃引导弹窗直接下载扩展
    if (!extReady && platform === 'youtube' && !forceServer) {
        pendingYouTubeUrl = url;
        hideError();
        openExtensionModal(true);
        return;
    }

    const controller = new AbortController();
    // 给后端留出返回错误详情的时间。该时限仅用于解析，不影响文件下载。
    const timer = setTimeout(() => controller.abort(), platform === 'youtube' ? 45_000 : 90_000);
    setLoading(true);
    hideError();
    hideResult();

    try {
        let data;
        if (extReady && !forceServer) {
            data = await extRequest('XVIDEO_EXT_EXTRACT', { url, platform }, null, 45_000);
        } else {
            const response = await fetch(`/extract?url=${encodeURIComponent(url)}`, { signal: controller.signal });
            data = await response.json().catch(() => ({}));

            if (!response.ok) {
                throw new Error(data.error || (response.status === 504 ? '解析超时，请稍后重试' : '解析失败'));
            }
            if (!data.success) {
                throw new Error('未能提取到媒体内容');
            }
        }

        const histTitle = (data.tweet?.title || data.tweet?.raw_text || data.tweet?.author_name || '媒体记录').split('\n')[0];
        saveHistory(url, histTitle);
        renderFullResult(data);
    } catch (err) {
        showError(controller.signal.aborted ? '解析超时，请检查本地服务和代理连接后重试' :
            (err.message || '网络请求失败，请稍后重试'));
    } finally {
        clearTimeout(timer);
        setLoading(false);
    }
}

function detectClientPlatform(url) {
    try {
        const urlObj = new URL(url);
        if (!['http:', 'https:'].includes(urlObj.protocol)) return null;
        const host = urlObj.hostname.toLowerCase();

        if (X_DOMAINS.includes(host) && /\/status\/[0-9]+(?:\/|$)/.test(urlObj.pathname)) {
            return 'x';
        }

        if (YOUTUBE_DOMAINS.includes(host)) {
            const parts = urlObj.pathname.split('/').filter(Boolean);
            let vid = '';
            if (host === 'youtu.be' || host === 'www.youtu.be') {
                vid = parts[0] || '';
            } else if (parts.length > 0) {
                const first = parts[0].toLowerCase();
                if (first === 'watch') {
                    vid = urlObj.searchParams.get('v') || '';
                } else if (['shorts', 'live', 'embed', 'v'].includes(first) && parts[1]) {
                    vid = parts[1];
                }
            } else {
                vid = urlObj.searchParams.get('v') || '';
            }
            if (YOUTUBE_ID_RE.test(vid)) {
                return 'youtube';
            }
        }
        return null;
    } catch {
        return null;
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
    renderGeneration += 1;
    const gen = renderGeneration;

    currentPlatform = data.platform || 'x';
    currentTweet = data.tweet;
    currentMedia = Array.isArray(data.media) ? data.media : [];
    mediaDownloads = [];
    isBatchDownloading = false;
    downloadAllBtn.disabled = false;

    // 1. 作者 / 频道信息
    tweetAuthorName.textContent = currentTweet.author_name || (currentPlatform === 'youtube' ? 'YouTube 频道' : 'X 推文');
    tweetAuthorHandle.textContent = currentTweet.author_handle ? `@${currentTweet.author_handle}` : '';

    if (currentTweet.author_avatar) {
        tweetAvatar.onload = () => { tweetAvatar.style.display = 'block'; };
        tweetAvatar.onerror = () => { tweetAvatar.style.display = 'none'; };
        tweetAvatar.src = currentTweet.author_avatar;
    } else {
        tweetAvatar.style.display = 'none';
        tweetAvatar.removeAttribute('src');
    }

    // 2. 原格式正文 / YouTube 标题与简介
    const raw = (currentTweet.raw_text || '').trim();
    if (raw) {
        tweetRawText.textContent = raw;
        tweetRawText.style.display = 'block';
    } else {
        tweetRawText.style.display = 'none';
    }

    // 3. 右上角统计徽章
    if (currentPlatform === 'youtube') {
        const firstDur = currentMedia[0]?.duration ? formatDuration(currentMedia[0].duration) : '';
        const viewsText = currentTweet.view_count ? formatViewCount(currentTweet.view_count) : '';
        mediaSummaryBadge.textContent = ['YouTube', firstDur, viewsText].filter(Boolean).join(' · ');
    } else {
        const vCount = currentMedia.filter((m) => m.kind === 'video').length;
        const gCount = currentMedia.filter((m) => m.kind === 'gif').length;
        const pCount = currentMedia.filter((m) => m.kind === 'photo').length;
        const summaryParts = [];
        if (vCount) summaryParts.push(`${vCount} 视频`);
        if (gCount) summaryParts.push(`${gCount} 实况动图`);
        if (pCount) summaryParts.push(`${pCount} 原图`);
        mediaSummaryBadge.textContent = summaryParts.join(' · ') || '纯文字推文';
    }

    // 4. 渲染统一全媒体画廊
    mediaGallery.textContent = '';
    mediaGallery.classList.toggle('single-item', currentMedia.length === 1);

    currentMedia.forEach((item) => {
        const { tileEl, startDownload } = createMediaTile(item, gen);
        mediaGallery.appendChild(tileEl);
        mediaDownloads.push(startDownload);
    });

    // 5. 底部操作栏按平台自适应文案
    if (currentPlatform !== 'youtube' && currentMedia.length >= 2) {
        downloadAllBtn.style.display = 'inline-flex';
        downloadAllLabel.textContent = `下载全部 (${currentMedia.length})`;
    } else {
        downloadAllBtn.style.display = 'none';
    }
    copyAllLinksBtn.style.display = currentMedia.length > 0 ? 'inline-flex' : 'none';
    if (currentPlatform === 'youtube') {
        copyAllLinksLabel.textContent = '复制视频链接';
        copyRawTextLabel.textContent = '复制视频信息';
    } else {
        copyAllLinksLabel.textContent = currentMedia.length > 1 ? '复制全部直链' : '复制直链';
        copyRawTextLabel.textContent = '复制推文原格式';
    }

    openResultDrawer();
}

function getKindMeta(kind, isYouTube = false) {
    if (isYouTube) return { badge: 'YouTube 视频', action: '流式下载 MP4' };
    if (kind === 'gif') return { badge: '实况动图', action: '下载实况 MP4' };
    if (kind === 'photo') return { badge: '高清原图', action: '下载原图' };
    return { badge: '高清视频', action: '流式下载 MP4' };
}

function createMediaTile(item, gen) {
    const isYouTube = item.platform === 'youtube';
    const meta = getKindMeta(item.kind, isYouTube);
    const tile = document.createElement('div');
    tile.className = 'media-tile';

    const formats = isYouTube && Array.isArray(item.formats) && item.formats.length > 0
        ? item.formats
        : null;
    let selectedFormat = formats ? formats[0] : null;
    let idleActionLabel = meta.action;

    // 封面请求失败时显示媒体类型图标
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

    // 底部按钮区：（YouTube 画质胶囊）+ Star Border 页内流式下载（带 Status Mark）+ 复制链接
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
            <span class="dl-label">${idleActionLabel}</span>
        </span>
    `;

    const statusMark = dlBtn.querySelector('.status-mark');
    const progressArc = dlBtn.querySelector('.sm-arc');
    const dlLabel = dlBtn.querySelector('.dl-label');
    let downloading = false;
    let resetTimer = null;
    let formatTriggerBtn = null;

    function syncSelectedFormatMeta() {
        if (!selectedFormat) return;
        const isAudio = selectedFormat.kind === 'audio';
        kindBadge.textContent = isAudio ? 'YouTube 音频' : 'YouTube 视频';
        const sizeText = selectedFormat.filesize ? `~${formatFileSize(selectedFormat.filesize)}` : '';
        if (isAudio) {
            const extUpper = (selectedFormat.ext || 'm4a').toUpperCase();
            resBadge.textContent = [extUpper, sizeText].filter(Boolean).join(' · ');
            idleActionLabel = `提取下载 ${extUpper}`;
        } else {
            const w = selectedFormat.width || item.width;
            const h = selectedFormat.height || item.height;
            const dimText = w && h ? `${w} × ${h}` : '';
            resBadge.textContent = [dimText, sizeText].filter(Boolean).join(' · ');
            idleActionLabel = '流式下载 MP4';
        }
        if (!downloading && statusMark.getAttribute('data-state') === 'idle') {
            dlLabel.textContent = idleActionLabel;
        }
    }

    // 构建 YouTube 专属微型液态胶囊画质选择器
    if (formats) {
        const picker = document.createElement('div');
        picker.className = 'ytb-format-picker';

        formatTriggerBtn = document.createElement('button');
        formatTriggerBtn.type = 'button';
        formatTriggerBtn.className = 'ytb-format-trigger cursor-target';
        formatTriggerBtn.setAttribute('aria-haspopup', 'listbox');
        formatTriggerBtn.setAttribute('aria-expanded', 'false');
        formatTriggerBtn.title = '选择下载画质或纯音频格式';

        const triggerText = document.createElement('span');
        triggerText.textContent = selectedFormat.short_label || '最佳画质';

        const chevron = document.createElement('span');
        chevron.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>';
        chevron.style.display = 'grid';

        formatTriggerBtn.append(triggerText, chevron);

        const menu = document.createElement('div');
        menu.className = 'ytb-format-menu';
        menu.setAttribute('role', 'listbox');

        const optionEls = [];
        formats.forEach((fmt) => {
            const optBtn = document.createElement('button');
            optBtn.type = 'button';
            optBtn.className = `ytb-format-option cursor-target${fmt.id === selectedFormat.id ? ' is-active' : ''}`;
            optBtn.setAttribute('role', 'option');

            const labelSpan = document.createElement('span');
            labelSpan.textContent = fmt.label;

            const dotSpan = document.createElement('span');
            dotSpan.className = 'ytb-format-check';

            optBtn.append(labelSpan, dotSpan);
            optBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                selectedFormat = fmt;
                triggerText.textContent = fmt.short_label || fmt.label;
                optionEls.forEach((el) => el.classList.toggle('is-active', el === optBtn));
                closeFormatMenus();
                syncSelectedFormatMeta();
            });
            optionEls.push(optBtn);
            menu.appendChild(optBtn);
        });

        formatTriggerBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            if (downloading) return;
            const willOpen = !picker.classList.contains('is-open');
            picker.classList.toggle('is-open', willOpen);
            formatTriggerBtn.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
        });

        picker.append(formatTriggerBtn, menu);
        actions.appendChild(picker);
        syncSelectedFormatMeta();
    }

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

    async function streamResponseToSave(resp, fallbackBase, fallbackExt) {
        if (!resp.ok) {
            const errText = await resp.text().catch(() => '');
            throw new Error(errText || `下载失败 (${resp.status})`);
        }

        const totalBytes = parseInt(resp.headers.get('Content-Length') || '0', 10);
        const filename = extractFilenameFromHeader(
            resp.headers.get('Content-Disposition'),
            fallbackBase,
            fallbackExt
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
                    const prefix = isYouTube ? '保存中' : '下载中';
                    setTileStatus('loading', `${prefix} ${Math.min(99, Math.round(ratio * 100))}%`, ratio);
                } else {
                    setTileStatus('loading', `传输中 ${(received / (1024 * 1024)).toFixed(1)} MB`, null);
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
        return filename;
    }

    async function startYouTubeProxyDownload() {
        setTileStatus('loading', '连接代理...', null);
        const formatId = selectedFormat ? selectedFormat.id : 'best';
        const targetExt = selectedFormat ? selectedFormat.ext : 'mp4';
        const isAudio = selectedFormat?.kind === 'audio';

        const startResp = await fetch('/api/ytb/download', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                url: currentTweet?.original_url || item.url,
                format_id: formatId,
            }),
        });
        const startData = await startResp.json().catch(() => ({}));
        if (!startResp.ok || !startData.task_id) {
            throw new Error(startData.error || '启动本地代理下载任务失败');
        }

        const taskId = startData.task_id;
        let pollFailures = 0;
        while (gen === renderGeneration) {
            await sleep(650 * (1 + pollFailures));
            if (gen !== renderGeneration) break;
            let stResp, st;
            try {
                stResp = await fetch('/api/ytb/status/' + taskId, { cache: 'no-store' });
                if (stResp.status >= 500) throw new Error();
                st = await stResp.json();
                if (stResp.ok && !st.status) throw new Error();
                pollFailures = 0;
            } catch {
                if (++pollFailures > 3) throw new Error('无法查询下载进度，请检查服务连接');
                setTileStatus('loading', '重新查询进度…');
                continue;
            }
            if (!stResp.ok) {
                throw new Error(st.error || '查询下载进度失败');
            }

            if (st.status === 'error') {
                throw new Error(st.error || 'YouTube 下载失败');
            }
            if (st.status === 'completed') {
                break;
            }

            const pct = Math.max(0, Math.min(99, Number(st.percent || 0)));
            const spd = st.speed ? ` · ${st.speed}` : '';

            if (st.phase === 'downloading_video') {
                setTileStatus('loading', `拉取视频 ${Math.round(pct)}%${spd}`, (pct / 100) * 0.84);
            } else if (st.phase === 'downloading_audio') {
                if (isAudio) {
                    setTileStatus('loading', `拉取音频 ${Math.round(pct)}%${spd}`, pct / 100);
                } else {
                    setTileStatus('loading', `拉取音频 ${Math.round(pct)}%`, 0.84 + (pct / 100) * 0.14);
                }
            } else if (st.phase === 'merging') {
                setTileStatus('loading', '合并音视频...', null);
            } else if (st.phase === 'extracting_audio') {
                setTileStatus('loading', '提取 MP3...', null);
            } else if (st.phase === 'retrying') {
                setTileStatus('loading', '正在重试下载…', null);
            } else {
                setTileStatus('loading', '解析轨道...', null);
            }
        }

        if (gen !== renderGeneration) {
            throw new Error('已取消旧任务');
        }

        const fileResp = await fetch(`/api/ytb/file/${taskId}`);
        return streamResponseToSave(
            fileResp,
            currentTweet?.title || currentTweet?.author_name || 'youtube_video',
            targetExt
        );
    }

    async function startExtensionDownload() {
        const targetUrl = isYouTube ? (selectedFormat?.direct_url || item.direct_url) : (item.direct_url || item.url);
        const audioUrl = isYouTube ? (selectedFormat?.audio_url || '') : '';
        const ext = isYouTube ? (selectedFormat?.ext || 'mp4') : (item.ext || 'mp4');
        const baseTitle = isYouTube
            ? (currentTweet?.title || currentTweet?.author_name || 'youtube_video')
            : `${currentTweet?.author_handle || 'xvideo'}_${item.index + 1}`;
        const safeBase = String(baseTitle).replace(/[\\/:*?"<>|\r\n]+/g, ' ').trim().slice(0, 56) || 'xvideo';
        const filename = `${safeBase}.${ext}`;

        setTileStatus('loading', '本机代理连接中...', null);
        const res = await extRequest(
            'XVIDEO_EXT_DOWNLOAD',
            { url: targetUrl, audioUrl, filename },
            (prog) => {
                if (gen !== renderGeneration) return;
                const pct = Math.max(0, Math.min(99, Number(prog.percent || 0)));
                const spd = prog.speed ? ` · ${prog.speed}` : '';
                if (prog.phase === 'downloading_video') {
                    setTileStatus('loading', `拉取视频 ${Math.round(pct)}%${spd}`, (pct / 100) * 0.84);
                } else if (prog.phase === 'downloading_audio') {
                    setTileStatus('loading', `拉取音频 ${Math.round(pct)}%`, 0.84 + (pct / 100) * 0.14);
                } else if (prog.phase === 'merging') {
                    setTileStatus('loading', '无损合轨中...', null);
                } else if (prog.phase === 'downloading') {
                    setTileStatus('loading', `下载中 ${Math.round(pct)}%${spd}`, pct > 0 ? pct / 100 : null);
                }
            },
            600_000
        );
        return res?.filename || filename;
    }

    async function startDownload() {
        if (downloading) return false;
        downloading = true;
        dlBtn.disabled = true;
        if (formatTriggerBtn) formatTriggerBtn.disabled = true;

        try {
            let filename;
            if (extReady && item.via_extension) {
                filename = await startExtensionDownload();
            } else if (isYouTube) {
                filename = await startYouTubeProxyDownload();
            } else {
                setTileStatus('loading', '连接中...', null);
                const resp = await fetch(item.download_url);
                filename = await streamResponseToSave(
                    resp,
                    `${currentTweet?.author_handle || 'xvideo'}_${item.index + 1}`,
                    item.ext
                );
            }

            setTileStatus('success', '已保存');
            showToast(`已保存：${filename}`);
            resetTimer = setTimeout(() => setTileStatus('idle', idleActionLabel), 3000);
            return true;
        } catch (err) {
            if (gen === renderGeneration) {
                setTileStatus('error', '下载失败');
                showToast(err.message || '下载失败，请稍后重试');
                resetTimer = setTimeout(() => setTileStatus('idle', idleActionLabel), 2600);
            }
            return false;
        } finally {
            downloading = false;
            dlBtn.disabled = false;
            if (formatTriggerBtn) formatTriggerBtn.disabled = false;
        }
    }

    dlBtn.addEventListener('click', startDownload);

    const copyBtn = document.createElement('button');
    copyBtn.type = 'button';
    copyBtn.className = 'media-tile-copy cursor-target';
    copyBtn.title = isYouTube ? '复制该视频链接' : '复制该媒体直链';
    copyBtn.setAttribute('aria-label', copyBtn.title);
    copyBtn.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1"/></svg>';
    copyBtn.addEventListener('click', async () => {
        if (!item.url) return;
        try {
            await navigator.clipboard.writeText(item.url);
            showToast(isYouTube ? '已复制 YouTube 视频链接' : `已复制第 ${item.index + 1} 项直链`);
        } catch {
            showToast('复制失败');
        }
    });

    actions.append(dlBtn, copyBtn);
    tile.append(preview, actions);

    return { tileEl: tile, startDownload };
}

async function handleDownloadAll() {
    if (isBatchDownloading || !mediaDownloads.length) return;
    isBatchDownloading = true;
    downloadAllBtn.disabled = true;

    const generation = renderGeneration;
    let okCount = 0;
    for (let i = 0; i < mediaDownloads.length; i++) {
        downloadAllLabel.textContent = `正在保存 (${i + 1}/${mediaDownloads.length})...`;
        const ok = await mediaDownloads[i]();
        if (generation !== renderGeneration) return;
        if (ok) okCount++;
    }

    downloadAllLabel.textContent = `已完成 (${okCount}/${mediaDownloads.length})`;
    showToast(`批量保存完成，可点击「复制推文原格式」复制文案`);
    setTimeout(() => {
        if (generation !== renderGeneration) return;
        downloadAllLabel.textContent = `下载全部 (${mediaDownloads.length})`;
        downloadAllBtn.disabled = false;
        isBatchDownloading = false;
    }, 2400);
}

async function handleCopyRawTweet() {
    if (!currentTweet) return;
    const isYtb = currentPlatform === 'youtube';
    const idleLabel = isYtb ? '复制视频信息' : '复制推文原格式';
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
        showToast('无可复制的内容');
        return;
    }

    try {
        await navigator.clipboard.writeText(formatted);
        copyRawTextLabel.textContent = '已复制';
        showToast(isYtb ? '视频标题与简介已复制到剪贴板' : '推文原格式内容已复制到剪贴板');
        setTimeout(() => {
            copyRawTextLabel.textContent = idleLabel;
        }, 2000);
    } catch {
        showToast('复制失败，请手动选中复制');
    }
}

async function handleCopyAllLinks() {
    const links = currentMedia.map((m) => m.url).filter(Boolean);
    if (!links.length) return;
    const isYtb = currentPlatform === 'youtube';
    const idleLabel = isYtb ? '复制视频链接' : (links.length > 1 ? '复制全部直链' : '复制直链');
    try {
        await navigator.clipboard.writeText(links.join('\n'));
        copyAllLinksLabel.textContent = '已复制';
        showToast(isYtb ? '已复制 YouTube 视频链接' : `已复制 ${links.length} 条媒体直链`);
        setTimeout(() => {
            copyAllLinksLabel.textContent = idleLabel;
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
    const hrs = Math.floor(totalSecs / 3600);
    const mins = Math.floor((totalSecs % 3600) / 60);
    const secs = totalSecs % 60;
    if (hrs > 0) {
        return `${hrs}:${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
    }
    if (mins === 0) return `${secs}s`;
    return `${mins}:${String(secs).padStart(2, '0')}`;
}

function formatFileSize(bytes) {
    if (!bytes || bytes <= 0) return '';
    if (bytes >= 1024 * 1024 * 1024) {
        return `${(bytes / (1024 ** 3)).toFixed(2)} GB`;
    }
    if (bytes >= 1024 * 1024) {
        return `${(bytes / (1024 ** 2)).toFixed(1)} MB`;
    }
    return `${Math.round(bytes / 1024)} KB`;
}

function formatViewCount(views) {
    if (!views || views <= 0) return '';
    if (views >= 100000000) return `${(views / 100000000).toFixed(1)}亿观看`;
    if (views >= 10000) return `${(views / 10000).toFixed(1)}万观看`;
    return `${views}观看`;
}

function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

init();
