// XVideo Helper — MV3 Service Worker（100% 走用户本机系统代理与浏览器环境，零服务器流量）
import { remuxMp4VideoAndAudio } from './mp4-remuxer.js';

const MAX_IN_MEMORY_MUX_BYTES = 350 * 1024 * 1024; // 350MB 以内支持纯前端无损合轨，超大文件自动分轨原生落盘

const TIER_NAMES = {
    2160: '2160p 4K',
    1440: '1440p 2K',
    1080: '1080p HD',
    720: '720p HD',
    480: '480p',
    360: '360p',
    240: '240p',
};
const STANDARD_TIERS = [2160, 1440, 1080, 720, 480, 360, 240];

function formatBytes(size) {
    if (!size || size <= 0) return '';
    if (size >= 1024 ** 3) return `${(size / 1024 ** 3).toFixed(2)} GB`;
    if (size >= 1024 ** 2) return `${(size / 1024 ** 2).toFixed(1)} MB`;
    if (size >= 1024) return `${Math.round(size / 1024)} KB`;
    return `${Math.round(size)} B`;
}

function formatSpeed(bps) {
    if (!bps || bps <= 0) return '';
    if (bps >= 1024 ** 2) return `${(bps / 1024 ** 2).toFixed(1)} MB/s`;
    if (bps >= 1024) return `${Math.round(bps / 1024)} KB/s`;
    return `${Math.round(bps)} B/s`;
}

function sanitizeFilename(name, ext = 'mp4') {
    const clean = (name || 'xvideo')
        .replace(/[\\/:*?"<>|\r\n]+/g, ' ')
        .replace(/\s+/g, ' ')
        .trim()
        .slice(0, 64) || 'xvideo';
    if (clean.toLowerCase().endsWith(`.${ext.toLowerCase()}`)) {
        return clean;
    }
    return `${clean}.${ext}`;
}

function extractTweetId(url) {
    const m = String(url || '').match(/\/status\/(\d+)/);
    return m ? m[1] : null;
}

function extractYouTubeId(url) {
    try {
        const u = new URL(url);
        const host = u.hostname.toLowerCase();
        const parts = u.pathname.split('/').filter(Boolean);
        let vid = '';
        if (host === 'youtu.be' || host === 'www.youtu.be') {
            vid = parts[0] || '';
        } else if (parts[0] === 'watch') {
            vid = u.searchParams.get('v') || '';
        } else if (['shorts', 'live', 'embed', 'v'].includes(parts[0]) && parts[1]) {
            vid = parts[1];
        } else {
            vid = u.searchParams.get('v') || '';
        }
        return /^[A-Za-z0-9_-]{11}$/.test(vid) ? vid : null;
    } catch {
        return null;
    }
}

function inferPhotoExt(photoUrl) {
    try {
        const u = new URL(photoUrl);
        const fmt = (u.searchParams.get('format') || '').toLowerCase();
        if (['png', 'webp', 'jpg', 'jpeg'].includes(fmt)) {
            return fmt === 'jpeg' ? 'jpg' : fmt;
        }
        const m = u.pathname.match(/\.([a-zA-Z0-9]+)$/);
        if (m && ['png', 'webp', 'jpg', 'jpeg'].includes(m[1].toLowerCase())) {
            return m[1].toLowerCase() === 'jpeg' ? 'jpg' : m[1].toLowerCase();
        }
    } catch {
        // ignore
    }
    return 'jpg';
}

function extractBalancedJson(html, marker) {
    const idx = html.indexOf(marker);
    if (idx === -1) return null;
    const start = html.indexOf('{', idx + marker.length);
    if (start === -1) return null;
    let depth = 0;
    let inStr = false;
    let escaped = false;
    for (let i = start; i < html.length; i++) {
        const ch = html[i];
        if (inStr) {
            if (escaped) {
                escaped = false;
            } else if (ch === '\\') {
                escaped = true;
            } else if (ch === '"') {
                inStr = false;
            }
            continue;
        }
        if (ch === '"') {
            inStr = true;
        } else if (ch === '{') {
            depth++;
        } else if (ch === '}') {
            depth--;
            if (depth === 0) {
                try {
                    return JSON.parse(html.slice(start, i + 1));
                } catch {
                    return null;
                }
            }
        }
    }
    return null;
}

function resolveTier(width, height) {
    const shortEdge = width > 0 && height > 0 ? Math.min(width, height) : (height || width || 0);
    if (shortEdge <= 0) return 0;
    for (const tier of STANDARD_TIERS) {
        if (Math.abs(shortEdge - tier) <= Math.max(28, Math.floor(tier * 0.08))) {
            return tier;
        }
    }
    for (const tier of STANDARD_TIERS) {
        if (shortEdge >= tier) return tier;
    }
    return shortEdge;
}

function estimateStreamBytes(fmt, durationSec) {
    const cl = parseInt(fmt.contentLength || '0', 10);
    if (cl > 0) return cl;
    const bps = Number(fmt.averageBitrate || fmt.bitrate || 0);
    if (bps > 0 && durationSec > 0) {
        return Math.round((bps / 8) * durationSec);
    }
    return 0;
}

async function fetchDataUrl(imageUrl) {
    if (!imageUrl) return '';
    try {
        const resp = await fetch(imageUrl, { credentials: 'omit' });
        if (!resp.ok) return '';
        const buf = await resp.arrayBuffer();
        if (buf.byteLength > 10 * 1024 * 1024) return '';
        const mime = resp.headers.get('content-type') || 'image/jpeg';
        const bytes = new Uint8Array(buf);
        let binary = '';
        const chunk = 0x8000;
        for (let i = 0; i < bytes.length; i += chunk) {
            binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
        }
        return `data:${mime};base64,${btoa(binary)}`;
    } catch {
        return '';
    }
}

async function extractXViaExtension(url) {
    const tweetId = extractTweetId(url);
    if (!tweetId) {
        throw new Error('无效的 X / Twitter 推文链接');
    }
    const resp = await fetch(`https://api.fxtwitter.com/i/status/${tweetId}`, {
        headers: { Accept: 'application/json' },
    });
    if (!resp.ok) {
        throw new Error(`FxTwitter 返回状态码 ${resp.status}，请确认本机代理可访问 X`);
    }
    const payload = await resp.json();
    const tweet = payload?.tweet;
    if (!tweet) {
        throw new Error('未找到推文内容（可能已删除或为私密推文）');
    }

    const author = tweet.author || {};
    const rawText = (typeof tweet.raw_text === 'object' ? tweet.raw_text?.text : null) || tweet.text || '';
    const mediaObj = tweet.media || {};
    let rawMedia = mediaObj.all || [];
    if (!rawMedia.length) {
        rawMedia = [...(mediaObj.videos || []), ...(mediaObj.photos || [])];
    }

    const media = [];
    for (let idx = 0; idx < rawMedia.length; idx++) {
        const m = rawMedia[idx];
        const mType = String(m.type || '').toLowerCase();
        if (mType === 'video' || mType === 'gif') {
            const mp4s = (m.variants || []).filter((v) => v.content_type === 'video/mp4' && v.url);
            const bestUrl = mp4s.length
                ? mp4s.reduce((a, b) => (Number(b.bitrate || 0) > Number(a.bitrate || 0) ? b : a)).url
                : (m.url || '');
            media.push({
                index: idx,
                kind: mType === 'gif' ? 'gif' : 'video',
                platform: 'x',
                url: bestUrl,
                direct_url: bestUrl,
                thumbnail: await fetchDataUrl(m.thumbnail_url || ''),
                width: Number(m.width || 0),
                height: Number(m.height || 0),
                duration: Number(m.duration || 0),
                ext: 'mp4',
                via_extension: true,
            });
        } else if (mType === 'photo') {
            let photoUrl = m.url || '';
            if (photoUrl.includes('pbs.twimg.com') && !photoUrl.includes('name=')) {
                photoUrl += (photoUrl.includes('?') ? '&' : '?') + 'name=orig';
            }
            media.push({
                index: idx,
                kind: 'photo',
                platform: 'x',
                url: photoUrl,
                direct_url: photoUrl,
                thumbnail: await fetchDataUrl(m.url || photoUrl),
                width: Number(m.width || 0),
                height: Number(m.height || 0),
                duration: 0,
                ext: inferPhotoExt(photoUrl),
                via_extension: true,
            });
        }
    }

    const kinds = new Set(media.map((m) => m.kind));
    let type = 'text';
    if (kinds.size > 1) type = 'mixed';
    else if (kinds.has('photo')) type = 'photos';
    else if (media.length) type = 'video';

    return {
        success: true,
        platform: 'x',
        via_extension: true,
        type,
        original_url: url,
        tweet: {
            id: tweetId,
            author_name: author.name || '',
            author_handle: author.screen_name || '',
            author_avatar: await fetchDataUrl(author.avatar_url || ''),
            created_at: tweet.created_at || '',
            raw_text: rawText,
            original_url: url,
        },
        media,
    };
}

async function fetchYouTubePlayerResponse(videoId) {
    // 1. 先通过用户已登录/带代理的浏览器会话抓取播放页，提取 ytInitialPlayerResponse 与 visitorData
    const watchResp = await fetch(`https://www.youtube.com/watch?v=${videoId}&hl=zh-CN`, {
        credentials: 'include',
    });
    if (!watchResp.ok) {
        throw new Error(`无法连接 YouTube (${watchResp.status})，请检查本机系统代理`);
    }
    const html = await watchResp.text();
    const initialPlayer =
        extractBalancedJson(html, 'var ytInitialPlayerResponse =') ||
        extractBalancedJson(html, 'ytInitialPlayerResponse =');

    const visitorMatch = html.match(/"VISITOR_DATA":"([^"]+)"/);
    const visitorData = visitorMatch ? visitorMatch[1] : undefined;

    const hasDirectUrls = (pr) => {
        const sd = pr?.streamingData;
        if (!sd) return false;
        const all = [...(sd.formats || []), ...(sd.adaptiveFormats || [])];
        return all.some((f) => typeof f.url === 'string' && f.url.startsWith('http'));
    };

    if (initialPlayer && hasDirectUrls(initialPlayer)) {
        return initialPlayer;
    }

    // 2. 若网页端流使用 signatureCipher，调用 InnerTube ANDROID_VR（带本机 visitorData）直接拿免解密直链
    const clients = [
        {
            clientName: 'ANDROID_VR',
            clientVersion: '1.60.19',
            androidSdkVersion: 32,
            hl: 'zh-CN',
            visitorData,
        },
        {
            clientName: 'IOS',
            clientVersion: '20.10.4',
            deviceMake: 'Apple',
            deviceModel: 'iPhone16,2',
            hl: 'zh-CN',
            visitorData,
        },
    ];

    for (const client of clients) {
        try {
            const apiResp = await fetch('https://www.youtube.com/youtubei/v1/player?prettyPrint=false', {
                method: 'POST',
                credentials: 'include',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    videoId,
                    context: { client },
                    contentCheckOk: true,
                    racyCheckOk: true,
                }),
            });
            if (!apiResp.ok) continue;
            const pr = await apiResp.json();
            if (pr?.playabilityStatus?.status === 'OK' && hasDirectUrls(pr)) {
                return pr;
            }
        } catch {
            // try next client
        }
    }

    if (initialPlayer) {
        const status = initialPlayer?.playabilityStatus?.status;
        const reason = initialPlayer?.playabilityStatus?.reason;
        if (status && status !== 'OK') {
            throw new Error(reason || '该 YouTube 视频暂不可播放或需要登录');
        }
        return initialPlayer;
    }

    throw new Error('未能提取 YouTube 播放信息，请确认浏览器已登录 YouTube 且代理正常');
}

async function extractYouTubeViaExtension(url) {
    const videoId = extractYouTubeId(url);
    if (!videoId) {
        throw new Error('无效的 YouTube 视频链接');
    }

    const pr = await fetchYouTubePlayerResponse(videoId);
    const details = pr.videoDetails || {};
    const sd = pr.streamingData || {};
    const duration = Number(details.lengthSeconds || 0);
    const title = (details.title || 'YouTube 视频').trim();
    const author = (details.author || 'YouTube').trim();
    const description = (details.shortDescription || '').trim();
    const viewCount = Number(details.viewCount || 0);

    const thumbs = details.thumbnail?.thumbnails || [];
    const rawThumb = thumbs.length ? thumbs[thumbs.length - 1].url : `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg`;

    const directMuxed = (sd.formats || []).filter((f) => typeof f.url === 'string' && f.url.startsWith('http'));
    const directAdaptive = (sd.adaptiveFormats || []).filter((f) => typeof f.url === 'string' && f.url.startsWith('http'));

    // 选出最优 M4A 音频轨（mp4a / audio/mp4）
    const m4aAudios = directAdaptive.filter((f) => String(f.mimeType || '').startsWith('audio/mp4'));
    const bestAudio = m4aAudios.length
        ? m4aAudios.reduce((a, b) => (Number(b.bitrate || 0) > Number(a.bitrate || 0) ? b : a))
        : null;
    const bestAudioSize = bestAudio ? estimateStreamBytes(bestAudio, duration) : 0;

    // 整理各清晰度档位（优先单文件渐进式 MP4，高清档位使用 MP4 视频轨 + M4A 音频轨本地无损合轨）
    const tierMap = new Map();

    // 先放入自带音频的渐进式 MP4（直接原生落盘，最快最稳）
    for (const f of directMuxed) {
        const mime = String(f.mimeType || '');
        if (!mime.startsWith('video/mp4')) continue;
        const w = Number(f.width || 0);
        const h = Number(f.height || 0);
        const tier = resolveTier(w, h);
        if (tier < 240) continue;
        const size = estimateStreamBytes(f, duration);
        tierMap.set(tier, {
            id: `${tier}p`,
            tier,
            kind: 'video',
            ext: 'mp4',
            width: w,
            height: h,
            fps: Number(f.fps || 0),
            filesize: size,
            direct_url: f.url,
            audio_url: '',
            muxed: true,
        });
    }

    // 再补充更高清晰度的 MP4 视频轨（需搭配 M4A 音频轨在扩展内无损合轨）
    if (bestAudio) {
        const mp4Videos = directAdaptive.filter((f) => String(f.mimeType || '').startsWith('video/mp4'));
        for (const f of mp4Videos) {
            const w = Number(f.width || 0);
            const h = Number(f.height || 0);
            const tier = resolveTier(w, h);
            if (tier < 240) continue;
            const existing = tierMap.get(tier);
            if (existing && existing.muxed) continue;

            const mime = String(f.mimeType || '').toLowerCase();
            const isH264 = mime.includes('avc1');
            const vSize = estimateStreamBytes(f, duration);
            const totalSize = vSize + bestAudioSize;
            const rank = (isH264 && tier <= 1080 ? 1e12 : 0) + Number(f.fps || 0) * 1e9 + Number(f.bitrate || 0);

            if (!existing || rank > (existing._rank || 0)) {
                tierMap.set(tier, {
                    id: `${tier}p`,
                    tier,
                    kind: 'video',
                    ext: 'mp4',
                    width: w,
                    height: h,
                    fps: Number(f.fps || 0),
                    filesize: totalSize,
                    direct_url: f.url,
                    audio_url: bestAudio.url,
                    muxed: false,
                    _rank: rank,
                });
            }
        }
    }

    const sortedTiers = Array.from(tierMap.values()).sort((a, b) => b.tier - a.tier);
    const curated = [];

    // 1. 顶部「最佳画质」：优先选可本地无损合轨的最高清晰度（若超过内存上限则优先自带音频最高清晰度）
    const bestCandidate =
        sortedTiers.find((t) => t.muxed || t.filesize <= MAX_IN_MEMORY_MUX_BYTES) || sortedTiers[0];

    if (bestCandidate) {
        const tName = TIER_NAMES[bestCandidate.tier] || `${bestCandidate.tier}p`;
        const sizeTag = bestCandidate.filesize > 0 ? ` (~${formatBytes(bestCandidate.filesize)})` : '';
        curated.push({
            id: 'best',
            label: `最佳画质 · ${tName}${sizeTag}`,
            short_label: `最佳 (${tName})`,
            kind: 'video',
            ext: 'mp4',
            width: bestCandidate.width,
            height: bestCandidate.height,
            fps: bestCandidate.fps,
            filesize: bestCandidate.filesize,
            direct_url: bestCandidate.direct_url,
            audio_url: bestCandidate.audio_url,
        });
    }

    for (const item of sortedTiers) {
        const tName = TIER_NAMES[item.tier] || `${item.tier}p`;
        const fpsTag = item.fps >= 50 ? ` ${item.fps}fps` : '';
        const sizeTag = item.filesize > 0 ? ` (~${formatBytes(item.filesize)})` : '';
        const modeTag = item.muxed ? '直下' : '无损合轨';
        curated.push({
            id: item.id,
            label: `${tName}${fpsTag} · MP4 ${modeTag}${sizeTag}`,
            short_label: `${tName}${fpsTag}`,
            kind: 'video',
            ext: 'mp4',
            width: item.width,
            height: item.height,
            fps: item.fps,
            filesize: item.filesize,
            direct_url: item.direct_url,
            audio_url: item.audio_url,
        });
    }

    if (bestAudio) {
        const sizeTag = bestAudioSize > 0 ? ` (~${formatBytes(bestAudioSize)})` : '';
        curated.push({
            id: 'audio_m4a',
            label: `仅音频 · M4A 原声直下${sizeTag}`,
            short_label: '音频 M4A',
            kind: 'audio',
            ext: 'm4a',
            width: 0,
            height: 0,
            fps: 0,
            filesize: bestAudioSize,
            direct_url: bestAudio.url,
            audio_url: '',
        });
    }

    if (!curated.length) {
        throw new Error('当前视频未返回浏览器直链格式，请刷新 YouTube 登录态后重试');
    }

    const textLines = [title];
    if (description && description !== title) {
        textLines.push('', description.slice(0, 800));
    }

    const primary = curated[0];
    return {
        success: true,
        platform: 'youtube',
        via_extension: true,
        type: 'video',
        original_url: url,
        tweet: {
            id: videoId,
            author_name: author,
            author_handle: '',
            author_avatar: '',
            created_at: '',
            raw_text: textLines.join('\n').trim(),
            title,
            view_count: viewCount,
            original_url: url,
        },
        formats: curated,
        media: [
            {
                index: 0,
                kind: 'video',
                platform: 'youtube',
                url: `https://www.youtube.com/watch?v=${videoId}`,
                direct_url: primary.direct_url,
                audio_url: primary.audio_url,
                thumbnail: await fetchDataUrl(rawThumb),
                width: primary.width,
                height: primary.height,
                duration,
                filesize: primary.filesize,
                ext: 'mp4',
                formats: curated,
                via_extension: true,
            },
        ],
    };
}

function pushProgress(tabId, requestId, payload) {
    if (!tabId) return;
    chrome.tabs.sendMessage(tabId, {
        source: 'xvideo-bg',
        type: 'DOWNLOAD_PROGRESS',
        requestId,
        ...payload,
    }).catch(() => {});
}

async function fetchStreamToBytes(url, onProgress) {
    const resp = await fetch(url, { credentials: 'include' });
    if (!resp.ok) {
        throw new Error(`上游媒体流返回 ${resp.status}`);
    }
    const total = parseInt(resp.headers.get('content-length') || '0', 10);
    if (!resp.body || !resp.body.getReader) {
        const buf = new Uint8Array(await resp.arrayBuffer());
        onProgress(buf.length, buf.length, 0);
        return buf;
    }
    const reader = resp.body.getReader();
    const chunks = [];
    let received = 0;
    let lastTime = Date.now();
    let lastBytes = 0;

    while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        chunks.push(value);
        received += value.byteLength;
        const now = Date.now();
        if (now - lastTime >= 350) {
            const bps = ((received - lastBytes) / ((now - lastTime) / 1000)) || 0;
            lastTime = now;
            lastBytes = received;
            onProgress(received, total, bps);
        }
    }
    onProgress(received, total || received, 0);

    const out = new Uint8Array(received);
    let offset = 0;
    for (const c of chunks) {
        out.set(c, offset);
        offset += c.byteLength;
    }
    return out;
}

function triggerChromeDownload(url, filename, tabId, requestId) {
    return new Promise((resolve, reject) => {
        chrome.downloads.download({ url, filename, saveAs: false }, (downloadId) => {
            if (chrome.runtime.lastError || !downloadId) {
                reject(new Error(chrome.runtime.lastError?.message || '触发浏览器下载失败'));
                return;
            }
            const startTime = Date.now();
            const timer = setInterval(() => {
                chrome.downloads.search({ id: downloadId }, (items) => {
                    const item = items && items[0];
                    if (!item) {
                        clearInterval(timer);
                        reject(new Error('下载记录已移除'));
                        return;
                    }
                    if (item.state === 'complete') {
                        clearInterval(timer);
                        pushProgress(tabId, requestId, { phase: 'completed', percent: 100 });
                        resolve({ filename });
                        return;
                    }
                    if (item.state === 'interrupted') {
                        clearInterval(timer);
                        reject(new Error(item.error || '浏览器下载中断'));
                        return;
                    }
                    const total = item.totalBytes > 0 ? item.totalBytes : 0;
                    const received = item.bytesReceived || 0;
                    const elapsed = Math.max(0.5, (Date.now() - startTime) / 1000);
                    const pct = total > 0 ? Math.min(99, (received / total) * 100) : 0;
                    pushProgress(tabId, requestId, {
                        phase: 'downloading',
                        percent: pct,
                        speed: formatSpeed(received / elapsed),
                        receivedBytes: received,
                        totalBytes: total,
                    });
                });
            }, 350);
        });
    });
}

async function incrementDownloadCount() {
    const stored = await chrome.storage.local.get({ downloadCount: 0 });
    await chrome.storage.local.set({ downloadCount: Number(stored.downloadCount || 0) + 1 });
}

function uint8ToBase64(bytes) {
    let binary = '';
    const chunkSize = 0x8000;
    for (let i = 0; i < bytes.length; i += chunkSize) {
        binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
    }
    return btoa(binary);
}

async function handleDownload(msg, tabId) {
    const { requestId, url, audioUrl, filename } = msg;
    if (!url) throw new Error('缺少下载地址');
    const safeName = sanitizeFilename(filename, filename.split('.').pop() || 'mp4');

    // 单轨文件（X 视频/原图、YouTube 渐进式 MP4、YouTube 纯音频 M4A）：直接原生下载落盘
    if (!audioUrl) {
        const res = await triggerChromeDownload(url, safeName, tabId, requestId);
        await incrementDownloadCount();
        return { ok: true, data: res };
    }

    // 双轨高清 MP4（视频轨 + M4A 音频轨）：先探测体积，超大文件自动分轨原生落盘防止浏览器 OOM
    pushProgress(tabId, requestId, { phase: 'downloading_video', percent: 2 });
    const vBytes = await fetchStreamToBytes(url, (rec, tot, bps) => {
        const pct = tot > 0 ? Math.min(99, (rec / tot) * 100) : 0;
        pushProgress(tabId, requestId, {
            phase: 'downloading_video',
            percent: pct,
            speed: formatSpeed(bps),
            receivedBytes: rec,
            totalBytes: tot,
        });
    });

    if (vBytes.byteLength > MAX_IN_MEMORY_MUX_BYTES) {
        // 超过 350MB 改用双文件原生下载，避免内存溢出
        await triggerChromeDownload(url, safeName.replace(/\.mp4$/i, '_video.mp4'), tabId, requestId);
        await triggerChromeDownload(audioUrl, safeName.replace(/\.mp4$/i, '_audio.m4a'), tabId, requestId);
        await incrementDownloadCount();
        return { ok: true, data: { filename: `${safeName} (视频+音频双轨)` } };
    }

    pushProgress(tabId, requestId, { phase: 'downloading_audio', percent: 5 });
    const aBytes = await fetchStreamToBytes(audioUrl, (rec, tot, bps) => {
        const pct = tot > 0 ? Math.min(99, (rec / tot) * 100) : 0;
        pushProgress(tabId, requestId, {
            phase: 'downloading_audio',
            percent: pct,
            speed: formatSpeed(bps),
            receivedBytes: rec,
            totalBytes: tot,
        });
    });

    pushProgress(tabId, requestId, { phase: 'merging', percent: 100 });
    try {
        const merged = remuxMp4VideoAndAudio(vBytes, aBytes);
        await incrementDownloadCount();
        return {
            ok: true,
            filename: safeName,
            mergedBase64: uint8ToBase64(merged),
        };
    } catch {
        // 若遇分片 fMP4 等特殊容器，自动回退为原生下载视频+音频双轨
        await triggerChromeDownload(url, safeName.replace(/\.mp4$/i, '_video.mp4'), tabId, requestId);
        await triggerChromeDownload(audioUrl, safeName.replace(/\.mp4$/i, '_audio.m4a'), tabId, requestId);
        await incrementDownloadCount();
        return { ok: true, data: { filename: `${safeName} (视频+音频双轨)` } };
    }
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
    if (!msg || !msg.type) return false;
    const tabId = sender?.tab?.id;

    if (msg.type === 'REGISTER_SITE') {
        chrome.storage.local.set({
            lastSiteOrigin: msg.origin || '',
            lastSiteUrl: msg.url || '',
            lastConnectedAt: Date.now(),
        });
        sendResponse({ ok: true });
        return false;
    }

    if (msg.type === 'EXTRACT') {
        (async () => {
            try {
                const data =
                    msg.platform === 'youtube'
                        ? await extractYouTubeViaExtension(msg.url)
                        : await extractXViaExtension(msg.url);
                sendResponse({ ok: true, data });
            } catch (err) {
                sendResponse({ ok: false, error: err?.message || '本地代理扩展解析失败' });
            }
        })();
        return true;
    }

    if (msg.type === 'DOWNLOAD') {
        (async () => {
            try {
                const result = await handleDownload(msg, tabId);
                sendResponse(result);
            } catch (err) {
                sendResponse({ ok: false, error: err?.message || '本地代理扩展下载失败' });
            }
        })();
        return true;
    }

    if (msg.type === 'FETCH_THUMB') {
        (async () => {
            const dataUrl = await fetchDataUrl(msg.url);
            sendResponse({ ok: Boolean(dataUrl), data: dataUrl });
        })();
        return true;
    }

    return false;
});
