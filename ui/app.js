const $ = (id) => document.getElementById(id);

const state = {
  serial: null,
  devices: [],
  apps: [],
  view: [],
  selected: null,
  batch: false,
  sel: new Set(),
  filter: { kind: "all", onlyDisabled: false, q: "", sort: "name" },
  metaTotal: 0,
  metaDone: 0,
  scanning: false,
  info: null,
  mode: "apps",
  procs: [],
  procSel: null,
  procMem: {},
  procStats: {},
  auto: true,
  ticker: null,
  ticking: false
};

const api = () => window.pywebview.api;

const AVATAR_COLORS = ["#3B82F6", "#8B5CF6", "#EC4899", "#F59E0B", "#10B981", "#06B6D4", "#EF4444", "#6366F1", "#14B8A6"];

function avatarColor(pkg) {
  let h = 0;
  for (let i = 0; i < pkg.length; i++) h = (h * 31 + pkg.charCodeAt(i)) >>> 0;
  return AVATAR_COLORS[h % AVATAR_COLORS.length];
}

function initials(app) {
  const name = app.display || app.label || app.package;
  const seg = name.split(".").pop();
  return (seg[0] || "?").toUpperCase();
}

function iconHtml(app, big) {
  const cls = big ? "app-icon big" : "app-icon";
  if (app.icon) return `<div class="${cls}"><img src="${app.icon}" alt=""></div>`;
  const color = avatarColor(app.package);
  return `<div class="${cls}" style="background:${color}1f;color:${color};border-color:${color}33">${initials(app)}</div>`;
}

function fmtSize(kb) {
  if (!kb) return "—";
  if (kb >= 1048576) return (kb / 1048576).toFixed(2) + " GB";
  if (kb >= 1024) return (kb / 1024).toFixed(kb / 1024 >= 100 ? 0 : 1) + " MB";
  return kb + " KB";
}

function fmtDate(s) {
  if (!s) return "—";
  return s.replace(/:\d\d$/, "");
}

/* ---------------- 启动 ---------------- */
window.addEventListener("pywebviewready", init);

async function init() {
  const theme = LS.get("adb.theme", "dark");
  document.documentElement.dataset.theme = theme;
  applyI18n();
  bindUI();
  addLog("UI ready · " + new Date().toLocaleTimeString(), "dim");

  try {
    state.info = await api().app_info();
    $("aboutAdb").textContent = state.info.adb_path;
    $("aboutCache").textContent = state.info.cache;
    $("statAdb").textContent = "ADB 1.0.41";
  } catch (e) {
    addLog("app_info 失败: " + e, "err");
  }

  await refreshDevices(true);
  setInterval(pollDevices, 4000);
}

function bindUI() {
  $("btnRefresh").onclick = () => refreshDevices(true);
  $("btnExport").onclick = exportList;
  $("btnAbout").onclick = () => { $("aboutMask").hidden = false; };
  $("aboutClose").onclick = () => { $("aboutMask").hidden = true; };
  $("btnOpenCache").onclick = () => api().open_cache();
  $("btnTheme").onclick = toggleTheme;
  $("btnLang").onclick = cycleLang;
  $("btnCopyLog").onclick = copyLog;

  $("viewTabs").onclick = (e) => {
    const btn = e.target.closest("button[data-view]");
    if (!btn) return;
    switchView(btn.dataset.view);
  };
  $("btnProcRefresh").onclick = () => loadProcs();
  $("autoRefresh").onchange = (e) => {
    state.auto = e.target.checked;
    startTicker();
  };
  $("btnStopProc").onclick = () => state.procSel && confirmStopProc(state.procSel);
  $("btnGotoApp").onclick = () => {
    const pkg = state.procSel && state.procSel.package;
    switchView("apps");
    if (!pkg) return;
    const app = state.apps.find(a => a.package === pkg);
    if (app) { selectApp(app); $("rows").querySelector(`[data-pkg="${pkg}"]`)?.scrollIntoView({ block: "center" }); }
    else toast(t("proc.notInstalled"), "err");
  };

  $("search").oninput = (e) => {
    state.filter.q = e.target.value.trim().toLowerCase();
    $("searchClear").hidden = !e.target.value;
    if (state.mode === "procs") renderProcs();
    else applyFilter();
  };
  $("searchClear").onclick = () => {
    $("search").value = "";
    state.filter.q = "";
    $("searchClear").hidden = true;
    if (state.mode === "procs") renderProcs();
    else applyFilter();
  };

  $("segKind").onclick = (e) => {
    const btn = e.target.closest("button");
    if (!btn) return;
    [...$("segKind").children].forEach(b => b.classList.toggle("on", b === btn));
    state.filter.kind = btn.dataset.kind;
    applyFilter();
  };

  $("onlyDisabled").onchange = (e) => {
    state.filter.onlyDisabled = e.target.checked;
    applyFilter();
  };

  $("sortBy").onchange = (e) => {
    state.filter.sort = e.target.value;
    applyFilter();
  };

  $("btnBatch").onclick = () => toggleBatch();
  $("btnBatchCancel").onclick = () => { state.sel.clear(); toggleBatch(false); };

  $("checkAll").onclick = () => {
    const all = state.view.length && state.view.every(a => state.sel.has(a.package));
    state.sel.clear();
    if (!all) state.view.forEach(a => state.sel.add(a.package));
    renderRows();
    updateBatchBar();
  };

  $("btnBatchDisable").onclick = () => batchAction(false);
  $("btnBatchEnable").onclick = () => batchAction(true);

  $("deviceCard").onclick = (e) => {
    if (e.target.closest(".device-menu")) return;
    $("deviceMenu").classList.toggle("open");
  };

  $("modalCancel").onclick = closeModal;
  $("modalOk").onclick = () => {
    const fn = modalAction;
    closeModal();
    if (fn) fn();
  };
  $("modalMask").onclick = (e) => { if (e.target === $("modalMask")) closeModal(); };

  $("rows").onclick = (e) => {
    const row = e.target.closest(".row");
    if (!row) return;
    if (state.mode === "procs") {
      const item = state.procs.find(p => p.package === row.dataset.pkg);
      if (item) selectProc(item);
      return;
    }
    const app = state.apps.find(a => a.package === row.dataset.pkg);
    if (!app) return;
    if (state.batch) {
      if (state.sel.has(app.package)) state.sel.delete(app.package);
      else state.sel.add(app.package);
      renderRows();
      updateBatchBar();
    } else {
      selectApp(app);
    }
  };

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeModal();
      $("aboutMask").hidden = true;
      if (state.batch) toggleBatch(false);
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") {
      e.preventDefault();
      $("search").focus();
    }
  });

  $("btnToggleState").onclick = () => state.selected && confirmToggle(state.selected);
  $("btnUninstall").onclick = () => state.selected && confirmUninstall(state.selected);
}

/* ---------------- 设备 ---------------- */
async function refreshDevices(autoScan) {
  try {
    const r = await api().devices();
    if (!r.ok) {
      addLog(r.error || t("adb.missing"), "err");
      renderDeviceCard(null);
      return;
    }
    state.devices = r.devices || [];
    const online = state.devices.filter(d => d.online);
    if (!state.serial || !online.some(d => d.serial === state.serial)) {
      if (online.length) {
        const last = LS.get("adb.serial", "");
        state.serial = (online.find(d => d.serial === last) || online[0]).serial;
        if (autoScan) await doScan();
      } else {
        renderDeviceCard(null);
        showEmpty("noDevice");
      }
    } else {
      const cur = online.find(d => d.serial === state.serial);
      renderDeviceCard(cur);
    }
    renderDeviceMenu();
  } catch (e) {
    addLog("devices() 失败: " + e, "err");
  }
}

async function pollDevices() {
  if (state.scanning) return;
  try {
    const r = await api().devices();
    if (!r || !r.ok) return;
    const prev = state.devices.map(d => d.serial + d.state).join(",");
    const next = (r.devices || []).map(d => d.serial + d.state).join(",");
    if (prev !== next) {
      state.devices = r.devices || [];
      renderDeviceMenu();
      const online = state.devices.filter(d => d.online);
      if (state.serial && !online.some(d => d.serial === state.serial)) {
        state.serial = online[0]?.serial || null;
        if (state.serial) await doScan();
        else { state.apps = []; state.view = []; renderRows(); renderDeviceCard(null); showEmpty("noDevice"); }
      } else if (!state.serial && online.length) {
        state.serial = online[0].serial;
        await doScan();
      }
    }
  } catch (e) { /* 忽略轮询异常 */ }
}

function renderDeviceCard(device) {
  const dot = $("deviceDot");
  dot.className = "dot";
  if (!device) {
    $("deviceName").textContent = t("device.none");
    $("deviceMeta").textContent = t("device.hint");
    return;
  }
  dot.classList.add("on");
  const d = state.deviceInfo || {};
  $("deviceName").textContent = d.model || device.model || device.serial;
  const bits = [];
  if (d.brand) bits.push(d.brand);
  if (d.android) bits.push("Android " + d.android);
  bits.push(device.serial);
  $("deviceMeta").textContent = bits.join(" · ");
}

function renderDeviceMenu() {
  const menu = $("deviceMenu");
  const list = state.devices;
  if (!list.length) {
    menu.innerHTML = `<div class="device-item"><span style="color:var(--text-3);font-size:12px">${t("device.none")}</span></div>`;
    return;
  }
  menu.innerHTML = list.map(d => `
    <div class="device-item ${d.serial === state.serial ? "active" : ""}" data-serial="${d.serial}">
      <span class="dot ${d.online ? "on" : "err"}"></span>
      <div style="min-width:0">
        <div style="font-size:12px;font-weight:${d.serial === state.serial ? 600 : 500}">${d.model || d.serial}</div>
        <div style="font-size:10px;color:var(--text-3);font-family:var(--mono)">${d.serial}</div>
      </div>
      <em>${d.state}</em>
    </div>`).join("");
  menu.querySelectorAll(".device-item[data-serial]").forEach(el => {
    el.onclick = async () => {
      $("deviceMenu").classList.remove("open");
      if (el.dataset.serial === state.serial) return;
      state.serial = el.dataset.serial;
      await doScan();
    };
  });
}

/* ---------------- 运行中（任务管理器） ---------------- */
function switchView(mode) {
  if (state.mode === mode) return;
  state.mode = mode;
  const procs = mode === "procs";
  [...$("viewTabs").querySelectorAll("button[data-view]")].forEach(b => b.classList.toggle("on", b.dataset.view === mode));

  $("headApps").hidden = procs;
  $("headProcs").hidden = !procs;
  $("memMeter").hidden = !procs;
  $("autoWrap").hidden = !procs;
  $("btnProcRefresh").hidden = !procs;
  $("btnBatch").hidden = procs;
  $("segKind").hidden = procs;
  $("sortBy").hidden = procs;
  $("onlyDisabled").closest(".switch").hidden = procs;
  $("search").placeholder = procs ? t("procs.search") : t("search.placeholder");

  if (procs) {
    $("detailBody").hidden = true;
    $("detailEmpty").hidden = !!state.procSel;
    $("procBody").hidden = !state.procSel;
    loadProcs();
    startTicker();
  } else {
    stopTicker();
    $("procBody").hidden = true;
    $("detailEmpty").hidden = !!state.selected;
    $("detailBody").hidden = !state.selected;
    applyFilter();
  }
  updateStats();
}

function startTicker() {
  stopTicker();
  if (state.mode !== "procs" || !state.auto) return;
  state.ticker = setInterval(() => loadProcs(true), 4000);
}

function stopTicker() {
  if (state.ticker) {
    clearInterval(state.ticker);
    state.ticker = null;
  }
}

async function loadProcs(silent) {
  if (!state.serial || state.ticking || state.scanning) return;
  const serial = state.serial;
  state.ticking = true;
  if (!silent) $("statLeft").textContent = t("procs.loading");
  try {
    const r = await api().procs(serial);
    if (serial !== state.serial) return;
    if (!r || !r.ok) {
      if (!silent) toast((r && r.error) || t("procs.failed"), "err");
      return;
    }
    state.procs = r.items || [];
    state.procMem = r.mem || {};
    state.procStats = r.stats || {};
    if (state.procSel) {
      const fresh = state.procs.find(p => p.package === state.procSel.package);
      state.procSel = fresh || null;
      if (!fresh) { $("procBody").hidden = true; $("detailEmpty").hidden = false; }
      else fillProcBody(fresh, true);
    }
    renderProcs();
    updateMemMeter();
    updateStats();
  } catch (e) {
    if (!silent) toast(String(e), "err");
  } finally {
    state.ticking = false;
  }
}

function updateMemMeter() {
  const m = state.procMem || {};
  if (!m.total_kb) { $("memText").textContent = "—"; return; }
  const pct = Math.min(100, Math.round((m.used_kb / m.total_kb) * 100));
  const fill = $("memFill");
  fill.style.width = pct + "%";
  fill.className = "mem-fill" + (pct >= 90 ? " danger" : pct >= 75 ? " warn" : "");
  $("memText").textContent = `${(m.used_kb / 1048576).toFixed(1)} / ${(m.total_kb / 1048576).toFixed(1)} GB · ${pct}%`;
}

function renderProcs() {
  const q = state.filter.q;
  let list = state.procs;
  if (q) {
    list = list.filter(p =>
      ((p.display || "") + " " + p.package).toLowerCase().includes(q)
    );
  }
  const rows = $("rows");
  if (!list.length) {
    rows.innerHTML = "";
    if (state.serial) showEmpty("noMatch");
    return;
  }
  $("empty").hidden = true;
  rows.innerHTML = list.map(p => {
    const active = state.procSel && state.procSel.package === p.package;
    return `<div class="row proc${active ? " active" : ""}" data-pkg="${p.package}">
      <div class="col-app">
        <div class="app-cell">
          ${iconHtml(p, false)}
          <div class="app-text">
            <strong>${escapeHtml(p.display || p.package)}${p.foreground ? `<span class="fg-tag">${t("proc.fg")}</span>` : ""}</strong>
            <span>${escapeHtml(p.package)}</span>
          </div>
        </div>
      </div>
      <div class="col-count">${p.count > 1 ? `<span class="multi">${p.count}</span>` : p.count}</div>
      <div class="col-status">${p.foreground ? `<span class="pill ok">${t("proc.running")}</span>` : `<span class="bg-tag">${t("proc.bg")}</span>`}</div>
      <div class="col-size">${fmtSize(p.rss_kb)}</div>
    </div>`;
  }).join("");
}

async function selectProc(item) {
  state.procSel = item;
  renderProcs();
  $("detailEmpty").hidden = true;
  $("detailBody").hidden = true;
  $("procBody").hidden = false;
  fillProcBody(item, false);

  try {
    const d = await api().proc_detail(state.serial, item.package);
    if (!state.procSel || state.procSel.package !== item.package || !d) return;
    $("pPss").textContent = fmtSize(d.pss_kb);
    $("pJava").textContent = fmtSize(d.java_kb);
    $("pNative").textContent = fmtSize(d.native_kb);
    $("pAct").textContent = d.ok ? String(d.activities || 0) : "—";
    if (d.rss_kb) $("pRss").textContent = fmtSize(d.rss_kb);
  } catch (e) { /* 详情失败不影响列表 */ }
}

function fillProcBody(item, keepValues) {
  const box = $("pIcon");
  if (item.icon) {
    box.innerHTML = `<img src="${item.icon}" alt="">`;
    box.style.background = "";
    box.style.color = "";
  } else {
    const color = avatarColor(item.package);
    box.innerHTML = "";
    box.textContent = initials(item);
    box.style.background = color + "1f";
    box.style.color = color;
  }
  $("pName").textContent = item.display || item.package;
  $("pPkg").textContent = item.package;
  const st = $("pState");
  st.className = "pill " + (item.foreground ? "ok" : "off");
  st.textContent = item.foreground ? t("proc.fg") : t("proc.bg");
  if (!keepValues) {
    $("pPss").textContent = "…";
    $("pJava").textContent = "…";
    $("pNative").textContent = "…";
    $("pAct").textContent = "…";
  }
  $("pRss").textContent = fmtSize(item.rss_kb);
  const pids = item.pids || [];
  $("pPids").textContent = pids.length > 6 ? `${pids.slice(0, 6).join(" · ")} … (${pids.length})` : `${pids.join(" · ")} (${pids.length})`;
}

function confirmStopProc(item) {
  openModal({
    title: t("proc.stopTitle"),
    text: t("proc.stopText", { name: item.display || item.package }),
    app: item,
    okText: t("proc.stopOk"),
    danger: true
  });
  modalAction = async () => {
    const r = await api().stop_proc(state.serial, item.package);
    addLog(`am force-stop ${item.package} → ${r.ok ? "ok" : "fail"} ${r.text || ""}`.trim(), r.ok ? "ok" : "err");
    if (r.ok) toast(t("proc.stopped", { name: item.display || item.package }), "ok");
    else toast(r.text || t("proc.stopFailed"), "err");
    closeModal();
    await loadProcs();
  };
}

/* ---------------- 扫描 ---------------- */
window.onLangApplied = () => {
  const dev = state.devices.find(d => d.serial === state.serial) || null;
  renderDeviceCard(dev);
  renderDeviceMenu();
  updateStats();
  if (state.mode === "procs") {
    $("search").placeholder = t("procs.search");
    renderProcs();
    updateMemMeter();
    if (state.procSel) fillProcBody(state.procSel, true);
  } else {
    $("search").placeholder = t("search.placeholder");
    renderRows();
  }
  if (state.selected) selectApp(state.selected);
};

async function doScan() {
  if (!state.serial || state.scanning) return;
  state.scanning = true;
  state.selected = null;
  state.sel.clear();
  stopTicker();
  LS.set("adb.serial", state.serial);
  showEmpty("scanning");
  $("logBox").textContent = "";
  addLog("开始扫描 " + state.serial, "dim");

  try {
    const r = await api().scan(state.serial);
    if (!r.ok) {
      addLog(r.error || "scan failed", "err");
      toast(t("toast.failed", { msg: r.error || "" }), "err");
      showEmpty("noDevice");
      return;
    }
    state.apps = r.apps;
    state.deviceInfo = r.device;
    renderDeviceCard(state.devices.find(d => d.serial === state.serial) || { serial: state.serial });
    $("empty").hidden = true;
    applyFilter();
    updateStats();
    if (state.mode === "procs") { loadProcs(); startTicker(); }

    api().start_meta(state.serial).then(res => {
      state.metaTotal = res.pending || 0;
      state.metaDone = 0;
      $("metaProgress").textContent = state.metaTotal ? t("meta.progress", { done: 0, total: state.metaTotal }) : "";
    });
  } catch (e) {
    addLog(String(e), "err");
    showEmpty("noDevice");
  } finally {
    state.scanning = false;
  }
}

function showEmpty(kind) {
  const el = $("empty");
  // 进程视图下不显示「正在读取应用列表」，避免与进程加载状态互相覆盖
  if (state.mode === "procs" && kind === "scanning") {
    el.hidden = true;
    return;
  }
  el.hidden = false;
  const map = { noDevice: "empty.noDevice", scanning: "empty.scanning", noMatch: "empty.noMatch" };
  $("emptyText").textContent = t(map[kind] || kind);
  $("emptyText").dataset.i18n = map[kind] || kind;
}

/* ---------------- 列表 ---------------- */
function applyFilter() {
  const { kind, onlyDisabled, q, sort } = state.filter;
  let list = state.apps.filter(a => {
    if (kind === "system" && a.kind !== "system") return false;
    if (kind === "user" && a.kind !== "user") return false;
    if (onlyDisabled && a.status !== "disabled") return false;
    if (q) {
      const hay = ((a.display || "") + " " + (a.label || "") + " " + a.package).toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const cmpName = (a, b) => (a.display || a.package).localeCompare(b.display || b.package, LANG === "en-US" ? "en" : "zh-Hans-CN");
  list.sort((a, b) => {
    if (sort === "size") return (b.size_kb || 0) - (a.size_kb || 0);
    if (sort === "status") return (a.status === b.status ? cmpName(a, b) : a.status === "disabled" ? -1 : 1);
    if (sort === "installed") return (b.installed_at || "").localeCompare(a.installed_at || "");
    return cmpName(a, b);
  });

  state.view = list;
  renderRows();
  if (!list.length && state.apps.length) showEmpty("noMatch");
  else if (list.length) $("empty").hidden = true;
  updateStats();
}

function renderRows() {
  const rows = $("rows");
  const frag = [];
  for (const a of state.view) {
    const checked = state.sel.has(a.package);
    const isActive = state.selected && state.selected.package === a.package;
    frag.push(`<div class="row${state.batch ? " batch" : ""}${isActive ? " active" : ""}${checked ? " checking" : ""}" data-pkg="${a.package}">
      <div class="col-check">${state.batch ? `<span class="check-box${checked ? " on" : ""}"></span>` : ""}</div>
      <div class="col-app" style="padding-left:6px">
        <div class="app-cell">
          ${iconHtml(a, false)}
          <div class="app-text">
            <strong>${escapeHtml(a.display || a.label || a.package)}</strong>
            <span>${escapeHtml(a.package)}</span>
          </div>
        </div>
      </div>
      <div class="col-kind"><span class="tag ${a.kind}">${a.kind === "system" ? t("kind.system") : t("kind.user")}</span></div>
      <div class="col-status"><span class="pill ${a.status === "disabled" ? "warn" : "ok"}">${a.status === "disabled" ? t("status.disabled") : t("status.enabled")}</span></div>
      <div class="col-size"><span class="size${a.size_kb ? "" : " muted"}">${fmtSize(a.size_kb)}</span></div>
    </div>`);
  }
  rows.innerHTML = frag.join("");
  document.querySelector(".list-head").classList.toggle("batch", state.batch);

  const all = state.view.length && state.view.every(a => state.sel.has(a.package));
  $("checkAll").classList.toggle("on", !!all);
}

function updateStats() {
  if (state.mode === "procs") {
    const s = state.procStats || {};
    $("statLeft").textContent = s.processes
      ? t("proc.stats", { procs: s.processes, apps: s.apps, mem: fmtSize(s.rss_kb), at: s.at })
      : "—";
    return;
  }
  const all = state.apps;
  $("statLeft").textContent = all.length
    ? t("stats", {
        total: all.length,
        system: all.filter(a => a.kind === "system").length,
        user: all.filter(a => a.kind === "user").length,
        disabled: all.filter(a => a.status === "disabled").length
      })
    : "—";
}

function selectApp(app) {
  state.selected = app;
  renderRows();
  $("detailEmpty").hidden = true;
  $("detailBody").hidden = false;
  $("dIcon").outerHTML = iconHtml(app, true).replace('class="app-icon big"', 'class="app-icon big" id="dIcon"');
  $("dName").textContent = app.display || app.label || app.package;
  $("dPkg").textContent = app.package;
  const pill = $("dStatus");
  pill.className = "pill " + (app.status === "disabled" ? "warn" : "ok");
  pill.textContent = app.status === "disabled" ? t("status.disabled") : t("status.enabled");
  $("dKind").textContent = app.kind === "system" ? t("kind.system") : t("kind.user");
  $("dVersion").textContent = app.version || "—";
  $("dSize").textContent = fmtSize(app.size_kb);
  $("dInstalled").textContent = fmtDate(app.installed_at);

  const btn = $("btnToggleState");
  btn.textContent = app.status === "disabled" ? t("act.enable") : t("act.disable");
  btn.className = "btn " + (app.status === "disabled" ? "primary" : "danger");
  $("btnUninstall").textContent = t("act.uninstall");
  addLog(`已选择 ${app.package}`, "dim");
}

/* ---------------- 操作 ---------------- */
let modalAction = null;

function openModal({ title, text, app, okText, danger, icon }) {
  $("modalTitle").textContent = title;
  $("modalText").textContent = text;
  $("modalOk").textContent = okText || t("btn.confirm");
  $("modalOk").className = "btn " + (danger === false ? "primary" : "danger");
  $("modalIcon").className = "modal-icon" + (danger === false ? "" : " danger");
  $("modalIcon").innerHTML = icon || "!";
  if (app) {
    $("modalApp").hidden = false;
    $("modalAppIcon").outerHTML = iconHtml(app, false).replace('class="app-icon"', 'class="app-icon" id="modalAppIcon"');
    $("modalAppName").textContent = app.display || app.label || app.package;
    $("modalAppPkg").textContent = app.package;
  } else {
    $("modalApp").hidden = true;
  }
  $("modalMask").hidden = false;
}

function closeModal() {
  $("modalMask").hidden = true;
  modalAction = null;
}

function confirmToggle(app) {
  const enabling = app.status === "disabled";
  const isSystem = app.kind === "system";
  let title, text;
  if (enabling) { title = t("confirm.enableTitle"); text = t("confirm.enableText"); }
  else if (isSystem) { title = t("confirm.disableTitle"); text = t("confirm.disableText"); }
  else { title = t("confirm.disableUserTitle"); text = t("confirm.disableUserText"); }

  openModal({
    title, text, app,
    okText: enabling ? t("ok.enable") : t("ok.disable"),
    danger: !enabling
  });
  modalAction = () => doToggle(app, enabling);
}

function confirmUninstall(app) {
  openModal({
    title: t("confirm.uninstallTitle"),
    text: t("confirm.uninstallText"),
    app,
    okText: t("ok.uninstall"),
    danger: true
  });
  modalAction = () => doUninstall(app);
}

async function doToggle(app, enable) {
  addLog(`$ pm ${enable ? "enable" : "disable-user --user 0"} ${app.package}`, "dim");
  const r = await api().set_state(state.serial, app.package, enable);
  addLog(r.log, r.ok ? "ok" : "err");
  if (r.ok) {
    app.status = enable ? "enabled" : "disabled";
    if (state.selected && state.selected.package === app.package) selectApp(app);
    applyFilter();
    toast(t(enable ? "toast.enabled" : "toast.disabled", { name: app.display || app.package }), "ok");
  } else {
    toast(t("toast.failed", { msg: (r.log || "").split("\n").pop() }), "err");
  }
}

async function doUninstall(app) {
  addLog(`$ pm uninstall --user 0 ${app.package}`, "dim");
  const r = await api().uninstall(state.serial, app.package);
  addLog(r.log, r.ok ? "ok" : "err");
  if (r.ok) {
    state.apps = state.apps.filter(a => a.package !== app.package);
    state.selected = null;
    $("detailBody").hidden = true;
    $("detailEmpty").hidden = false;
    applyFilter();
    toast(t("toast.uninstalled", { name: app.display || app.package }), "ok");
  } else {
    toast(t("toast.failed", { msg: (r.log || "").split("\n").pop() }), "err");
  }
}

function toggleBatch(force) {
  state.batch = force === undefined ? !state.batch : force === true;
  $("batchBar").hidden = !state.batch;
  $("btnBatch").classList.toggle("ghost", !state.batch);
  if (!state.batch) state.sel.clear();
  renderRows();
  updateBatchBar();
}

function updateBatchBar() {
  $("batchCount").textContent = t("batch.selected", { n: state.sel.size });
  $("btnBatchDisable").disabled = !state.sel.size;
  $("btnBatchEnable").disabled = !state.sel.size;
}

function batchAction(enable) {
  if (!state.sel.size) return toast(t("toast.noSelection"), "err");
  const n = state.sel.size;
  openModal({
    title: enable ? t("confirm.enableTitle") : t("confirm.disableTitle"),
    text: enable ? t("confirm.batchEnable", { n }) : t("confirm.batchDisable", { n }),
    okText: enable ? t("ok.enable") : t("ok.disable"),
    danger: !enable
  });
  modalAction = async () => {
    const targets = state.apps.filter(a => state.sel.has(a.package));
    let done = 0;
    for (const app of targets) {
      if (enable === (app.status === "enabled")) continue;
      const r = await api().set_state(state.serial, app.package, enable);
      addLog(r.log, r.ok ? "ok" : "err");
      if (r.ok) { app.status = enable ? "enabled" : "disabled"; done++; }
    }
    addLog(`批量${enable ? "启用" : "停用"}完成：${done}/${n}`, "ok");
    state.sel.clear();
    toggleBatch(false);
    applyFilter();
    toast(t("toast.done") + " · " + done + "/" + n, "ok");
  };
}

/* ---------------- 其它 ---------------- */
function addLog(line, cls) {
  const box = $("logBox");
  if (!box) return;
  const div = document.createElement("div");
  if (cls) div.className = cls;
  div.textContent = line;
  const stick = box.scrollTop + box.clientHeight >= box.scrollHeight - 30;
  box.appendChild(div);
  if (stick) box.scrollTop = box.scrollHeight;
}

function copyLog() {
  const text = $("logBox").innerText;
  navigator.clipboard.writeText(text).then(() => toast(t("toast.done"), "ok"));
}

async function exportList() {
  if (!state.view.length) return toast(t("toast.noSelection"), "err");
  const rows = state.view.map(a => ({
    display: a.display, label: a.label, package: a.package, kind: a.kind, status: a.status,
    version: a.version, size_kb: a.size_kb, installed_at: a.installed_at, updated_at: a.updated_at
  }));
  const r = await api().export_csv(rows);
  if (r.ok) toast(t("toast.exported", { path: r.path }), "ok");
  else if (!r.cancelled) toast(t("toast.failed", { msg: r.error || "" }), "err");
}

function toggleTheme() {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  LS.set("adb.theme", next);
}

function cycleLang() {
  const order = ["zh-CN", "zh-TW", "en-US"];
  LANG = order[(order.indexOf(LANG) + 1) % order.length];
  LS.set("adb.lang", LANG);
  applyI18n();
  api().set_locale(LANG);
  renderRows();
  updateStats();
  if (state.selected) selectApp(state.selected);
  if (!$("empty").hidden) showEmpty(state.apps.length ? "noMatch" : "noDevice");
  updateBatchBar();
  toast(LANG, "ok");
}

function toast(msg, kind) {
  const el = document.createElement("div");
  el.className = "toast " + (kind || "");
  el.textContent = msg;
  $("toastWrap").appendChild(el);
  setTimeout(() => { el.style.opacity = "0"; el.style.transition = "opacity .3s"; }, 2200);
  setTimeout(() => el.remove(), 2600);
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/* ---------------- Python 推送 ---------------- */
window.__push = function (fn, payload) {
  if (fn === "log") {
    const cls = /new state: enabled|Success/.test(payload) ? "ok" : /Error|Exception|failed/i.test(payload) ? "err" : "";
    addLog(payload, cls);
  } else if (fn === "meta") {
    const map = new Map((payload.items || []).map(i => [i.package, i]));
    for (const a of state.apps) {
      const hit = map.get(a.package);
      if (hit) {
        a.label = hit.label;
        a.display = hit.display;
        a.icon = hit.icon;
      }
    }
    state.metaDone = payload.done;
    state.metaTotal = payload.total;
    $("metaProgress").textContent = t("meta.progress", { done: payload.done, total: payload.total });
    renderRows();
    if (state.selected) {
      const fresh = state.apps.find(a => a.package === state.selected.package);
      if (fresh && fresh.icon) { state.selected = fresh; selectApp(fresh); }
    }
  } else if (fn === "meta_done") {
    $("metaProgress").textContent = payload.total ? t("meta.done") : "";
    setTimeout(() => { if ($("metaProgress").textContent === t("meta.done")) $("metaProgress").textContent = ""; }, 4000);
  }
};