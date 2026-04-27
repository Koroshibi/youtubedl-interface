/**
 * Application YouTube Downloader — multi-jobs.
 */

const STATUS_LABELS = {
    pending: 'En attente',
    fetching_info: 'Analyse...',
    queued: 'En file',
    downloading: 'Téléchargement...',
    converting: 'Conversion...',
    completed: 'Terminé',
    error: 'Erreur',
    skipped: 'Ignoré',
    cancelled: 'Annulé',
};

const RETRYABLE_STATUSES = new Set(['error', 'cancelled']);

/** @type {Map<string, JobContext>} */
const jobs = new Map();
const els = {};

document.addEventListener('DOMContentLoaded', () => {
    cacheElements();
    setupEventListeners();
});

function cacheElements() {
    const ids = [
        'download-form', 'url', 'format', 'video-quality', 'audio-quality',
        'video-quality-group', 'audio-quality-group',
        'preview-btn', 'download-btn',
        'loading', 'message',
        'preview-section', 'preview-list', 'playlist-title', 'playlist-count',
        'jobs-section', 'jobs-container', 'clear-completed-btn',
    ];
    for (const id of ids) {
        els[toCamel(id)] = document.getElementById(id);
    }
}

function toCamel(id) {
    return id.replace(/-([a-z])/g, (_, c) => c.toUpperCase());
}

function setupEventListeners() {
    els.format.addEventListener('change', () => {
        const isMp3 = els.format.value === 'mp3';
        els.videoQualityGroup.classList.toggle('hidden', isMp3);
        els.audioQualityGroup.classList.toggle('hidden', !isMp3);
    });

    els.previewBtn.addEventListener('click', handlePreview);
    els.downloadForm.addEventListener('submit', (event) => {
        event.preventDefault();
        handleDownload();
    });
    els.clearCompletedBtn.addEventListener('click', clearCompletedJobs);
}

// ---------- UI helpers -----------------------------------------------------

function showLoading(show) {
    els.loading.classList.toggle('hidden', !show);
}

let messageTimer = null;
function showMessage(text, type = 'error') {
    els.message.textContent = text;
    els.message.className = type;
    els.message.classList.remove('hidden');
    if (messageTimer) clearTimeout(messageTimer);
    messageTimer = setTimeout(() => els.message.classList.add('hidden'), 5000);
}

function formatDuration(seconds) {
    if (!seconds) return '';
    const mins = Math.floor(seconds / 60);
    const secs = Math.floor(seconds % 60);
    return `${mins}:${secs.toString().padStart(2, '0')}`;
}

function escapeHtml(s) {
    if (s == null) return '';
    return String(s).replace(/[&<>"']/g, (c) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
}

function statusLabel(status) {
    return STATUS_LABELS[status] || status || '';
}

// ---------- Video item rendering -------------------------------------------

function renderVideoItem(video, { showProgress = false, showRetry = false } = {}) {
    const status = video.status || 'pending';
    const div = document.createElement('div');
    div.className = `video-item ${status}`;
    div.dataset.videoId = video.id;

    const thumb = video.thumbnail
        ? `<img src="${escapeHtml(video.thumbnail)}" class="video-thumbnail" alt="">`
        : `<div class="video-thumbnail placeholder">🎬</div>`;
    const duration = video.duration ? `<span>⏱️ ${formatDuration(video.duration)}</span>` : '';
    const uploader = video.uploader ? `<span>👤 ${escapeHtml(video.uploader)}</span>` : '';
    const fileSize = video.file_size ? `<span>📦 ${escapeHtml(video.file_size)}</span>` : '';
    const progressBar = showProgress
        ? `<div class="progress-bar"><div class="progress-fill" style="width: ${video.progress || 0}%"></div></div>`
        : '';
    const errorMsg = video.error_message
        ? `<div class="error-message">⚠️ ${escapeHtml(video.error_message)}</div>`
        : '';
    const retryBtn = showRetry && RETRYABLE_STATUSES.has(status)
        ? `<button class="btn-retry" data-action="retry-video" data-video-id="${escapeHtml(video.id)}" title="Re-télécharger">🔄</button>`
        : '';

    div.innerHTML = `
        ${thumb}
        <div class="video-info">
            <div class="video-title" title="${escapeHtml(video.title || 'Titre inconnu')}">${escapeHtml(video.title || 'Titre inconnu')}</div>
            <div class="video-meta">${uploader} ${duration} ${fileSize}</div>
            ${progressBar}
            ${errorMsg}
        </div>
        <div class="video-status">
            <span class="status-badge ${status}">${statusLabel(status)}</span>
            ${retryBtn}
        </div>
    `;
    return div;
}

function applyVideoUpdate(ctx, video) {
    const el = ctx.elements.list.querySelector(`[data-video-id="${cssEscape(video.id)}"]`);
    if (!el) return;

    const status = video.status || 'pending';
    el.className = `video-item ${status}`;

    const badge = el.querySelector('.status-badge');
    if (badge) {
        badge.className = `status-badge ${status}`;
        badge.textContent = statusLabel(status);
    }

    if (typeof video.progress === 'number') {
        const fill = el.querySelector('.progress-fill');
        if (fill) fill.style.width = `${video.progress}%`;
    }

    const errorEl = el.querySelector('.error-message');
    if (video.error_message) {
        if (errorEl) {
            errorEl.textContent = `⚠️ ${video.error_message}`;
        } else {
            const info = el.querySelector('.video-info');
            const div = document.createElement('div');
            div.className = 'error-message';
            div.textContent = `⚠️ ${video.error_message}`;
            info.appendChild(div);
        }
    } else if (errorEl) {
        errorEl.remove();
    }

    if (video.file_size) {
        const meta = el.querySelector('.video-meta');
        if (meta && !meta.dataset.fileSizeShown) {
            const span = document.createElement('span');
            span.textContent = ` 📦 ${video.file_size}`;
            meta.appendChild(span);
            meta.dataset.fileSizeShown = '1';
        }
    }
}

function cssEscape(s) {
    return window.CSS && CSS.escape ? CSS.escape(s) : String(s).replace(/"/g, '\\"');
}

// ---------- Preview --------------------------------------------------------

async function handlePreview() {
    const url = els.url.value.trim();
    if (!url) {
        showMessage('Veuillez entrer une URL YouTube');
        return;
    }

    showLoading(true);
    els.previewBtn.disabled = true;
    els.previewSection.classList.add('hidden');

    try {
        const response = await fetch('/api/preview', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'Erreur lors de l\'analyse');
        displayPreview(data);
    } catch (error) {
        showMessage(error.message);
    } finally {
        showLoading(false);
        els.previewBtn.disabled = false;
    }
}

function displayPreview(data) {
    els.playlistTitle.textContent = data.playlist_title || 'Vidéo unique';
    els.playlistCount.textContent = `${data.total_videos} vidéo(s)`;
    els.previewList.innerHTML = '';
    for (const video of data.videos) {
        els.previewList.appendChild(renderVideoItem(video));
    }
    els.previewSection.classList.remove('hidden');
    els.previewSection.scrollIntoView({ behavior: 'smooth' });
}

// ---------- Download -------------------------------------------------------

async function handleDownload() {
    const url = els.url.value.trim();
    if (!url) {
        showMessage('Veuillez entrer une URL YouTube');
        return;
    }

    const format = els.format.value;
    const body = { url, format };
    if (format === 'mp4') body.quality = els.videoQuality.value;
    else body.audio_quality = els.audioQuality.value;

    els.downloadBtn.disabled = true;

    try {
        const response = await fetch('/api/download', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'Erreur lors du démarrage');

        showMessage(`Téléchargement démarré (job ${data.job_id})`, 'success');
        startJob(data.job_id);
    } catch (error) {
        showMessage(error.message);
    } finally {
        els.downloadBtn.disabled = false;
    }
}

// ---------- Job lifecycle --------------------------------------------------

/**
 * @typedef {Object} JobContext
 * @property {string} jobId
 * @property {Object|null} job
 * @property {WebSocket|null} ws
 * @property {number|null} pollingInterval
 * @property {{ root: HTMLElement, status: HTMLElement, statTotal: HTMLElement, statCompleted: HTMLElement, statFailed: HTMLElement, retryContainer: HTMLElement, list: HTMLElement, closeBtn: HTMLElement }} elements
 */

function startJob(jobId) {
    if (jobs.has(jobId)) return;
    const ctx = createJobCard(jobId);
    jobs.set(jobId, ctx);
    els.jobsSection.classList.remove('hidden');
    ctx.elements.root.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    connectWebSocket(ctx);
}

function createJobCard(jobId) {
    const root = document.createElement('article');
    root.className = 'job-card is-active';
    root.dataset.jobId = jobId;
    root.innerHTML = `
        <div class="job-card-header">
            <div class="job-card-title">
                <span class="job-card-id">#${escapeHtml(jobId)}</span>
                <span class="job-card-name"></span>
                <span class="job-card-status">En cours...</span>
            </div>
            <div class="job-card-actions">
                <button type="button" class="btn btn-cancel hidden" data-action="cancel-job" title="Annuler le téléchargement">
                    ⏹ Annuler
                </button>
                <button type="button" class="job-card-close hidden" data-action="close-job" title="Fermer">×</button>
            </div>
        </div>
        <div class="job-card-folder hidden" data-role="folder"></div>
        <div class="stats">
            <div class="stat">
                <span class="stat-value" data-stat="total">0</span>
                <span class="stat-label">Total</span>
            </div>
            <div class="stat stat-success">
                <span class="stat-value" data-stat="completed">0</span>
                <span class="stat-label">Terminés</span>
            </div>
            <div class="stat stat-error">
                <span class="stat-value" data-stat="failed">0</span>
                <span class="stat-label">Échecs</span>
            </div>
            <div class="stat stat-cancelled">
                <span class="stat-value" data-stat="cancelled">0</span>
                <span class="stat-label">Annulés</span>
            </div>
        </div>
        <div data-role="retry-all"></div>
        <div class="video-list" data-role="video-list"></div>
    `;

    const elements = {
        root,
        name: root.querySelector('.job-card-name'),
        status: root.querySelector('.job-card-status'),
        folder: root.querySelector('[data-role="folder"]'),
        statTotal: root.querySelector('[data-stat="total"]'),
        statCompleted: root.querySelector('[data-stat="completed"]'),
        statFailed: root.querySelector('[data-stat="failed"]'),
        statCancelled: root.querySelector('[data-stat="cancelled"]'),
        retryContainer: root.querySelector('[data-role="retry-all"]'),
        list: root.querySelector('[data-role="video-list"]'),
        cancelBtn: root.querySelector('[data-action="cancel-job"]'),
        closeBtn: root.querySelector('[data-action="close-job"]'),
    };

    root.addEventListener('click', (event) => {
        const target = event.target.closest('[data-action]');
        if (!target) return;
        const action = target.dataset.action;
        if (action === 'close-job') removeJob(jobId);
        else if (action === 'cancel-job') cancelJob(jobId);
        else if (action === 'retry-video') retryVideo(jobId, target.dataset.videoId);
        else if (action === 'retry-all') retryAllFailed(jobId);
    });

    els.jobsContainer.prepend(root);

    return {
        jobId,
        job: null,
        ws: null,
        pollingInterval: null,
        elements,
    };
}

function removeJob(jobId) {
    const ctx = jobs.get(jobId);
    if (!ctx) return;
    if (ctx.job && ctx.job.is_active) {
        showMessage('Impossible de fermer un téléchargement en cours');
        return;
    }
    closeWebSocket(ctx);
    stopPolling(ctx);
    ctx.elements.root.remove();
    jobs.delete(jobId);

    fetch(`/api/jobs/${jobId}`, { method: 'DELETE' }).catch(() => {});

    if (jobs.size === 0) {
        els.jobsSection.classList.add('hidden');
    }
}

function clearCompletedJobs() {
    for (const [jobId, ctx] of Array.from(jobs.entries())) {
        if (ctx.job && !ctx.job.is_active) removeJob(jobId);
    }
}

// ---------- WebSocket / Polling -------------------------------------------

function connectWebSocket(ctx) {
    closeWebSocket(ctx);
    stopPolling(ctx);

    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws/${ctx.jobId}`;
    const ws = new WebSocket(wsUrl);
    ctx.ws = ws;
    let opened = false;

    ws.onopen = () => { opened = true; };
    ws.onmessage = (event) => {
        try {
            const data = JSON.parse(event.data);
            handleWebSocketMessage(ctx, data);
        } catch (e) {
            console.error('WS parse error', e);
        }
    };
    ws.onerror = () => {
        if (!opened) startPolling(ctx);
    };
    ws.onclose = () => {
        if (ctx.ws === ws) ctx.ws = null;
        if (!opened) startPolling(ctx);
    };
}

function closeWebSocket(ctx) {
    if (ctx.ws) {
        try { ctx.ws.close(); } catch {}
        ctx.ws = null;
    }
}

function startPolling(ctx) {
    if (ctx.pollingInterval) return;
    ctx.pollingInterval = setInterval(async () => {
        try {
            const response = await fetch(`/api/jobs/${ctx.jobId}`);
            if (!response.ok) return;
            const job = await response.json();
            renderJob(ctx, job);
            if (!job.is_active) {
                stopPolling(ctx);
            }
        } catch (error) {
            console.error('Polling error', error);
        }
    }, 2000);
}

function stopPolling(ctx) {
    if (ctx.pollingInterval) {
        clearInterval(ctx.pollingInterval);
        ctx.pollingInterval = null;
    }
}

function handleWebSocketMessage(ctx, data) {
    switch (data.type) {
        case 'status':
            renderJob(ctx, data.job);
            break;
        case 'progress':
            handleProgress(ctx, data);
            break;
        case 'completed':
            renderJob(ctx, data.job);
            closeWebSocket(ctx);
            break;
        case 'error':
            showMessage(`Job ${ctx.jobId} : ${data.error}`);
            closeWebSocket(ctx);
            break;
    }
}

function handleProgress(ctx, { video_id, progress, status }) {
    if (!ctx.job) return;
    const video = ctx.job.videos.find((v) => v.id === video_id);
    if (!video) return;
    video.progress = progress;
    video.status = status;
    applyVideoUpdate(ctx, video);
    refreshStats(ctx);
}

// ---------- Job rendering --------------------------------------------------

function renderJob(ctx, job) {
    ctx.job = job;
    ctx.elements.statTotal.textContent = job.total_videos;

    if (job.title) {
        ctx.elements.name.textContent = job.title;
    }
    if (job.download_folder) {
        ctx.elements.folder.textContent = `📁 ${job.download_folder}`;
        ctx.elements.folder.classList.remove('hidden');
    }

    const existing = new Set(
        Array.from(ctx.elements.list.querySelectorAll('.video-item'))
            .map((el) => el.dataset.videoId)
    );

    const hasRetryable = job.videos.some((v) => RETRYABLE_STATUSES.has(v.status));
    const showRetry = !job.is_active && hasRetryable;

    for (const video of job.videos) {
        if (existing.has(video.id)) {
            applyVideoUpdate(ctx, video);
            toggleRetryButton(ctx, video, showRetry);
        } else {
            ctx.elements.list.appendChild(
                renderVideoItem(video, { showProgress: true, showRetry })
            );
        }
    }

    refreshStats(ctx);
    renderRetryAllButton(ctx, showRetry);
    updateCardClass(ctx, job);
    updateActionButtons(ctx, job);
}

function updateActionButtons(ctx, job) {
    const { cancelBtn, closeBtn } = ctx.elements;
    cancelBtn.classList.toggle('hidden', !job.is_active);
    closeBtn.classList.toggle('hidden', job.is_active);
    if (job.cancel_requested && job.is_active) {
        cancelBtn.disabled = true;
        cancelBtn.textContent = '⏳ Annulation...';
    } else {
        cancelBtn.disabled = false;
        cancelBtn.textContent = '⏹ Annuler';
    }
}

function refreshStats(ctx) {
    if (!ctx.job) return;
    const completed = ctx.job.videos.filter((v) => v.status === 'completed').length;
    const failed = ctx.job.videos.filter((v) => v.status === 'error').length;
    const cancelled = ctx.job.videos.filter((v) => v.status === 'cancelled').length;
    ctx.job.completed_videos = completed;
    ctx.job.failed_videos = failed;
    ctx.job.cancelled_videos = cancelled;
    ctx.elements.statCompleted.textContent = completed;
    ctx.elements.statFailed.textContent = failed;
    ctx.elements.statCancelled.textContent = cancelled;
}

function updateCardClass(ctx, job) {
    const root = ctx.elements.root;
    const hasIssues = job.failed_videos > 0 || job.cancelled_videos > 0;
    root.classList.toggle('is-active', !!job.is_active);
    root.classList.toggle('is-done', !job.is_active && !hasIssues);
    root.classList.toggle('is-error', !job.is_active && hasIssues);

    const status = ctx.elements.status;
    if (job.is_active) {
        status.textContent = job.cancel_requested ? 'Annulation...' : 'En cours...';
        status.style.color = job.cancel_requested ? '#f59e0b' : '#667eea';
    } else if (!hasIssues) {
        status.textContent = 'Terminé';
        status.style.color = '#10b981';
    } else {
        const parts = [];
        if (job.failed_videos > 0) parts.push(`${job.failed_videos} erreur(s)`);
        if (job.cancelled_videos > 0) parts.push(`${job.cancelled_videos} annulé(s)`);
        status.textContent = `Terminé (${parts.join(', ')})`;
        status.style.color = '#f59e0b';
    }
}

function toggleRetryButton(ctx, video, showRetry) {
    const el = ctx.elements.list.querySelector(
        `[data-video-id="${cssEscape(video.id)}"]`
    );
    if (!el) return;
    const statusDiv = el.querySelector('.video-status');
    if (!statusDiv) return;
    const existing = statusDiv.querySelector('.btn-retry');
    if (showRetry && RETRYABLE_STATUSES.has(video.status)) {
        if (!existing) {
            const btn = document.createElement('button');
            btn.className = 'btn-retry';
            btn.dataset.action = 'retry-video';
            btn.dataset.videoId = video.id;
            btn.title = 'Re-télécharger';
            btn.textContent = '🔄';
            statusDiv.appendChild(btn);
        }
    } else if (existing) {
        existing.remove();
    }
}

function renderRetryAllButton(ctx, showRetry) {
    ctx.elements.retryContainer.innerHTML = '';
    if (!showRetry) return;
    const btn = document.createElement('button');
    btn.className = 'btn btn-retry-all';
    btn.dataset.action = 'retry-all';
    btn.textContent = '🔄 Re-télécharger les vidéos non terminées';
    ctx.elements.retryContainer.appendChild(btn);
}

// ---------- Cancel --------------------------------------------------------

async function cancelJob(jobId) {
    const ctx = jobs.get(jobId);
    if (!ctx) return;
    if (!confirm('Annuler ce téléchargement ? Les vidéos non terminées seront stoppées.')) {
        return;
    }

    ctx.elements.cancelBtn.disabled = true;
    ctx.elements.cancelBtn.textContent = '⏳ Annulation...';

    try {
        const response = await fetch(`/api/jobs/${jobId}/cancel`, { method: 'POST' });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'Erreur lors de l\'annulation');
        renderJob(ctx, data);
        showMessage('Annulation demandée', 'success');
    } catch (error) {
        showMessage(`Erreur: ${error.message}`);
        ctx.elements.cancelBtn.disabled = false;
        ctx.elements.cancelBtn.textContent = '⏹ Annuler';
    }
}

// ---------- Retry ---------------------------------------------------------

async function retryVideo(jobId, videoId) {
    const ctx = jobs.get(jobId);
    if (!ctx) return;

    const btn = ctx.elements.list.querySelector(
        `[data-video-id="${cssEscape(videoId)}"] .btn-retry`
    );
    if (btn) { btn.disabled = true; btn.textContent = '⏳'; }

    try {
        const response = await fetch(
            `/api/jobs/${jobId}/videos/${videoId}/retry`,
            { method: 'POST', headers: { 'Content-Type': 'application/json' } }
        );
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'Erreur lors du retry');
        renderJob(ctx, data);
        connectWebSocket(ctx);
    } catch (error) {
        showMessage(`Erreur: ${error.message}`);
        if (btn) { btn.disabled = false; btn.textContent = '🔄'; }
    }
}

async function retryAllFailed(jobId) {
    const ctx = jobs.get(jobId);
    if (!ctx) return;

    const btn = ctx.elements.retryContainer.querySelector('.btn-retry-all');
    if (btn) { btn.disabled = true; btn.textContent = '⏳ Re-téléchargement...'; }

    try {
        const response = await fetch(`/api/jobs/${jobId}/retry`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ video_ids: null }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'Erreur lors du retry');
        renderJob(ctx, data);
        connectWebSocket(ctx);
    } catch (error) {
        showMessage(`Erreur: ${error.message}`);
        if (btn) {
            btn.disabled = false;
            btn.textContent = '🔄 Re-télécharger les vidéos en erreur';
        }
    }
}
