// XVideo 前端逻辑

// DOM 元素
const urlInput = document.getElementById('urlInput');
const pasteBtn = document.getElementById('pasteBtn');
const fetchBtn = document.getElementById('fetchBtn');
const errorMsg = document.getElementById('errorMsg');
const resultSection = document.getElementById('resultSection');
const videoResult = document.getElementById('videoResult');
const photosResult = document.getElementById('photosResult');
const photosGrid = document.getElementById('photosGrid');

// 状态
let isLoading = false;

// 支持的域名
const SUPPORTED_DOMAINS = ['x.com', 'twitter.com', 'mobile.twitter.com'];

// 初始化
function init() {
    // 粘贴按钮
    pasteBtn.addEventListener('click', handlePaste);

    // 获取按钮
    fetchBtn.addEventListener('click', handleFetch);

    // 输入框回车
    urlInput.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') {
            handleFetch();
        }
    });

    // 自动聚焦输入框
    urlInput.focus();
}

// 粘贴处理
async function handlePaste() {
    try {
        const text = await navigator.clipboard.readText();
        urlInput.value = text.trim();
        urlInput.focus();
    } catch (err) {
        showError('无法访问剪贴板，请手动粘贴链接');
    }
}

// 获取视频
async function handleFetch() {
    const url = urlInput.value.trim();

    // 验证链接
    if (!url) {
        showError('请输入 X/Twitter 推文链接');
        return;
    }

    if (!isValidUrl(url)) {
        showError('请输入有效的 X/Twitter 推文链接');
        return;
    }

    // 开始加载
    setLoading(true);
    hideError();
    hideResult();

    try {
        const response = await fetch(`/extract?url=${encodeURIComponent(url)}`);
        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || '获取失败');
        }

        if (!data.success) {
            throw new Error('解析失败');
        }

        // 显示结果
        showResult(data);

    } catch (err) {
        showError(err.message || '网络错误，请稍后重试');
    } finally {
        setLoading(false);
    }
}

// 验证 URL
function isValidUrl(url) {
    try {
        const urlObj = new URL(url);
        return SUPPORTED_DOMAINS.includes(urlObj.hostname);
    } catch {
        return false;
    }
}

// 设置加载状态
function setLoading(loading) {
    isLoading = loading;
    fetchBtn.disabled = loading;

    const btnText = fetchBtn.querySelector('.btn-text');
    const btnLoading = fetchBtn.querySelector('.btn-loading');

    if (loading) {
        btnText.style.display = 'none';
        btnLoading.style.display = 'flex';
    } else {
        btnText.style.display = 'inline';
        btnLoading.style.display = 'none';
    }
}

// 显示错误
function showError(msg) {
    errorMsg.textContent = msg;
    errorMsg.style.display = 'flex';
}

// 隐藏错误
function hideError() {
    errorMsg.style.display = 'none';
}

// 隐藏结果
function hideResult() {
    resultSection.style.display = 'none';
    videoResult.style.display = 'none';
    photosResult.style.display = 'none';
}

// 显示结果
function showResult(data) {
    resultSection.style.display = 'block';

    if (data.type === 'video') {
        showVideoResult(data.video, data.original_url);
    } else if (data.type === 'photos') {
        showPhotosResult(data.photos);
    }
}

// 显示视频结果
function showVideoResult(video, originalUrl) {
    videoResult.style.display = 'block';
    photosResult.style.display = 'none';

    // 标题
    document.getElementById('videoTitle').textContent = video.title || '无标题';

    // 时长
    const duration = video.duration ? formatDuration(video.duration) : '';
    document.getElementById('videoDuration').textContent = duration;

    // 分辨率
    const resolution = video.width && video.height
        ? `${video.width} × ${video.height}`
        : '';
    document.getElementById('videoResolution').textContent = resolution;

    // 下载按钮 - 使用服务器代理下载
    const downloadBtn = document.getElementById('downloadVideoBtn');
    downloadBtn.href = `/download?url=${encodeURIComponent(originalUrl)}`;
}

// 显示图片结果
function showPhotosResult(photos) {
    photosResult.style.display = 'block';
    videoResult.style.display = 'none';

    document.getElementById('photoCount').textContent = photos.length;

    // 清空网格
    photosGrid.innerHTML = '';

    // 添加图片
    photos.forEach((photo, index) => {
        const item = createPhotoItem(photo, index);
        photosGrid.appendChild(item);
    });
}

// 创建图片项
function createPhotoItem(photo, index) {
    const div = document.createElement('div');
    div.className = 'photo-item';

    const img = document.createElement('img');
    img.src = photo.url;
    img.alt = `图片 ${index + 1}`;
    img.loading = 'lazy';

    const btn = document.createElement('a');
    btn.className = 'photo-download-btn';
    btn.href = photo.url;
    btn.download = `twitter_photo_${index + 1}.jpg`;
    btn.target = '_blank';
    btn.innerHTML = `
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4M7 10l5 5 5-5M12 15V3"/>
        </svg>
    `;

    div.appendChild(img);
    div.appendChild(btn);

    return div;
}

// 格式化时长
function formatDuration(seconds) {
    if (!seconds) return '';

    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;

    if (mins === 0) {
        return `${secs}秒`;
    }

    return `${mins}分${secs}秒`;
}

// 启动
init();
