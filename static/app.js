/** CramKit frontend logic */

let currentJobId = null;
let pollInterval = null;
let examFiles = [];
let refFiles = [];

// ── File upload ──────────────────────────────────────────────

function setupDropZone(zoneId, inputId, listId, countId, storage) {
  const zone = document.getElementById(zoneId);
  const input = document.getElementById(inputId);

  // Click triggers file input
  zone.addEventListener('click', (e) => {
    if (e.target === input) return; // don't loop
  });

  // File input change
  input.addEventListener('change', () => {
    const files = Array.from(input.files);
    if (!validateFiles(files)) return;
    storage.length = 0;
    storage.push(...files);
    renderFileList(listId, countId, zone, storage);
  });

  // Drag events
  zone.addEventListener('dragover', (e) => {
    e.preventDefault();
    e.stopPropagation();
    zone.classList.add('drag-over');
  });

  zone.addEventListener('dragleave', (e) => {
    e.preventDefault();
    e.stopPropagation();
    zone.classList.remove('drag-over');
  });

  zone.addEventListener('drop', (e) => {
    e.preventDefault();
    e.stopPropagation();
    zone.classList.remove('drag-over');
    const files = Array.from(e.dataTransfer.files).filter(f =>
      /\.(pdf|docx?|txt|md)$/i.test(f.name)
    );
    if (files.length === 0) {
      alert('暂不支持的文件类型，请上传 .pdf / .docx / .doc / .txt / .md 文件');
      return;
    }
    if (!validateFiles(files)) return;
    storage.length = 0;
    storage.push(...files);
    // Update the file input so FormData can capture them
    const dt = new DataTransfer();
    files.forEach(f => dt.items.add(f));
    input.files = dt.files;
    renderFileList(listId, countId, zone, storage);
  });
}

function validateFiles(files) {
  const maxSingle = 20 * 1024 * 1024;
  const oversized = files.filter(f => f.size > maxSingle);
  if (oversized.length > 0) {
    alert(`以下文件超过 20MB 限制：\n${oversized.map(f => f.name + ' (' + formatSize(f.size) + ')').join('\n')}`);
    return false;
  }
  const totalSize = files.reduce((s, f) => s + f.size, 0);
  if (totalSize > 100 * 1024 * 1024) {
    alert(`文件总大小 ${formatSize(totalSize)} 超过 100MB 限制，请分批上传`);
    return false;
  }
  return true;
}

function renderFileList(listId, countId, zone, files) {
  const list = document.getElementById(listId);
  const count = document.getElementById(countId);

  if (files.length === 0) {
    list.classList.add('hidden');
    list.innerHTML = '';
    count.classList.add('hidden');
    zone.classList.remove('has-files');
    return;
  }

  zone.classList.add('has-files');
  count.classList.remove('hidden');
  count.querySelector('span').textContent = files.length;
  list.classList.remove('hidden');
  list.innerHTML = files.map((f, i) =>
    `<li class="text-xs text-gray-600 flex items-center gap-1">
      <span class="text-gray-400">${getFileIcon(f.name)}</span>
      <span class="truncate max-w-[200px]">${f.name}</span>
      <span class="text-gray-400 ml-auto">${formatSize(f.size)}</span>
      <button class="text-red-400 hover:text-red-600 ml-1" onclick="event.stopPropagation(); removeFile('${listId}', '${countId}', '${zone.id}', ${i})">&times;</button>
    </li>`
  ).join('');
}

function removeFile(listId, countId, zoneId, index) {
  const zone = document.getElementById(zoneId);
  const storage = zone.id === 'exam-zone' ? examFiles : refFiles;
  storage.splice(index, 1);
  const dt = new DataTransfer();
  storage.forEach(f => dt.items.add(f));
  const inputId = zone.id === 'exam-zone' ? 'exam-input' : 'ref-input';
  document.getElementById(inputId).files = dt.files;
  renderFileList(listId, countId, zone, storage);
}

function getFileIcon(name) {
  const ext = name.split('.').pop().toLowerCase();
  const icons = { pdf: '📕', doc: '📘', docx: '📘', txt: '📄', md: '📝' };
  return icons[ext] || '📎';
}

function formatSize(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
}

// ── Generation flow ──────────────────────────────────────────

async function startGeneration() {
  const subject = document.getElementById('subject').value.trim();
  if (!subject) { alert('请先输入学科名称'); return; }
  if (examFiles.length === 0) { alert('请上传至少一份真题文件'); return; }
  if (refFiles.length === 0) { alert('请上传至少一份参考资料'); return; }

  const btn = document.getElementById('generate-btn');
  btn.disabled = true;
  btn.textContent = '上传文件中...';

  // Step 1: Upload files
  const form = new FormData();
  form.append('subject', subject);
  examFiles.forEach(f => form.append('files', f));
  refFiles.forEach(f => form.append('files', f));

  let resp;
  try {
    resp = await fetch('/api/upload', { method: 'POST', body: form });
  } catch (e) {
    alert('上传失败，请检查网络连接');
    btn.disabled = false;
    btn.textContent = '生成背诵清单';
    return;
  }

  const data = await resp.json();

  if (resp.status === 402) {
    // Quota exhausted
    btn.disabled = false;
    btn.textContent = '生成背诵清单';
    showActivateModal();
    return;
  }

  if (data.error) {
    alert(data.error);
    btn.disabled = false;
    btn.textContent = '生成背诵清单';
    return;
  }

  currentJobId = data.job_id;
  updateQuotaBadge(data.quota);

  // Step 2: Start processing
  btn.textContent = '正在处理...';

  try {
    resp = await fetch('/api/process', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ job_id: currentJobId }),
    });
  } catch (e) {
    alert('启动处理失败');
    btn.disabled = false;
    btn.textContent = '生成背诵清单';
    return;
  }

  const startData = await resp.json();
  if (startData.error) {
    alert(startData.error);
    btn.disabled = false;
    btn.textContent = '生成背诵清单';
    return;
  }

  // Show progress section
  btn.classList.add('hidden');
  document.getElementById('progress-section').classList.remove('hidden');
  document.getElementById('status-text').textContent = '正在提取文件...';
  document.getElementById('status-detail').textContent = '';
  updateProgressBar(5);

  // Poll for status
  pollInterval = setInterval(pollStatus, 1500);
}

async function pollStatus() {
  if (!currentJobId) return;

  let data;
  try {
    const resp = await fetch(`/api/status/${currentJobId}`);
    data = await resp.json();
  } catch (e) {
    return; // network hiccup, retry next poll
  }

  if (data.error) {
    clearInterval(pollInterval);
    showError(data.error);
    return;
  }

  document.getElementById('status-text').textContent = data.progress || data.status;

  // Progress bar mapping
  const statusMap = {
    'pending': 10, 'extracting': 15, 'analyzing': 25,
    'generating': 80, 'done': 100,
  };
  const pct = statusMap[data.status] || 50;
  updateProgressBar(pct);

  // Show stats when available
  if (data.n_exams || data.n_refs || data.total_chars) {
    document.getElementById('stats-row').classList.remove('hidden');
    document.getElementById('stat-exams').textContent = data.n_exams || '-';
    document.getElementById('stat-refs').textContent = data.n_refs || '-';
    document.getElementById('stat-chars').textContent = data.total_chars
      ? (data.total_chars / 1000).toFixed(0) + 'k'
      : '-';
  }

  if (data.status === 'done') {
    clearInterval(pollInterval);
    document.getElementById('status-icon').textContent = '✅';
    updateProgressBar(100);
    document.getElementById('progress-pct').textContent = '100%';
    document.getElementById('download-btn').classList.remove('hidden');
    document.getElementById('status-detail').textContent = '';
  }

  if (data.status === 'failed') {
    clearInterval(pollInterval);
    document.getElementById('status-icon').textContent = '❌';
    showError(data.error || '处理失败，请重试');
  }
}

function updateProgressBar(pct) {
  document.getElementById('progress-bar').style.width = pct + '%';
  document.getElementById('progress-pct').textContent = pct + '%';
}

function showError(msg) {
  const el = document.getElementById('error-msg');
  el.classList.remove('hidden');
  el.textContent = msg;
  document.getElementById('status-text').textContent = '出错了';
}

async function downloadDocx() {
  if (!currentJobId) return;
  window.location.href = `/api/download/${currentJobId}`;
}

// ── Activation ───────────────────────────────────────────────

function showActivateModal() {
  document.getElementById('activate-modal').classList.remove('hidden');
  document.getElementById('activate-feedback').classList.add('hidden');
  document.getElementById('activate-input').value = '';
}

function closeActivateModal() {
  document.getElementById('activate-modal').classList.add('hidden');
}

async function submitActivation() {
  const code = document.getElementById('activate-input').value.trim();
  if (!code) return;

  const fb = document.getElementById('activate-feedback');
  try {
    const resp = await fetch('/api/activate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code }),
    });
    const data = await resp.json();
    fb.classList.remove('hidden', 'text-green-600', 'text-red-600');
    if (data.success) {
      fb.classList.add('text-green-600');
      fb.textContent = data.message;
      // Refresh quota and close after delay
      updateQuotaBadge({ unlimited: true });
      setTimeout(closeActivateModal, 1500);
    } else {
      fb.classList.add('text-red-600');
      fb.textContent = data.message;
    }
  } catch (e) {
    fb.classList.remove('hidden');
    fb.classList.add('text-red-600');
    fb.textContent = '网络错误，请重试';
  }
}

// ── Quota ────────────────────────────────────────────────────

async function updateQuotaBadge(quotaData) {
  const badge = document.getElementById('quota-badge');
  if (quotaData && quotaData.unlimited) {
    badge.textContent = '已激活 · 无限使用';
    badge.className = 'text-xs bg-indigo-50 text-indigo-700 px-3 py-1 rounded-full';
  } else if (quotaData) {
    const rem = quotaData.remaining ?? 1;
    if (rem > 0) {
      badge.textContent = `剩余免费：${rem} 次`;
      badge.className = 'text-xs bg-green-50 text-green-700 px-3 py-1 rounded-full';
    } else {
      badge.textContent = '免费次数已用完';
      badge.className = 'text-xs bg-red-50 text-red-700 px-3 py-1 rounded-full';
    }
  }
}

// Initial quota check
fetch('/api/quota')
  .then(r => r.json())
  .then(d => updateQuotaBadge(d))
  .catch(() => {});

// ── Init ─────────────────────────────────────────────────────

setupDropZone('exam-zone', 'exam-input', 'exam-list', 'exam-count', examFiles);
setupDropZone('ref-zone', 'ref-input', 'ref-list', 'ref-count', refFiles);

// Close modal on overlay click
document.getElementById('activate-modal').addEventListener('click', function(e) {
  if (e.target === this) closeActivateModal();
});
