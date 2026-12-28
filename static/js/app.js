/* Document Vault — Frontend Controller (Vanilla JS) */
(() => {
  "use strict";

  const ALLOWED_EXTENSIONS = new Set([".pdf", ".png", ".jpg", ".jpeg", ".docx", ".txt"]);
  const MAX_UPLOAD_MB = Number(document.body.dataset.maxUploadMb) || 20;
  const MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024;

  const state = {
    view: "dashboard",
    search: "",
    fileType: "",
    sort: "newest",
    documents: [],
    summary: null,
    selectedDocument: null,
    pendingDelete: null,
    searchTimer: null,
  };

  // Element references
  const el = {
    sidebar: document.getElementById("sidebar"),
    sidebarBackdrop: document.getElementById("sidebarBackdrop"),
    openSidebarBtn: document.getElementById("openSidebarBtn"),
    closeSidebarBtn: document.getElementById("closeSidebarBtn"),
    navItems: Array.from(document.querySelectorAll(".nav-item")),
    sidebarDocBadge: document.getElementById("sidebarDocBadge"),

    pageTitle: document.getElementById("pageTitle"),
    pageSubtitle: document.getElementById("pageSubtitle"),
    searchInput: document.getElementById("searchInput"),
    clearSearchBtn: document.getElementById("clearSearchBtn"),
    openUploadBtn: document.getElementById("openUploadBtn"),

    dbStatusPill: document.getElementById("dbStatusPill"),
    s3StatusPill: document.getElementById("s3StatusPill"),
    refreshHealthBtn: document.getElementById("refreshHealthBtn"),
    healthBanner: document.getElementById("healthBanner"),
    healthBannerText: document.getElementById("healthBannerText"),
    dismissHealthBanner: document.getElementById("dismissHealthBanner"),

    statsSection: document.getElementById("statsSection"),
    statTotalDocs: document.getElementById("statTotalDocs"),
    statStorageUsed: document.getElementById("statStorageUsed"),
    statRecentUploads: document.getElementById("statRecentUploads"),
    statActiveTypes: document.getElementById("statActiveTypes"),

    uploadSection: document.getElementById("uploadSection"),
    dropzone: document.getElementById("dropzone"),
    fileInput: document.getElementById("fileInput"),
    uploadQueue: document.getElementById("uploadQueue"),

    recentSection: document.getElementById("recentSection"),
    recentGrid: document.getElementById("recentGrid"),
    viewAllFromRecentBtn: document.getElementById("viewAllFromRecentBtn"),

    documentsSection: document.getElementById("documentsSection"),
    filteredCountBadge: document.getElementById("filteredCountBadge"),
    filterChips: Array.from(document.querySelectorAll(".chip")),
    sortSelect: document.getElementById("sortSelect"),
    refreshDocsBtn: document.getElementById("refreshDocsBtn"),
    documentsTable: document.getElementById("documentsTable"),
    documentsTbody: document.getElementById("documentsTbody"),
    emptyState: document.getElementById("emptyState"),
    emptyUploadBtn: document.getElementById("emptyUploadBtn"),
    noResultsState: document.getElementById("noResultsState"),
    resetFiltersBtn: document.getElementById("resetFiltersBtn"),
    tableLoading: document.getElementById("tableLoading"),

    detailsModal: document.getElementById("detailsModal"),
    detailFilename: document.getElementById("detailFilename"),
    detailId: document.getElementById("detailId"),
    detailSize: document.getElementById("detailSize"),
    detailMime: document.getElementById("detailMime"),
    detailUploaded: document.getElementById("detailUploaded"),
    detailS3Key: document.getElementById("detailS3Key"),
    copyKeyBtn: document.getElementById("copyKeyBtn"),
    detailDownloadBtn: document.getElementById("detailDownloadBtn"),
    detailDeleteBtn: document.getElementById("detailDeleteBtn"),

    deleteModal: document.getElementById("deleteModal"),
    deleteTargetName: document.getElementById("deleteTargetName"),
    confirmDeleteBtn: document.getElementById("confirmDeleteBtn"),

    toastContainer: document.getElementById("toastContainer"),
  };

  /* -------------------- Utilities -------------------- */

  function formatBytes(bytes) {
    const value = Number(bytes) || 0;
    if (value === 0) return "0 B";
    const units = ["B", "KB", "MB", "GB", "TB"];
    const exp = Math.min(Math.floor(Math.log(value) / Math.log(1024)), units.length - 1);
    const scaled = value / Math.pow(1024, exp);
    return `${exp === 0 ? scaled : scaled.toFixed(scaled >= 100 ? 0 : 1)} ${units[exp]}`;
  }

  function getExtension(filename) {
    const idx = filename.lastIndexOf(".");
    if (idx === -1) return "";
    return filename.slice(idx).toLowerCase();
  }

  function getBadgeMeta(filename) {
    const ext = getExtension(filename).replace(".", "");
    if (ext === "pdf") return { label: "PDF", cls: "pdf" };
    if (ext === "png") return { label: "PNG", cls: "img" };
    if (ext === "jpg" || ext === "jpeg") return { label: "JPG", cls: "img" };
    if (ext === "docx") return { label: "DOCX", cls: "docx" };
    if (ext === "txt") return { label: "TXT", cls: "txt" };
    return { label: ext.toUpperCase() || "FILE", cls: "txt" };
  }

  function formatDate(isoString) {
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) return "—";
    return date.toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function formatRelativeTime(isoString) {
    const date = new Date(isoString);
    const diffSec = Math.round((Date.now() - date.getTime()) / 1000);
    if (diffSec < 60) return "Just now";
    if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`;
    if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`;
    if (diffSec < 604800) return `${Math.floor(diffSec / 86400)}d ago`;
    return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  function createSvgIcon(paths) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    paths.forEach((d) => {
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("d", d);
      svg.appendChild(path);
    });
    return svg;
  }

  function showToast(message, type = "info", durationMs = 4200) {
    const toast = document.createElement("div");
    toast.className = `toast ${type}`;

    const text = document.createElement("div");
    text.className = "toast-message";
    text.textContent = message;

    const closeBtn = document.createElement("button");
    closeBtn.className = "toast-close";
    closeBtn.type = "button";
    closeBtn.setAttribute("aria-label", "Dismiss notification");
    closeBtn.textContent = "×";

    const dismiss = () => {
      toast.remove();
    };
    closeBtn.addEventListener("click", dismiss);

    toast.appendChild(text);
    toast.appendChild(closeBtn);
    el.toastContainer.appendChild(toast);

    window.setTimeout(dismiss, durationMs);
  }

  async function parseErrorDetail(response, fallbackMessage) {
    try {
      const data = await response.json();
      if (data && typeof data.detail === "string") {
        return data.detail;
      }
    } catch {
      // Ignore JSON parse failure and return fallback.
    }
    return fallbackMessage;
  }

  /* -------------------- Navigation & Modals -------------------- */

  function setView(viewName) {
    state.view = viewName;
    el.navItems.forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === viewName);
    });

    const meta = {
      dashboard: {
        title: "Dashboard",
        subtitle: "Manage your private documents stored in Amazon S3",
      },
      documents: {
        title: "All Documents",
        subtitle: "Search, inspect, download, and manage uploaded files",
      },
      upload: {
        title: "Upload Files",
        subtitle: "Upload documents securely to your private Amazon S3 bucket",
      },
    }[viewName];

    el.pageTitle.textContent = meta.title;
    el.pageSubtitle.textContent = meta.subtitle;

    el.statsSection.hidden = viewName !== "dashboard";
    el.uploadSection.hidden = viewName === "documents";
    el.documentsSection.hidden = viewName === "upload";
    updateRecentVisibility();

    closeMobileSidebar();
  }

  function openMobileSidebar() {
    el.sidebar.classList.add("open");
    el.sidebarBackdrop.hidden = false;
  }

  function closeMobileSidebar() {
    el.sidebar.classList.remove("open");
    el.sidebarBackdrop.hidden = true;
  }

  function openModal(modalEl) {
    modalEl.hidden = false;
    document.body.style.overflow = "hidden";
  }

  function closeModal(modalEl) {
    modalEl.hidden = true;
    document.body.style.overflow = "";
  }

  /* -------------------- Health Check -------------------- */

  function setStatusPill(pillEl, ok, label) {
    pillEl.className = `status-pill ${ok ? "ok" : "error"}`;
    pillEl.textContent = label;
  }

  async function checkHealth(showToastOnClick = false) {
    el.dbStatusPill.className = "status-pill checking";
    el.dbStatusPill.textContent = "Checking";
    el.s3StatusPill.className = "status-pill checking";
    el.s3StatusPill.textContent = "Checking";

    try {
      const response = await fetch("/api/health", { cache: "no-store" });
      const data = await response.json();

      const dbOk = data.database === "connected";
      const s3Ok = data.s3 === "connected";

      setStatusPill(el.dbStatusPill, dbOk, dbOk ? "Connected" : "Offline");
      setStatusPill(
        el.s3StatusPill,
        s3Ok,
        s3Ok ? "Connected" : data.s3 === "not_configured" ? "Unconfigured" : "Error"
      );

      if (!dbOk || !s3Ok) {
        const issues = [];
        if (!dbOk) issues.push("PostgreSQL is unavailable");
        if (!s3Ok) {
          issues.push(
            data.s3 === "not_configured"
              ? "Amazon S3 bucket is not configured in .env"
              : `Amazon S3 check failed (${data.s3})`
          );
        }
        el.healthBannerText.textContent = `${issues.join(" • ")}. Check your .env settings and README setup guide.`;
        el.healthBanner.hidden = false;
      } else {
        el.healthBanner.hidden = true;
      }

      if (showToastOnClick) {
        showToast(
          dbOk && s3Ok ? "PostgreSQL and Amazon S3 are connected." : "One or more services reported issues.",
          dbOk && s3Ok ? "success" : "error"
        );
      }
    } catch {
      setStatusPill(el.dbStatusPill, false, "Offline");
      setStatusPill(el.s3StatusPill, false, "Offline");
      el.healthBannerText.textContent = "Cannot reach the FastAPI backend server.";
      el.healthBanner.hidden = false;
    }
  }

  /* -------------------- Document Fetching & Rendering -------------------- */

  function updateRecentVisibility() {
    const show =
      state.view === "dashboard" &&
      !state.search.trim() &&
      !state.fileType &&
      state.documents.length > 0;
    el.recentSection.hidden = !show;
  }

  function renderSummary(summary) {
    if (!summary) return;
    el.statTotalDocs.textContent = summary.total_documents.toLocaleString();
    el.sidebarDocBadge.textContent = summary.total_documents.toLocaleString();
    el.statStorageUsed.textContent = formatBytes(summary.total_storage_bytes);
    el.statRecentUploads.textContent = summary.recent_uploads_count.toLocaleString();
    el.statActiveTypes.textContent = Object.keys(summary.type_counts || {}).length.toString();
  }

  function renderRecent(docs) {
    el.recentGrid.innerHTML = "";
    const recent = docs.slice(0, 4);
    recent.forEach((doc) => {
      const badgeMeta = getBadgeMeta(doc.filename);

      const card = document.createElement("button");
      card.type = "button";
      card.className = "recent-card";
      card.addEventListener("click", () => openDetails(doc.id));

      const badge = document.createElement("div");
      badge.className = `file-badge ${badgeMeta.cls}`;
      badge.textContent = badgeMeta.label;

      const info = document.createElement("div");
      info.className = "recent-info";

      const name = document.createElement("div");
      name.className = "recent-name";
      name.textContent = doc.filename;
      name.title = doc.filename;

      const meta = document.createElement("div");
      meta.className = "recent-meta";
      meta.textContent = `${formatBytes(doc.file_size)} • ${formatRelativeTime(doc.uploaded_at)}`;

      info.appendChild(name);
      info.appendChild(meta);
      card.appendChild(badge);
      card.appendChild(info);
      el.recentGrid.appendChild(card);
    });
    updateRecentVisibility();
  }

  function renderDocumentsTable(docs, summary) {
    el.documentsTbody.innerHTML = "";
    const count = docs.length;
    el.filteredCountBadge.textContent = `${count} ${count === 1 ? "file" : "files"}`;

    const hasTotalDocs = (summary?.total_documents ?? 0) > 0;
    const isFiltered = Boolean(state.search.trim() || state.fileType);

    if (count === 0) {
      el.documentsTable.hidden = true;
      el.emptyState.hidden = hasTotalDocs || isFiltered;
      el.noResultsState.hidden = !(hasTotalDocs || isFiltered);
      return;
    }

    el.documentsTable.hidden = false;
    el.emptyState.hidden = true;
    el.noResultsState.hidden = true;

    docs.forEach((doc) => {
      const badgeMeta = getBadgeMeta(doc.filename);
      const tr = document.createElement("tr");

      // Filename column
      const tdFile = document.createElement("td");
      const fileCell = document.createElement("div");
      fileCell.className = "file-cell";

      const badge = document.createElement("div");
      badge.className = `file-badge ${badgeMeta.cls}`;
      badge.textContent = badgeMeta.label;

      const linkBtn = document.createElement("button");
      linkBtn.type = "button";
      linkBtn.className = "file-link";
      linkBtn.textContent = doc.filename;
      linkBtn.title = doc.filename;
      linkBtn.addEventListener("click", () => openDetails(doc.id));

      fileCell.appendChild(badge);
      fileCell.appendChild(linkBtn);
      tdFile.appendChild(fileCell);

      // Type column
      const tdType = document.createElement("td");
      const typeTag = document.createElement("span");
      typeTag.className = "type-tag";
      typeTag.textContent = badgeMeta.label;
      tdType.appendChild(typeTag);

      // Size column
      const tdSize = document.createElement("td");
      tdSize.textContent = formatBytes(doc.file_size);

      // Uploaded column
      const tdDate = document.createElement("td");
      tdDate.textContent = formatDate(doc.uploaded_at);

      // Actions column
      const tdActions = document.createElement("td");
      tdActions.className = "col-actions";
      const group = document.createElement("div");
      group.className = "action-group";

      const viewBtn = document.createElement("button");
      viewBtn.type = "button";
      viewBtn.className = "icon-btn";
      viewBtn.title = "View details";
      viewBtn.setAttribute("aria-label", `View details for ${doc.filename}`);
      viewBtn.appendChild(
        createSvgIcon([
          "M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z",
          "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
        ])
      );
      viewBtn.addEventListener("click", () => openDetails(doc.id));

      const downloadBtn = document.createElement("button");
      downloadBtn.type = "button";
      downloadBtn.className = "icon-btn";
      downloadBtn.title = "Download via S3 pre-signed URL";
      downloadBtn.setAttribute("aria-label", `Download ${doc.filename}`);
      downloadBtn.appendChild(
        createSvgIcon([
          "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4",
          "M7 10l5 5 5-5",
          "M12 15V3",
        ])
      );
      downloadBtn.addEventListener("click", () => downloadDocument(doc.id, doc.filename));

      const deleteBtn = document.createElement("button");
      deleteBtn.type = "button";
      deleteBtn.className = "icon-btn danger";
      deleteBtn.title = "Delete document";
      deleteBtn.setAttribute("aria-label", `Delete ${doc.filename}`);
      deleteBtn.appendChild(
        createSvgIcon([
          "M3 6h18",
          "M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6",
          "M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2",
        ])
      );
      deleteBtn.addEventListener("click", () => promptDelete(doc));

      group.appendChild(viewBtn);
      group.appendChild(downloadBtn);
      group.appendChild(deleteBtn);
      tdActions.appendChild(group);

      tr.appendChild(tdFile);
      tr.appendChild(tdType);
      tr.appendChild(tdSize);
      tr.appendChild(tdDate);
      tr.appendChild(tdActions);
      el.documentsTbody.appendChild(tr);
    });
  }

  async function fetchDocuments() {
    el.tableLoading.hidden = false;
    el.documentsTable.hidden = true;
    el.emptyState.hidden = true;
    el.noResultsState.hidden = true;

    const params = new URLSearchParams();
    if (state.search.trim()) params.set("search", state.search.trim());
    if (state.fileType) params.set("file_type", state.fileType);
    if (state.sort) params.set("sort", state.sort);

    try {
      const response = await fetch(`/api/documents?${params.toString()}`, {
        cache: "no-store",
      });
      if (!response.ok) {
        const msg = await parseErrorDetail(response, "Failed to load documents.");
        throw new Error(msg);
      }

      const data = await response.json();
      state.documents = data.items || [];
      state.summary = data.summary || null;

      renderSummary(state.summary);
      renderRecent(state.documents);
      renderDocumentsTable(state.documents, state.summary);
    } catch (err) {
      el.tableLoading.hidden = true;
      el.documentsTable.hidden = true;
      el.emptyState.hidden = false;
      showToast(err.message || "Could not load documents.", "error");
      return;
    } finally {
      el.tableLoading.hidden = true;
    }
  }

  /* -------------------- Document Actions -------------------- */

  async function openDetails(documentId) {
    try {
      const response = await fetch(`/api/documents/${documentId}`, {
        cache: "no-store",
      });
      if (!response.ok) {
        const msg = await parseErrorDetail(response, "Could not fetch document details.");
        throw new Error(msg);
      }

      const doc = await response.json();
      state.selectedDocument = doc;
      el.detailFilename.textContent = doc.filename;
      el.detailId.textContent = `#${doc.id}`;
      el.detailSize.textContent = formatBytes(doc.file_size);
      el.detailMime.textContent = doc.content_type;
      el.detailUploaded.textContent = formatDate(doc.uploaded_at);
      el.detailS3Key.textContent = doc.s3_key;
      openModal(el.detailsModal);
    } catch (err) {
      showToast(err.message || "Failed to load document details.", "error");
    }
  }

  async function downloadDocument(documentId, filename) {
    try {
      const response = await fetch(`/api/documents/${documentId}/download`, {
        cache: "no-store",
      });
      if (!response.ok) {
        const msg = await parseErrorDetail(response, "Could not generate download link.");
        throw new Error(msg);
      }

      const data = await response.json();
      const link = document.createElement("a");
      link.href = data.download_url;
      link.download = data.filename || filename;
      link.rel = "noopener noreferrer";
      document.body.appendChild(link);
      link.click();
      link.remove();

      showToast(`Download started for "${data.filename || filename}".`, "success");
    } catch (err) {
      showToast(err.message || "Download failed.", "error");
    }
  }

  function promptDelete(doc) {
    state.pendingDelete = doc;
    el.deleteTargetName.textContent = doc.filename;
    openModal(el.deleteModal);
  }

  async function confirmDelete() {
    if (!state.pendingDelete) return;
    const target = state.pendingDelete;

    el.confirmDeleteBtn.disabled = true;
    el.confirmDeleteBtn.textContent = "Deleting...";

    try {
      const response = await fetch(`/api/documents/${target.id}`, {
        method: "DELETE",
      });
      if (!response.ok) {
        const msg = await parseErrorDetail(response, "Failed to delete document.");
        throw new Error(msg);
      }

      closeModal(el.deleteModal);
      if (state.selectedDocument?.id === target.id) {
        closeModal(el.detailsModal);
        state.selectedDocument = null;
      }
      state.pendingDelete = null;

      showToast(`Deleted "${target.filename}" from S3 and PostgreSQL.`, "success");
      await fetchDocuments();
    } catch (err) {
      showToast(err.message || "Could not delete document.", "error");
    } finally {
      el.confirmDeleteBtn.disabled = false;
      el.confirmDeleteBtn.textContent = "Delete Permanently";
    }
  }

  /* -------------------- File Uploads (XHR with Progress) -------------------- */

  function createQueueRow(filename) {
    const item = document.createElement("div");
    item.className = "upload-item";

    const header = document.createElement("div");
    header.className = "upload-item-header";

    const name = document.createElement("span");
    name.className = "upload-item-name";
    name.textContent = filename;

    const status = document.createElement("span");
    status.className = "upload-item-status";
    status.textContent = "0%";

    header.appendChild(name);
    header.appendChild(status);

    const track = document.createElement("div");
    track.className = "progress-track";

    const bar = document.createElement("div");
    bar.className = "progress-bar";

    track.appendChild(bar);
    item.appendChild(header);
    item.appendChild(track);
    el.uploadQueue.appendChild(item);
    el.uploadQueue.hidden = false;

    return { item, status, bar };
  }

  function validateFileClientSide(file) {
    const ext = getExtension(file.name);
    if (!ALLOWED_EXTENSIONS.has(ext)) {
      return `Unsupported file type "${ext || "unknown"}". Allowed: PDF, PNG, JPG, JPEG, DOCX, TXT.`;
    }
    if (file.size === 0) {
      return `"${file.name}" is empty and cannot be uploaded.`;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      return `"${file.name}" exceeds the ${MAX_UPLOAD_MB} MB limit.`;
    }
    return null;
  }

  function uploadSingleFile(file) {
    return new Promise((resolve) => {
      const validationError = validateFileClientSide(file);
      if (validationError) {
        showToast(validationError, "error");
        resolve(false);
        return;
      }

      const row = createQueueRow(file.name);
      const formData = new FormData();
      formData.append("file", file, file.name);

      const xhr = new XMLHttpRequest();
      xhr.open("POST", "/api/documents/upload");

      xhr.upload.addEventListener("progress", (event) => {
        if (!event.lengthComputable) return;
        const pct = Math.min(99, Math.round((event.loaded / event.total) * 100));
        row.bar.style.width = `${pct}%`;
        row.status.textContent =
          pct >= 99 ? "Saving to S3..." : `${pct}% (${formatBytes(event.loaded)} / ${formatBytes(event.total)})`;
      });

      xhr.addEventListener("load", () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          row.item.classList.add("success");
          row.bar.style.width = "100%";
          row.status.textContent = "Uploaded";
          showToast(`"${file.name}" uploaded successfully.`, "success");
          window.setTimeout(() => {
            row.item.remove();
            if (el.uploadQueue.children.length === 0) {
              el.uploadQueue.hidden = true;
            }
          }, 3000);
          resolve(true);
        } else {
          let detail = "Upload failed.";
          try {
            const payload = JSON.parse(xhr.responseText);
            if (payload?.detail) detail = payload.detail;
          } catch {
            // Keep default message
          }
          row.item.classList.add("error");
          row.bar.style.width = "100%";
          row.status.textContent = "Failed";
          showToast(detail, "error", 5500);
          window.setTimeout(() => {
            row.item.remove();
            if (el.uploadQueue.children.length === 0) {
              el.uploadQueue.hidden = true;
            }
          }, 6000);
          resolve(false);
        }
      });

      xhr.addEventListener("error", () => {
        row.item.classList.add("error");
        row.bar.style.width = "100%";
        row.status.textContent = "Network error";
        showToast(`Network error while uploading "${file.name}".`, "error");
        resolve(false);
      });

      xhr.send(formData);
    });
  }

  async function handleSelectedFiles(fileList) {
    const files = Array.from(fileList || []);
    if (files.length === 0) return;

    if (state.view === "documents") {
      setView("dashboard");
    }

    let anySuccess = false;
    for (const file of files) {
      const ok = await uploadSingleFile(file);
      if (ok) anySuccess = true;
    }
    el.fileInput.value = "";

    if (anySuccess) {
      await fetchDocuments();
    }
  }

  /* -------------------- Event Binding -------------------- */

  function bindEvents() {
    el.navItems.forEach((btn) => {
      btn.addEventListener("click", () => setView(btn.dataset.view));
    });

    el.openSidebarBtn.addEventListener("click", openMobileSidebar);
    el.closeSidebarBtn.addEventListener("click", closeMobileSidebar);
    el.sidebarBackdrop.addEventListener("click", closeMobileSidebar);

    el.openUploadBtn.addEventListener("click", () => el.fileInput.click());
    el.emptyUploadBtn.addEventListener("click", () => el.fileInput.click());
    el.viewAllFromRecentBtn.addEventListener("click", () => setView("documents"));

    el.dropzone.addEventListener("click", () => el.fileInput.click());
    el.dropzone.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        el.fileInput.click();
      }
    });

    ["dragenter", "dragover"].forEach((eventName) => {
      el.dropzone.addEventListener(eventName, (event) => {
        event.preventDefault();
        event.stopPropagation();
        el.dropzone.classList.add("drag-over");
      });
    });

    ["dragleave", "drop"].forEach((eventName) => {
      el.dropzone.addEventListener(eventName, (event) => {
        event.preventDefault();
        event.stopPropagation();
        el.dropzone.classList.remove("drag-over");
      });
    });

    el.dropzone.addEventListener("drop", (event) => {
      if (event.dataTransfer?.files?.length) {
        handleSelectedFiles(event.dataTransfer.files);
      }
    });

    el.fileInput.addEventListener("change", (event) => {
      handleSelectedFiles(event.target.files);
    });

    // Search with debounce
    el.searchInput.addEventListener("input", () => {
      const value = el.searchInput.value;
      el.clearSearchBtn.hidden = !value;
      window.clearTimeout(state.searchTimer);
      state.searchTimer = window.setTimeout(() => {
        state.search = value;
        if (state.view === "upload") setView("documents");
        fetchDocuments();
      }, 250);
    });

    el.clearSearchBtn.addEventListener("click", () => {
      el.searchInput.value = "";
      el.clearSearchBtn.hidden = true;
      state.search = "";
      fetchDocuments();
      el.searchInput.focus();
    });

    // Type filter chips
    el.filterChips.forEach((chip) => {
      chip.addEventListener("click", () => {
        el.filterChips.forEach((c) => c.classList.remove("active"));
        chip.classList.add("active");
        state.fileType = chip.dataset.type || "";
        fetchDocuments();
      });
    });

    el.sortSelect.addEventListener("change", () => {
      state.sort = el.sortSelect.value;
      fetchDocuments();
    });

    el.refreshDocsBtn.addEventListener("click", fetchDocuments);
    el.refreshHealthBtn.addEventListener("click", () => checkHealth(true));
    el.dismissHealthBanner.addEventListener("click", () => {
      el.healthBanner.hidden = true;
    });

    el.resetFiltersBtn.addEventListener("click", () => {
      el.searchInput.value = "";
      el.clearSearchBtn.hidden = true;
      state.search = "";
      state.fileType = "";
      el.filterChips.forEach((c) => c.classList.toggle("active", !c.dataset.type));
      fetchDocuments();
    });

    // Modal controls
    document.querySelectorAll("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = document.getElementById(btn.dataset.closeModal);
        if (target) closeModal(target);
      });
    });

    [el.detailsModal, el.deleteModal].forEach((backdrop) => {
      backdrop.addEventListener("click", (event) => {
        if (event.target === backdrop) closeModal(backdrop);
      });
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        closeModal(el.detailsModal);
        closeModal(el.deleteModal);
        closeMobileSidebar();
      }
    });

    el.copyKeyBtn.addEventListener("click", async () => {
      if (!state.selectedDocument) return;
      try {
        await navigator.clipboard.writeText(state.selectedDocument.s3_key);
        showToast("S3 object key copied to clipboard.", "info", 2200);
      } catch {
        showToast("Could not copy automatically. Select the key text to copy.", "error");
      }
    });

    el.detailDownloadBtn.addEventListener("click", () => {
      if (state.selectedDocument) {
        downloadDocument(state.selectedDocument.id, state.selectedDocument.filename);
      }
    });

    el.detailDeleteBtn.addEventListener("click", () => {
      if (state.selectedDocument) {
        promptDelete(state.selectedDocument);
      }
    });

    el.confirmDeleteBtn.addEventListener("click", confirmDelete);
  }

  /* -------------------- Init -------------------- */

  bindEvents();
  checkHealth();
  fetchDocuments();
})();
