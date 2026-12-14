// XVideo Helper — 页面桥接脚本（仅在含 <meta name="xvideo-app" content="1"> 的页面激活）

(function () {
    const marker = document.querySelector('meta[name="xvideo-app"][content="1"]');
    if (!marker) return;

    const EXT_VERSION = chrome.runtime.getManifest().version || '1.1.0';
    const PAGE_ORIGIN = window.location.origin;

    document.documentElement.setAttribute('data-xvideo-ext', 'ready');
    document.documentElement.setAttribute('data-xvideo-ext-version', EXT_VERSION);

    function postToPage(payload, transfer = []) {
        window.postMessage({ source: 'xvideo-ext', ...payload }, PAGE_ORIGIN, transfer);
    }

    // 主动向页面广播就绪信号，并通知后台记录当前连接站点
    postToPage({ type: 'XVIDEO_EXT_READY', version: EXT_VERSION });
    chrome.runtime.sendMessage({
        type: 'REGISTER_SITE',
        origin: PAGE_ORIGIN,
        url: window.location.href,
    }).catch(() => {});

    // 接收后台推送的下载进度
    chrome.runtime.onMessage.addListener((msg) => {
        if (!msg || msg.source !== 'xvideo-bg') return;
        if (msg.type === 'DOWNLOAD_PROGRESS') {
            postToPage({
                type: 'XVIDEO_EXT_PROGRESS',
                requestId: msg.requestId,
                phase: msg.phase,
                percent: msg.percent,
                speed: msg.speed || '',
                receivedBytes: msg.receivedBytes || 0,
                totalBytes: msg.totalBytes || 0,
            });
        }
    });

    // 接收页面请求并转发给 Service Worker
    window.addEventListener('message', (event) => {
        if (event.source !== window || event.origin !== PAGE_ORIGIN) return;
        const data = event.data;
        if (!data || data.source !== 'xvideo-page') return;

        if (data.type === 'XVIDEO_EXT_PING') {
            postToPage({ type: 'XVIDEO_EXT_READY', version: EXT_VERSION });
            return;
        }

        const requestId = data.requestId;
        if (!requestId) return;

        if (data.type === 'XVIDEO_EXT_EXTRACT') {
            chrome.runtime.sendMessage(
                { type: 'EXTRACT', requestId, url: data.url, platform: data.platform },
                (resp) => {
                    if (chrome.runtime.lastError) {
                        postToPage({
                            type: 'XVIDEO_EXT_RESPONSE',
                            requestId,
                            ok: false,
                            error: chrome.runtime.lastError.message || '扩展通信失败',
                        });
                        return;
                    }
                    postToPage({
                        type: 'XVIDEO_EXT_RESPONSE',
                        requestId,
                        ok: Boolean(resp && resp.ok),
                        data: resp?.data,
                        error: resp?.error,
                    });
                }
            );
            return;
        }

        if (data.type === 'XVIDEO_EXT_DOWNLOAD') {
            chrome.runtime.sendMessage(
                {
                    type: 'DOWNLOAD',
                    requestId,
                    url: data.url,
                    audioUrl: data.audioUrl || '',
                    filename: data.filename || 'video.mp4',
                    mimeType: data.mimeType || 'video/mp4',
                },
                (resp) => {
                    if (chrome.runtime.lastError) {
                        postToPage({
                            type: 'XVIDEO_EXT_RESPONSE',
                            requestId,
                            ok: false,
                            error: chrome.runtime.lastError.message || '扩展下载通信失败',
                        });
                        return;
                    }
                    // 若后台返回合并后的 ArrayBuffer（高画质 MP4 无损合轨），直接触发本地保存
                    if (resp && resp.ok && resp.mergedBase64) {
                        try {
                            const bin = atob(resp.mergedBase64);
                            const bytes = new Uint8Array(bin.length);
                            for (let i = 0; i < bin.length; i++) {
                                bytes[i] = bin.charCodeAt(i);
                            }
                            const blob = new Blob([bytes], { type: 'video/mp4' });
                            const blobUrl = URL.createObjectURL(blob);
                            const a = document.createElement('a');
                            a.href = blobUrl;
                            a.download = resp.filename || data.filename || 'youtube_video.mp4';
                            a.style.display = 'none';
                            document.body.appendChild(a);
                            a.click();
                            a.remove();
                            setTimeout(() => URL.revokeObjectURL(blobUrl), 15000);
                            postToPage({
                                type: 'XVIDEO_EXT_RESPONSE',
                                requestId,
                                ok: true,
                                data: { filename: a.download },
                            });
                        } catch (err) {
                            postToPage({
                                type: 'XVIDEO_EXT_RESPONSE',
                                requestId,
                                ok: false,
                                error: err?.message || '保存合并视频失败',
                            });
                        }
                        return;
                    }
                    postToPage({
                        type: 'XVIDEO_EXT_RESPONSE',
                        requestId,
                        ok: Boolean(resp && resp.ok),
                        data: resp?.data,
                        error: resp?.error,
                    });
                }
            );
            return;
        }

        if (data.type === 'XVIDEO_EXT_FETCH_THUMB') {
            chrome.runtime.sendMessage(
                { type: 'FETCH_THUMB', requestId, url: data.url },
                (resp) => {
                    postToPage({
                        type: 'XVIDEO_EXT_RESPONSE',
                        requestId,
                        ok: Boolean(resp && resp.ok),
                        data: resp?.data,
                        error: resp?.error,
                    });
                }
            );
        }
    });
})();
