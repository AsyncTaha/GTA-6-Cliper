let currentSourceTab = 'local';
let currentJobId = null;
let pollInterval = null;

// Initialize on page load
document.addEventListener('DOMContentLoaded', () => {
    fetchSystemInfo();
    setupDropZone();
});

// Fetch system info and recent clips
async function fetchSystemInfo() {
    try {
        await fetch('/api/system_info');

        // Check for recent completed clips
        const recentRes = await fetch('/api/jobs/recent');
        if (recentRes.ok) {
            const recentJob = await recentRes.json();
            if (recentJob && recentJob.clips && recentJob.clips.length > 0) {
                currentJobId = recentJob.id;
                document.getElementById('empty-state').classList.add('hidden');
                renderClips(recentJob.clips, recentJob.id, recentJob);
            }
        }
    } catch (e) {
        console.error("Failed to load system info:", e);
    }
}

// Source Tab Switching
function switchSourceTab(tab) {
    currentSourceTab = tab;
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));

    const btns = document.querySelectorAll('.tab-btn');
    if (tab === 'local') btns[0].classList.add('active');
    else if (tab === 'youtube') btns[1].classList.add('active');
    else if (tab === 'upload') btns[2].classList.add('active');

    document.getElementById(`tab-${tab}`).classList.add('active');
}

// Setup Drag & Drop Upload
function setupDropZone() {
    const dropZone = document.getElementById('drop-zone');
    if (!dropZone) return;

    ['dragenter', 'dragover'].forEach(eventName => {
        dropZone.addEventListener(eventName, (e) => {
            e.preventDefault();
            dropZone.classList.add('drag-active');
        }, false);
    });

    ['dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, (e) => {
            e.preventDefault();
            dropZone.classList.remove('drag-active');
        }, false);
    });

    dropZone.addEventListener('drop', (e) => {
        const dt = e.dataTransfer;
        const files = dt.files;
        if (files.length > 0) {
            uploadFile(files[0]);
        }
    });
}

function handleFileUpload(event) {
    const file = event.target.files[0];
    if (file) {
        uploadFile(file);
    }
}

async function uploadFile(file) {
    const statusText = document.getElementById('upload-status');
    statusText.textContent = `Uploading ${file.name} (${(file.size / (1024*1024)).toFixed(1)} MB)...`;
    
    const formData = new FormData();
    formData.append('file', file);

    try {
        const res = await fetch('/api/upload', {
            method: 'POST',
            body: formData
        });
        const data = await res.json();
        statusText.textContent = `Uploaded successfully! File ready for clipping.`;
        document.getElementById('local-file-input').value = data.file_path;
        switchSourceTab('local');
        showToast("File uploaded and selected!");
    } catch (e) {
        statusText.textContent = `Upload failed: ${e.message}`;
    }
}

// Start Clipping Pipeline
async function startClipping() {
    const btn = document.getElementById('btn-start-analysis');
    btn.disabled = true;

    const minClips = parseInt(document.getElementById('setting-min-clips').value) || 5;
    const maxClips = parseInt(document.getElementById('setting-max-clips').value) || 8;
    const minDur = parseFloat(document.getElementById('setting-min-dur').value) || 20.0;
    const maxDur = parseFloat(document.getElementById('setting-max-dur').value) || 55.0;
    const layout = document.getElementById('setting-layout').value;
    const whisperModel = document.getElementById('setting-whisper').value;
    const geminiKey = document.getElementById('setting-gemini-key').value.trim() || null;
    const subtitleStyle = document.getElementById('setting-subtitle-style') ? document.getElementById('setting-subtitle-style').value : 'yellow';
    const subtitleSize = document.getElementById('setting-subtitle-size') ? parseInt(document.getElementById('setting-subtitle-size').value) : 64;

    let payload = {
        source_type: currentSourceTab === 'youtube' ? 'youtube' : 'local',
        min_clips: minClips,
        max_clips: maxClips,
        min_duration: minDur,
        max_duration: maxDur,
        target_duration: (minDur + maxDur) / 2.0,
        layout: layout,
        whisper_model: whisperModel,
        gemini_api_key: geminiKey,
        burn_subtitles: true,
        subtitle_style: subtitleStyle,
        subtitle_font_size: subtitleSize
    };

    if (currentSourceTab === 'youtube') {
        const ytUrl = document.getElementById('youtube-url-input').value.trim();
        if (!ytUrl) {
            showToast("Please enter a YouTube video URL");
            btn.disabled = false;
            return;
        }
        payload.youtube_url = ytUrl;
    } else {
        const localPath = document.getElementById('local-file-input').value.trim();
        if (!localPath) {
            showToast("Please specify or upload a local video path");
            btn.disabled = false;
            return;
        }
        payload.file_path = localPath;
    }

    try {
        const res = await fetch('/api/analyze', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        if (!res.ok) {
            const err = await res.json();
            throw new Error(err.detail || "Analysis request failed");
        }

        const data = await res.json();
        currentJobId = data.job_id;

        // Show HUD and start polling
        document.getElementById('empty-state').classList.add('hidden');
        document.getElementById('progress-hud').classList.remove('hidden');
        document.getElementById('results-section').classList.add('hidden');
        document.getElementById('btn-download-all').classList.add('hidden');

        startPolling(currentJobId);
        showToast("Analysis initiated! Scanning video for viral GTA 6 moments...");
    } catch (e) {
        showToast("Error: " + e.message);
        btn.disabled = false;
    }
}

// Polling Pipeline Progress
function startPolling(jobId) {
    if (pollInterval) clearInterval(pollInterval);

    pollInterval = setInterval(async () => {
        try {
            const res = await fetch(`/api/jobs/${jobId}`);
            if (!res.ok) return;

            const job = await res.json();
            updateProgressHUD(job);

            if (job.status === 'completed') {
                clearInterval(pollInterval);
                document.getElementById('btn-start-analysis').disabled = false;
                renderClips(job.clips, jobId, job);
                showToast(`🎉 Success! Extracted ${job.clips.length} clip(s)!`);
            } else if (job.status === 'failed') {
                clearInterval(pollInterval);
                document.getElementById('btn-start-analysis').disabled = false;
                showToast("❌ Processing failed: " + (job.error || "Unknown error"));
            }
        } catch (e) {
            console.error("Poll error:", e);
        }
    }, 1200);
}

// Update HUD UI
function updateProgressHUD(job) {
    const percent = Math.round(job.progress || 0);
    document.getElementById('progress-fill').style.width = `${percent}%`;
    document.getElementById('hud-percent-text').textContent = `${percent}%`;
    document.getElementById('hud-stage-name').textContent = job.stage || "Processing...";
    document.getElementById('hud-stage-msg').textContent = job.message || "";

    // Update Steps
    const step1 = document.getElementById('step-1');
    const step2 = document.getElementById('step-2');
    const step3 = document.getElementById('step-3');
    const step4 = document.getElementById('step-4');
    const step5 = document.getElementById('step-5');

    [step1, step2, step3, step4, step5].forEach(s => s.classList.remove('active', 'completed'));

    if (percent >= 30) step1.classList.add('completed'); else if (percent >= 20) step1.classList.add('active');
    if (percent >= 45) step2.classList.add('completed'); else if (percent >= 30) step2.classList.add('active');
    if (percent >= 65) step3.classList.add('completed'); else if (percent >= 45) step3.classList.add('active');
    if (percent >= 80) step4.classList.add('completed'); else if (percent >= 65) step4.classList.add('active');
    if (percent >= 100) step5.classList.add('completed'); else if (percent >= 80) step5.classList.add('active');

    // Update Logs
    const logsBody = document.getElementById('logs-body');
    if (job.logs && job.logs.length > 0) {
        logsBody.innerHTML = job.logs.map(l => `<div class="log-line">> ${escapeHtml(l)}</div>`).join('');
        logsBody.scrollTop = logsBody.scrollHeight;
    }
}

// Render Results Grid
function renderClips(clips, jobId, jobData = null) {
    const resultsSection = document.getElementById('results-section');
    const clipsGrid = document.getElementById('clips-grid');
    const countBadge = document.getElementById('clips-count-badge');
    const btnDownloadAll = document.getElementById('btn-download-all');
    const noticeEl = document.getElementById('clip-selection-notice');

    resultsSection.classList.remove('hidden');
    countBadge.textContent = `${clips.length} Clips Discovered`;
    btnDownloadAll.classList.remove('hidden');

    if (noticeEl) {
        const selInfo = jobData && jobData.clip_selection_info;
        if (selInfo && selInfo.fewer_than_requested && selInfo.reason) {
            noticeEl.innerHTML = `<i class="fa-solid fa-circle-info"></i> ${escapeHtml(selInfo.reason)}`;
            noticeEl.classList.remove('hidden');
        } else {
            noticeEl.textContent = '';
            noticeEl.classList.add('hidden');
        }
    }

    // Client-side fallback rank derivation for legacy jobs if display_rank wasn't attached
    let derivedRanks = {};
    const anyMissingRank = clips.some(c => c.rank == null && c.display_rank == null);
    if (anyMissingRank && clips.every(c => c.virality_score != null && !Number.isNaN(Number(c.virality_score)))) {
        const order = clips
            .map((c, i) => ({ i, sc: (c.is_gemini_evaluated && c.score_0_to_10 != null) ? Number(c.score_0_to_10) : Number(c.virality_score) }))
            .sort((a, b) => b.sc - a.sc || a.i - b.i);
        order.forEach((item, idx) => { derivedRanks[item.i] = idx + 1; });
    }

    clipsGrid.innerHTML = clips.map((clip, idx) => {
        const startMin = Math.floor(clip.start / 60);
        const startSec = Math.floor(clip.start % 60);
        const endMin = Math.floor(clip.end / 60);
        const endSec = Math.floor(clip.end % 60);
        const timeStr = `${startMin}:${startSec.toString().padStart(2, '0')} - ${endMin}:${endSec.toString().padStart(2, '0')}`;
        
        const m = clip.metrics || {};
        const fmtMetric = (v) => (v !== null && v !== undefined && !Number.isNaN(Number(v))) ? `${Number(v)}%` : 'N/A';
        const hookPct = fmtMetric(m.hook_potential);
        const unexpPct = fmtMetric(m.unexpectedness);
        const entPct = fmtMetric(m.entertainment);
        const intensePct = fmtMetric(m.gameplay_intensity);

        const isAi = Boolean(clip.is_gemini_evaluated);
        const rubricText = (isAi && clip.score_0_to_10 != null) ? ` (${Number(clip.score_0_to_10).toFixed(2)}/10)` : '';
        const aiBadge = isAi
            ? `<span class="ai-source-badge" title="Evaluated with Gemini Multimodal Vision GTA 6 Rubric${rubricText}" style="display:inline-flex;align-items:center;gap:4px;background:rgba(59,130,246,0.22);color:#93c5fd;border:1px solid rgba(59,130,246,0.5);padding:2px 7px;border-radius:4px;font-size:11px;font-weight:600;margin-left:6px;"><i class="fa-solid fa-brain"></i> GEMINI ${escapeHtml(clip.ai_label || 'VISION')}${escapeHtml(rubricText)}</span>`
            : `<span class="ai-source-badge" title="${escapeHtml(clip.evaluation_error || 'Scored with local audio/motion heuristic fallback')}" style="display:inline-flex;align-items:center;gap:4px;background:rgba(234,179,8,0.18);color:#fde047;border:1px solid rgba(234,179,8,0.4);padding:2px 7px;border-radius:4px;font-size:11px;font-weight:600;margin-left:6px;"><i class="fa-solid fa-calculator"></i> HEURISTIC FALLBACK</span>`;

        let rankBadge = '';
        if (clip.rank != null) {
            rankBadge = `#${clip.rank} • `;
        } else if (clip.display_rank != null) {
            rankBadge = `<span title="Derived from stored scores (legacy job)">#${clip.display_rank} (derived)</span> • `;
        } else if (derivedRanks[idx] != null) {
            rankBadge = `<span title="Derived from stored scores (legacy job)">#${derivedRanks[idx]} (derived)</span> • `;
        }
        return `
            <div class="clip-card" id="card-${clip.id}">
                <div class="clip-video-wrapper">
                    <span class="video-overlay-score">
                        <i class="fa-solid fa-fire"></i> ${rankBadge}${clip.virality_score}/100 VIRAL ${aiBadge}
                    </span>
                    <span class="video-overlay-time">
                        <i class="fa-regular fa-clock"></i> ${timeStr} (${clip.duration}s)
                    </span>
                    <video class="clip-video-player" controls preload="metadata" poster="${clip.thumb_url}">
                        <source src="${clip.video_url}" type="video/mp4">
                        ${clip.vtt_url ? `<track kind="subtitles" src="${clip.vtt_url}" srclang="en" label="English" default>` : ''}
                        Your browser does not support HTML5 video.
                    </video>
                </div>

                <div class="clip-content">
                    <h3 class="clip-title">${escapeHtml(clip.title)}</h3>
                    
                    <div class="clip-hook-box">
                        <strong>HOOK:</strong> "${escapeHtml(clip.hook)}"
                    </div>

                    <div class="metrics-row">
                        <span class="metric-pill" title="Hook Potential"><i class="fa-solid fa-magnet"></i> Hook ${hookPct}</span>
                        <span class="metric-pill" title="Unexpectedness"><i class="fa-solid fa-bolt"></i> Surprise ${unexpPct}</span>
                        <span class="metric-pill" title="Entertainment Value"><i class="fa-solid fa-face-laugh-squint"></i> Laugh ${entPct}</span>
                        <span class="metric-pill" title="Gameplay Intensity"><i class="fa-solid fa-crosshairs"></i> Action ${intensePct}</span>
                    </div>

                    <p class="clip-reason">
                        <i class="fa-solid fa-sparkles text-warning"></i> <strong>Why chosen:</strong> ${escapeHtml(clip.reason)}
                    </p>
                </div>

                <div class="clip-card-footer">
                    <button class="btn-card-action" onclick="copyText('${escapeHtml(clip.title)}', 'Title copied!')">
                        <i class="fa-regular fa-copy"></i> Title
                    </button>
                    <button class="btn-card-action" onclick="copyText('${escapeHtml(clip.description)}', 'Description & tags copied!')">
                        <i class="fa-solid fa-tags"></i> Tags
                    </button>
                    <a href="${clip.srt_url || '/api/clips/' + clip.id + '/srt'}" class="btn-card-action" download title="Download Subtitles (.SRT)">
                        <i class="fa-solid fa-closed-captioning"></i> Subs
                    </a>
                    <a href="/api/download/${clip.id}" class="btn-card-action btn-download-clip" download>
                        <i class="fa-solid fa-download"></i> MP4
                    </a>
                    <button class="btn-card-action" onclick="deleteClip('${clip.id}')" title="Delete Clip">
                        <i class="fa-solid fa-trash-can text-danger"></i>
                    </button>
                </div>
            </div>
        `;
    }).join('');
}

// Download All ZIP
function downloadAllClips() {
    if (!currentJobId) return;
    window.location.href = `/api/download_all/${currentJobId}`;
}

// Delete Clip
async function deleteClip(clipId) {
    if (!confirm("Are you sure you want to delete this clip?")) return;
    try {
        const res = await fetch(`/api/clips/${clipId}`, { method: 'DELETE' });
        if (res.ok) {
            const card = document.getElementById(`card-${clipId}`);
            if (card) card.remove();
            showToast("Clip deleted.");
        }
    } catch (e) {
        showToast("Failed to delete clip");
    }
}

// Copy to clipboard helper
function copyText(text, msg) {
    navigator.clipboard.writeText(text).then(() => {
        showToast(msg || "Copied to clipboard!");
    }).catch(err => {
        showToast("Copy failed: " + err);
    });
}

// Toast notification helper
function showToast(message) {
    const toast = document.getElementById('toast');
    toast.textContent = message;
    toast.classList.remove('hidden');
    setTimeout(() => {
        toast.classList.add('hidden');
    }, 3500);
}

// Toggle Logs Accordion
function toggleLogs() {
    const logs = document.getElementById('logs-body');
    const chevron = document.getElementById('logs-chevron');
    if (logs.style.display === 'none') {
        logs.style.display = 'block';
        chevron.classList.replace('fa-chevron-right', 'fa-chevron-down');
    } else {
        logs.style.display = 'none';
        chevron.classList.replace('fa-chevron-down', 'fa-chevron-right');
    }
}

function escapeHtml(text) {
    if (!text) return '';
    return text
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}
