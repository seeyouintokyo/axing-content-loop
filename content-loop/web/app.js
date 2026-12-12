(() => {
  const state = {
    health: null,
    radar: null,
    runs: [],
    currentRunId: null,
    editingDraft: false,
    cachedDraft: "",
    cachedScript: "",
    cachedScriptTable: "",
    cachedManifest: "",
    cachedHtml: "",
    cachedCoverPrompt: "",
  };

  const $ = (id) => document.getElementById(id);

  function toast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(toast._t);
    toast._t = setTimeout(() => { el.hidden = true; }, 2600);
  }

  function esc(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  // 轻量 Markdown 渲染（支持标题、金句 ==...==、[[待补]]、拍错了/可以保留标注块、代码块）
  function renderMarkdown(md) {
    if (!md) return "";
    const lines = md.split("\n");
    let html = "";
    let inCode = false;
    let codeBuf = [];

    const inline = (t) =>
      esc(t)
        .replace(/==(.+?)==/g, "<mark>$1</mark>")
        .replace(/\[\[(待补[^\]]*)\]\]/g, '<span class="todo-chip">[[$1]]</span>')
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/`([^`]+)`/g, "<code>$1</code>");

    for (const line of lines) {
      if (line.trim().startsWith("```")) {
        if (!inCode) {
          inCode = true;
          codeBuf = [];
        } else {
          inCode = false;
          html += `<pre>${esc(codeBuf.join("\n"))}</pre>`;
        }
        continue;
      }
      if (inCode) {
        codeBuf.push(line);
        continue;
      }
      const trimmed = line.trim();
      if (!trimmed) continue;
      const imgMatch = trimmed.match(/^!\[([^\]]*)\]\(([^)]+)\)$/);
      if (imgMatch) {
        const alt = imgMatch[1];
        let src = imgMatch[2].trim();
        if (!/^https?:|^data:|^\/outputs\//i.test(src) && state.currentRunId) {
          const encPath = src.split("/").map((seg) => encodeURIComponent(seg)).join("/");
          src = `/outputs/${encodeURIComponent(state.currentRunId)}/${encPath}`;
        }
        html += `<figure class="md-figure"><img src="${esc(src)}" alt="${esc(alt)}" loading="lazy" /><figcaption>${esc(alt)}</figcaption></figure>`;
        continue;
      }
      if (trimmed.startsWith("### ")) {
        html += `<h3>${inline(trimmed.slice(4))}</h3>`;
      } else if (trimmed.startsWith("## ")) {
        html += `<h2>${inline(trimmed.slice(3))}</h2>`;
      } else if (trimmed.startsWith("# ")) {
        html += `<h1>${inline(trimmed.slice(2))}</h1>`;
      } else if (trimmed.includes("【拍错了】") || trimmed.includes("拍错了")) {
        html += `<div class="cue-bad">${inline(trimmed)}</div>`;
      } else if (trimmed.includes("【可以保留】") || trimmed.includes("可以保留")) {
        html += `<div class="cue-keep">${inline(trimmed)}</div>`;
      } else {
        html += `<p>${inline(trimmed)}</p>`;
      }
    }
    if (inCode && codeBuf.length) {
      html += `<pre>${esc(codeBuf.join("\n"))}</pre>`;
    }
    return html;
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `请求失败 (${res.status})`);
    }
    return data;
  }

  // 初稿的自动事实核对结果：列在母稿上方，发之前逐条看
  function draftChecksHtml(run) {
    const art = run?.artifacts || {};
    if (!art.draft_checked_by) return "";
    const list = art.draft_checks || [];
    if (!list.length) return `<div class="hint" style="color:var(--ok);margin-bottom:8px">自动事实核对（${esc(art.draft_checked_by)}）：没发现素材以外的说法</div>`;
    return `<div class="facts-warn" style="margin-bottom:10px"><strong>发之前先看：对照素材标出 ${list.length} 处没依据的说法（${esc(art.draft_checked_by)}）</strong><ul>${list
      .map((i) => `<li>${i.quote ? `“${esc(i.quote)}”：` : ""}${esc(i.problem)}</li>`)
      .join("")}</ul></div>`;
  }

  function currentRun() {
    return state.runs.find((r) => r.id === state.currentRunId) || null;
  }

  // ---------- 渲染：顶部状态灯与任务选择 ----------

  function renderLamps() {
    const run = currentRun();
    const radarStatus = state.radar?.status || "idle";
    const stages = run
      ? { ...run.stages, radar: radarStatus === "running" || radarStatus === "ranking" ? "running" : "done" }
      : {
          radar: radarStatus === "running" || radarStatus === "ranking" ? "running" : (radarStatus === "done" ? "done" : "idle"),
          draft: "idle",
          review: "idle",
          layout: "idle",
          cover: "idle",
          script: "idle",
          deliver: "idle",
        };

    document.querySelectorAll(".lamp").forEach((el) => {
      const st = stages[el.dataset.stage] || "idle";
      el.dataset.state = st;
      el.title = `${el.querySelector(".lamp-label").textContent}：${st}`;
    });
  }

  function renderRunSelect() {
    const sel = $("runSelect");
    if (!state.runs.length) {
      sel.innerHTML = `<option value="">暂无任务（请先挑题）</option>`;
      state.currentRunId = null;
      return;
    }
    if (!state.currentRunId || !state.runs.some((r) => r.id === state.currentRunId)) {
      state.currentRunId = state.runs[0].id;
    }
    sel.innerHTML = state.runs
      .map((r) => {
        const mark =
          r.status === "waiting_approval" ? "⏳ "
          : r.status === "completed" ? "✅ "
          : r.status === "publishing" || r.status === "drafting" ? "🔄 "
          : "⚠️ ";
        return `<option value="${esc(r.id)}" ${r.id === state.currentRunId ? "selected" : ""}>${mark}${esc(r.title.slice(0, 28))}</option>`;
      })
      .join("");
  }

  // ---------- 渲染：宫格 1 选题雷达 ----------

  function renderRadar() {
    const radar = state.radar || {};
    const statusText =
      radar.status === "running" ? "抓取公开信号中…"
      : radar.status === "ranking" ? "AI 提炼并查重打分中…"
      : radar.status === "error" ? `出错：${radar.error || ""}`
      : radar.updated_at ? `信号 ${(radar.signals || []).length} · 选题卡 ${(radar.topics || []).length}${radar.topics_engine ? ` · 选题卡由 ${radar.topics_engine} 提炼` : ""}`
      : "待抓取";
    $("radarMeta").textContent = statusText;
    $("btnCollect").disabled = radar.status === "running";
    $("btnRank").disabled = radar.status === "ranking" || !(radar.signals || []).length;

    // 选题卡
    const topics = radar.topics || [];
    const topicsEl = $("radar-topics");
    if (!topics.length) {
      topicsEl.innerHTML = `<div class="empty">点击「抓取信号」后，再点「AI提炼选题卡」调用 vibeflow/topics.py 做历史查重和打分。</div>`;
    } else {
      topicsEl.innerHTML = `<div class="card-list">${topics
        .map((t, idx) => {
          const dupTag = t.duplicate
            ? `<span class="tag tag-dup">撞题风险 ${Math.round((t.similar_old?.[0]?.sim || 0) * 100)}%</span>`
            : "";
          return `
            <article class="topic-card ${t.duplicate ? "dup" : ""}">
              <div class="topic-top">
                <h3 class="topic-title">${esc(t.title)}</h3>
                <button class="btn btn-xs btn-accent" data-pick-topic="${idx}">挑中写初稿</button>
              </div>
              <p class="topic-desc">${esc(t.one_liner || t.practical || "")}</p>
              <div class="topic-tags">
                <span class="tag tag-score">${esc(t.total)} 分</span>
                <span class="tag">${esc(t.kind || "选题")}</span>
                ${dupTag}
                <span class="tag">${esc((t.why_now || "").slice(0, 32))}</span>
              </div>
            </article>
          `;
        })
        .join("")}</div>`;
    }

    // 原始信号
    const signals = radar.signals || [];
    const sigEl = $("radar-signals");
    if (!signals.length) {
      sigEl.innerHTML = `<div class="empty">尚未抓取公开信号。</div>`;
    } else {
      const srcStatus = Object.entries(radar.source_status || {})
        .map(([k, v]) => `${k}: ${v}`)
        .join(" ｜ ");
      sigEl.innerHTML = `
        <div class="hint" style="margin-bottom:6px">${esc(srcStatus)}</div>
        <div class="card-list">${signals
          .slice(0, 40)
          .map(
            (s, idx) => `
          <div class="signal-row">
            <div class="signal-main">
              <a class="signal-title" href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a>
              <div class="signal-meta">[${esc(s.source)}] 热度 ${esc(s.heat)} ${s.snippet ? "· " + esc(s.snippet.slice(0, 60)) : ""}</div>
            </div>
            <button class="btn btn-xs" data-pick-signal="${idx}">写初稿</button>
          </div>
        `
          )
          .join("")}</div>
      `;
    }
  }

  // ---------- 渲染：宫格 2、3、4（当前任务） ----------

  async function loadRunArtifacts(run) {
    if (!run) {
      state.cachedDraft = "";
      state.cachedScript = "";
      state.cachedScriptTable = "";
      state.cachedManifest = "";
      state.cachedHtml = "";
      state.cachedCoverPrompt = "";
      renderCurrentRunViews();
      return;
    }

    const fetchText = async (fname) => {
      try {
        const res = await api(`/api/runs/${encodeURIComponent(run.id)}/file/${encodeURIComponent(fname)}`);
        return res.content || "";
      } catch {
        return "";
      }
    };

    const art = run.artifacts || {};
    const [draft, script, manifest, coverPrompt, scriptTable] = await Promise.all([
      art.draft_file ? fetchText(art.draft_file) : Promise.resolve(""),
      art.script_file ? fetchText(art.script_file) : Promise.resolve(""),
      art.manifest_file ? fetchText(art.manifest_file) : Promise.resolve(""),
      art.cover_prompt_file ? fetchText(art.cover_prompt_file) : Promise.resolve(""),
      art.script_table_file ? fetchText(art.script_table_file) : Promise.resolve(""),
    ]);
    state.cachedScriptTable = scriptTable;

    state.cachedDraft = draft;
    state.cachedScript = script;
    state.cachedManifest = manifest;
    state.cachedCoverPrompt = coverPrompt;

    if (art.layout_html) {
      try {
        const r = await fetch(`/outputs/${encodeURIComponent(run.id)}/${encodeURIComponent(art.layout_html)}`);
        state.cachedHtml = r.ok ? await r.text() : "";
      } catch {
        state.cachedHtml = "";
      }
    } else {
      state.cachedHtml = "";
    }

    renderCurrentRunViews();
  }

  function renderCurrentRunViews() {
    const run = currentRun();
    renderLamps();

    // 宫格 2：初稿与拍板门
    const gateBar = $("gateBar");
    if (!run) {
      $("draftMeta").textContent = "未选任务";
      $("draftPreview").innerHTML = `<div class="empty">从左侧「选题雷达」挑中一个选题后，这里将按 axing-writing-dna 规范生成 文章母稿.md，写完自动挂起等你拍板。</div>`;
      gateBar.classList.remove("waiting");
      $("btnApprove").disabled = true;
      $("btnReject").disabled = true;
    } else {
      const st = run.stages || {};
      const statusLabel =
        st.draft === "running" ? "AI 正在写初稿…"
        : st.review === "waiting" ? "已挂起 · 等待拍板"
        : st.review === "approved" ? "已拍板通过"
        : st.draft === "error" ? `初稿失败：${run.errors?.draft || ""}`
        : run.status;
      // 新任务记了具体模型；旧任务只知道引擎名，不拿今天的配置冒充当时的模型
      const writerLabel = run.artifacts?.draft_engine || `${run.writer}（当时没记具体模型）`;
      $("draftMeta").textContent = `${statusLabel} · 执笔：${writerLabel} · ${run.style_mode === "biscuit" ? "饼干风" : "唠嗑风"}`;
      $("draftMeta").title = $("draftMeta").textContent;

      if (!state.editingDraft) {
        $("draftPreview").hidden = false;
        $("draftEditor").hidden = true;
        $("btnSaveDraft").hidden = true;
        $("btnToggleEdit").textContent = "编辑母稿";
        $("draftPreview").innerHTML = state.cachedDraft
          ? draftChecksHtml(run) + renderMarkdown(state.cachedDraft)
          : `<div class="empty">${st.draft === "running" ? "正在调用本机 CLI 撰写初稿，请稍候…" : "暂无初稿内容"}</div>`;
      } else {
        $("draftPreview").hidden = true;
        $("draftEditor").hidden = false;
        $("btnSaveDraft").hidden = false;
        $("btnToggleEdit").textContent = "退出编辑";
      }

      const cl = run.cover_lines || {};
      if (!$("coverLine1").matches(":focus")) $("coverLine1").value = cl.line1 || "";
      if (!$("coverLine2").matches(":focus")) $("coverLine2").value = cl.line2 || "";
      if (!$("coverLine3").matches(":focus")) $("coverLine3").value = cl.line3 || "";

      const canReview = Boolean(state.cachedDraft) && st.draft === "done";
      gateBar.classList.toggle("waiting", st.review === "waiting");
      $("btnApprove").disabled = !canReview || run.status === "publishing";
      $("btnReject").disabled = !canReview || st.draft === "running";
      $("btnApprove").textContent =
        st.review === "approved" ? "重新并发三路产出" : "通过拍板 · 并发三路产出";
    }

    // 宫格 3：排版与封面
    const frame = $("layoutFrame");
    const art = run?.artifacts || {};
    if (!run) {
      $("visualMeta").textContent = "待拍板";
      frame.srcdoc = `<div style="font-family:sans-serif;color:#777;padding:24px;text-align:center;font-size:13px">拍板通过后自动调用 axing-layout.mjs 输出「大气 + 阿星」公众号排版</div>`;
      $("btnOpenPreview").href = "#";
      $("coverContent").innerHTML = `<div class="empty">拍板通过后自动并发出双端封面。</div>`;
    } else {
      const st = run.stages || {};
      $("visualMeta").textContent = `排版:${st.layout}（axing-layout 脚本，不用模型） · 封面:${st.cover}${art.cover_lines_engine ? ` · 三行字：${art.cover_lines_engine}` : ""}`;

      if (art.layout_html && state.cachedHtml) {
        frame.removeAttribute("src");
        frame.srcdoc = `<!doctype html><html><head><meta charset="utf-8"><style>body{margin:16px;background:#fff;}</style></head><body>${state.cachedHtml}</body></html>`;
      } else {
        frame.srcdoc = `<div style="font-family:sans-serif;color:#777;padding:24px;text-align:center;font-size:13px">${
          st.layout === "running" ? "正在调用 axing-layout.mjs 排版中…" : "尚未生成公众号排版"
        }</div>`;
      }

      if (art.layout_preview) {
        const previewPath = art.layout_preview
          .split("/")
          .map((seg) => encodeURIComponent(seg))
          .join("/");
        $("btnOpenPreview").href = `/outputs/${encodeURIComponent(run.id)}/${previewPath}`;
      } else {
        $("btnOpenPreview").href = "#";
      }

      // 封面区
      const coverEl = $("coverContent");
      const imgs = art.cover_images || [];
      if (imgs.length) {
        $("btnCopyCoverPrompt").hidden = true;
        coverEl.innerHTML = `<div class="cover-grid">${imgs
          .map((name) => {
            const url = `/outputs/${encodeURIComponent(run.id)}/${encodeURIComponent(name)}?t=${Date.now()}`;
            return `
              <div class="cover-card">
                <img src="${url}" alt="${esc(name)}" />
                <div class="cap">
                  <span>${esc(name)}</span>
                  <a class="btn btn-xs" href="${url}" target="_blank" rel="noopener">原图</a>
                </div>
              </div>
            `;
          })
          .join("")}</div>`;
      } else if (art.cover_mode === "dry_run" || state.cachedCoverPrompt) {
        $("btnCopyCoverPrompt").hidden = false;
        coverEl.innerHTML = `
          <div class="dry-banner">
            未检测到环境变量 <code>COVER_API_KEY</code>，已按约定调用 <code>cover.py --dry-run</code> 输出公众号 2.35:1 + 小红书 3:4 双版式提示词（已存为 <code>封面_提示词.md</code>）。配置 Key 后点右上角「重出双封面」即可直接生成 PNG。
          </div>
          <pre style="white-space:pre-wrap;font-size:11.5px;background:var(--bg);padding:10px;border:1px solid var(--border);border-radius:6px">${esc(state.cachedCoverPrompt || art.cover_prompt_text || "")}</pre>
        `;
      } else {
        $("btnCopyCoverPrompt").hidden = true;
        coverEl.innerHTML = `<div class="empty">${
          st.cover === "running"
            ? "正在提炼三行大字并调用 viral-cover-skill/scripts/cover.py…"
            : st.cover === "error"
            ? `封面出错：${esc(run.errors?.cover || "")}`
            : "等待拍板通过后自动出双端封面。"
        }</div>`;
      }
    }

    // 宫格 4：90秒口播 + 交付清单 + 日志
    if (!run) {
      $("deliverMeta").textContent = "待拍板";
      $("scriptContent").innerHTML = `<div class="empty">拍板通过后自动并发生成 90 秒口播稿。</div>`;
      $("manifestContent").innerHTML = `<div class="empty">暂无交付文件。</div>`;
      $("logList").innerHTML = `<div class="empty">暂无运行日志。</div>`;
    } else {
      const st = run.stages || {};
      const scriptInfo = art.script_chars
        ? ` · ${art.script_engine || ""} ${art.script_chars}字≈${art.script_seconds}秒`
        : "";
      $("deliverMeta").textContent = `口播:${st.script}${scriptInfo} · 清单:${st.deliver}`;

      $("scriptTableContent").innerHTML = state.cachedScriptTable
        ? window.AxingHub.md(state.cachedScriptTable)
        : `<div class="empty">${state.cachedScript ? "这条是旧版口播，没有剪辑版，点「重跑口播」两版一起出。" : "口播生成后这里显示剪辑版。"}</div>`;
      $("scriptContent").innerHTML = state.cachedScript
        ? window.AxingHub.teleprompterHtml(state.cachedScript)
        : `<div class="empty">${
            st.script === "running"
              ? `正在用 ${esc(state.health?.script_engine || "模型")} 生成录屏提词器口播稿…`
              : st.script === "error"
              ? `口播生成失败：${esc(run.errors?.script || "")}`
              : "等待拍板通过后自动生成。"
          }</div>`;

      // 交付清单
      const files = art.files || [];
      if (!files.length) {
        $("manifestContent").innerHTML = `<div class="empty">暂无交付文件。</div>`;
      } else {
        const rows = files
          .map((f) => {
            const rel = f.rel_path || f.name;
            const encodedRel = rel
              .split("/")
              .map((seg) => encodeURIComponent(seg))
              .join("/");
            const url = `/outputs/${encodeURIComponent(run.id)}/${encodedRel}`;
            return `
              <tr>
                <td><code>${esc(rel)}</code></td>
                <td>${(f.size / 1024).toFixed(1)} KB</td>
                <td><a class="btn btn-xs" href="${url}" target="_blank" rel="noopener">打开</a></td>
              </tr>
            `;
          })
          .join("");
        $("manifestContent").innerHTML = `
          <div class="hint" style="margin-bottom:8px">文章项目目录：<code>outputs/${esc(run.id)}/</code>（中文平铺 + <code>_资源/</code>）</div>
          <table class="file-table">
            <thead><tr><th>文件名</th><th>大小</th><th>操作</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
          ${state.cachedManifest ? `<div class="markdown-view">${renderMarkdown(state.cachedManifest)}</div>` : ""}
        `;
      }

      // 日志
      const logs = run.logs || [];
      $("logList").innerHTML = logs.length
        ? logs
            .slice()
            .reverse()
            .map(
              (l) => `
            <div class="log-row ${esc(l.level || "info")}">
              <span class="log-ts">${esc(l.ts)}</span>
              <strong>[${esc(l.step)}]</strong> ${esc(l.message)}
            </div>
          `
            )
            .join("")
        : `<div class="empty">暂无运行日志。</div>`;
    }
  }

  // ---------- 事件绑定 ----------

  function bindTabs() {
    document.querySelectorAll(".tabs").forEach((group) => {
      const panel = group.dataset.panel;
      group.querySelectorAll(".tab").forEach((btn) => {
        btn.addEventListener("click", () => {
          group.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
          btn.classList.add("active");
          const targetId = `${panel}-${btn.dataset.tab}`;
          group.closest(".panel").querySelectorAll(".tab-pane").forEach((p) => {
            p.classList.toggle("active", p.id === targetId);
          });
        });
      });
    });
  }

  function bindActions() {
    $("runSelect").addEventListener("change", (e) => {
      state.currentRunId = e.target.value || null;
      state.editingDraft = false;
      loadRunArtifacts(currentRun());
    });

    $("btnTestNotify").addEventListener("click", async () => {
      try {
        const res = await api("/api/channels/test", { method: "POST", body: "{}" });
        const results = res.results || [];
        const sent = results.filter((r) => r.ok && !r.skipped).map((r) => r.channel);
        const notes = results
          .filter((r) => r.skipped || !r.ok)
          .map((r) => `${r.channel} 没发：${r.reason || r.error || "失败"}`);
        toast([sent.length ? `已发送：${sent.join(" / ")}` : "没有发出去的通道", ...notes].join("；"));
      } catch (e) {
        toast(e.message);
      }
    });

    const saveCron = async () => {
      const checked = [...document.querySelectorAll('input[name="src"]:checked')].map((i) => i.value);
      try {
        const res = await api("/api/scheduler", {
          method: "POST",
          body: JSON.stringify({
            enabled: $("cronEnabled").checked,
            time: $("cronTime").value || "09:00",
            sources: checked.length ? checked : ["hn", "github", "x"],
          }),
        });
        toast(
          res.scheduler.enabled
            ? `已开启每日 ${res.scheduler.time} 自动抓选题`
            : "已关闭定时自动抓选题"
        );
      } catch (e) {
        toast(e.message);
      }
    };
    $("cronEnabled").addEventListener("change", saveCron);
    $("cronTime").addEventListener("change", saveCron);

    $("btnCollect").addEventListener("click", async () => {
      const checked = [...document.querySelectorAll('input[name="src"]:checked')].map((i) => i.value);
      if (!checked.length) return toast("请至少勾选一个选题源");
      try {
        await api("/api/radar/collect", { method: "POST", body: JSON.stringify({ sources: checked }) });
        toast("开始抓取公开选题信号…");
      } catch (e) {
        toast(e.message);
      }
    });

    $("btnRank").addEventListener("click", async () => {
      try {
        await api("/api/radar/rank", {
          method: "POST",
          body: JSON.stringify({ writer: $("writerSelect").value, count: 6 }),
        });
        toast("开始提炼并查重打分选题卡…");
      } catch (e) {
        toast(e.message);
      }
    });

    // 委托点击：挑中选题卡 / 信号写初稿
    $("panelRadar").addEventListener("click", async (e) => {
      const tBtn = e.target.closest("[data-pick-topic]");
      const sBtn = e.target.closest("[data-pick-signal]");
      let topic = null;
      if (tBtn) {
        topic = (state.radar?.topics || [])[Number(tBtn.dataset.pickTopic)];
      } else if (sBtn) {
        const sig = (state.radar?.signals || [])[Number(sBtn.dataset.pickSignal)];
        if (sig) {
          topic = {
            title: sig.title,
            one_liner: sig.snippet || sig.title,
            why_now: `来自 ${sig.source}（热度 ${sig.heat}）`,
            evidence: [sig.url],
          };
        }
      }
      if (!topic) return;
      try {
        const res = await api("/api/runs", {
          method: "POST",
          body: JSON.stringify({
            topic,
            writer: $("writerSelect").value,
            style_mode: $("styleSelect").value,
          }),
        });
        state.currentRunId = res.run.id;
        state.editingDraft = false;
        toast("已建单并启动初稿写作，完成后挂起等拍板");
      } catch (err) {
        toast(err.message);
      }
    });

    $("customTopicForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const title = $("customTitle").value.trim();
      const notes = $("customNotes").value.trim();
      if (!title) return;
      try {
        const res = await api("/api/runs", {
          method: "POST",
          body: JSON.stringify({
            topic: { title, one_liner: notes || title, why_now: "作者自拟选题" },
            writer: $("writerSelect").value,
            style_mode: $("styleSelect").value,
          }),
        });
        state.currentRunId = res.run.id;
        $("customTitle").value = "";
        $("customNotes").value = "";
        toast("已开始撰写初稿");
      } catch (err) {
        toast(err.message);
      }
    });

    $("btnEmbedImages").addEventListener("click", async () => {
      const run = currentRun();
      if (!run) return toast("请先选择一个任务");
      $("btnEmbedImages").disabled = true;
      toast("正在从来源新闻页面抓取真实配图…");
      try {
        const res = await api(`/api/runs/${encodeURIComponent(run.id)}/embed-images`, {
          method: "POST",
          body: JSON.stringify({}),
        });
        const count = (res.run?.artifacts?.news_images || []).length;
        toast(count ? `已嵌入 ${count} 张新闻配图并刷新排版` : "来源页未抓到可用高清配图");
      } catch (e) {
        toast(e.message);
      } finally {
        $("btnEmbedImages").disabled = false;
      }
    });

    $("btnToggleEdit").addEventListener("click", () => {
      if (!currentRun()) return;
      state.editingDraft = !state.editingDraft;
      if (state.editingDraft) {
        $("draftEditor").value = state.cachedDraft;
      }
      renderCurrentRunViews();
    });

    $("btnSaveDraft").addEventListener("click", async () => {
      const run = currentRun();
      if (!run) return;
      const content = $("draftEditor").value;
      try {
        await api(`/api/runs/${encodeURIComponent(run.id)}/save-draft`, {
          method: "POST",
          body: JSON.stringify({ content }),
        });
        state.cachedDraft = content;
        state.editingDraft = false;
        renderCurrentRunViews();
        toast("已保存 文章母稿.md");
      } catch (e) {
        toast(e.message);
      }
    });

    $("btnReject").addEventListener("click", async () => {
      const run = currentRun();
      if (!run) return;
      try {
        await api(`/api/runs/${encodeURIComponent(run.id)}/reject`, {
          method: "POST",
          body: JSON.stringify({
            feedback: $("rejectFeedback").value.trim(),
            writer: $("writerSelect").value,
            style_mode: $("styleSelect").value,
          }),
        });
        $("rejectFeedback").value = "";
        toast("已打回，正在按意见重写初稿…");
      } catch (e) {
        toast(e.message);
      }
    });

    $("btnApprove").addEventListener("click", async () => {
      const run = currentRun();
      if (!run) return;
      const cover_lines = {
        line1: $("coverLine1").value.trim(),
        line2: $("coverLine2").value.trim(),
        line3: $("coverLine3").value.trim(),
      };
      try {
        await api(`/api/runs/${encodeURIComponent(run.id)}/approve`, {
          method: "POST",
          body: JSON.stringify({ cover_lines }),
        });
        toast("拍板通过！并发启动排版 + 双封面 + 90秒口播");
      } catch (e) {
        toast(e.message);
      }
    });

    $("btnCopyHtml").addEventListener("click", async () => {
      if (!state.cachedHtml) return toast("暂无可复制的排版内容");
      // 对齐 axing-layout：以富文本 text/html 写入剪贴板，粘贴进公众号编辑器直接带样式与图片
      const tmp = document.createElement("div");
      tmp.innerHTML = state.cachedHtml;
      const plainText = tmp.innerText || tmp.textContent || "";
      let ok = false;
      if (navigator.clipboard && window.ClipboardItem) {
        try {
          await navigator.clipboard.write([
            new ClipboardItem({
              "text/html": new Blob([state.cachedHtml], { type: "text/html" }),
              "text/plain": new Blob([plainText], { type: "text/plain" }),
            }),
          ]);
          ok = true;
        } catch {
          ok = false;
        }
      }
      if (!ok) {
        // 降级：从离屏 DOM 选中复制富文本
        tmp.style.cssText = "position:fixed;left:-99999px;top:0;opacity:0;";
        document.body.appendChild(tmp);
        const sel = window.getSelection();
        try {
          const range = document.createRange();
          range.selectNodeContents(tmp);
          sel.removeAllRanges();
          sel.addRange(range);
          ok = document.execCommand("copy");
        } catch {
          ok = false;
        }
        sel.removeAllRanges();
        tmp.remove();
      }
      toast(
        ok
          ? "已复制富文本全文，直接去公众号编辑器粘贴（⌘V / Ctrl+V）"
          : "浏览器限制了剪贴板，请点「新开换风格预览」后在预览页复制"
      );
    });

    $("btnCopyCoverPrompt").addEventListener("click", async () => {
      if (!state.cachedCoverPrompt) return toast("暂无提示词");
      await navigator.clipboard.writeText(state.cachedCoverPrompt);
      toast("已复制双端封面提示词");
    });

    $("btnCopyScript").addEventListener("click", async () => {
      if (!state.cachedScript) return toast("暂无口播稿");
      await navigator.clipboard.writeText(state.cachedScript);
      toast("已复制 90 秒口播稿");
    });

    const retry = async (task) => {
      const run = currentRun();
      if (!run) return;
      const cover_lines =
        task === "cover"
          ? {
              line1: $("coverLine1").value.trim(),
              line2: $("coverLine2").value.trim(),
              line3: $("coverLine3").value.trim(),
            }
          : undefined;
      try {
        await api(`/api/runs/${encodeURIComponent(run.id)}/retry`, {
          method: "POST",
          body: JSON.stringify({ task, cover_lines }),
        });
        toast(`已触发重跑：${task}`);
      } catch (e) {
        toast(e.message);
      }
    };

    $("btnRetryLayout").addEventListener("click", () => retry("layout"));
    $("btnRetryCover").addEventListener("click", () => retry("cover"));
    $("btnRetryScript").addEventListener("click", () => retry("script"));
    $("btnHandoff").addEventListener("click", () => {
      const run = currentRun();
      if (!run) return toast("先选一个任务");
      if (!state.cachedScriptTable) return toast("这条还没有剪辑版口播，先重跑口播");
      window.AxingHub.openHandoff({ source: "run", id: run.id, title: run.title });
    });
  }

  // ---------- 初始化与 SSE ----------

  function upsertRun(run) {
    const idx = state.runs.findIndex((r) => r.id === run.id);
    if (idx === -1) state.runs.unshift(run);
    else state.runs[idx] = run;
    renderRunSelect();
    if (run.id === state.currentRunId) {
      loadRunArtifacts(run);
    } else {
      renderLamps();
    }
  }

  async function boot() {
    bindTabs();
    bindActions();

    try {
      const health = await api("/api/health");
      state.health = health;
      $("writerSelect").value = health.default_writer || "claude";
      const allReposOk = Object.values(health.repos || {}).every((r) => r.exists);
      const coverTag = health.keys?.cover_api_key ? "封面生图" : "封面 SVG 版";
      const chNames = (health.channels || []).filter((c) => c.configured).map((c) => c.label);
      const badge = $("envBadge");
      const feishuApp = (health.channels || []).find((c) => c.name === "feishu_app");
      const feishuTag = feishuApp?.configured && !feishuApp.bound ? " · 飞书待绑定" : "";
      badge.textContent = (allReposOk ? `主力仓就绪 · ${coverTag}` : "部分主力仓缺失") + feishuTag;
      badge.title = `已启通知通道：${chNames.join("、") || "无"}` +
        (feishuTag ? "。飞书还没绑定：在飞书里私聊你的机器人，发「绑定」两个字，之后只有你能拍板" : "");
      badge.classList.toggle("ok", allReposOk);
      if (health.scheduler) {
        $("cronEnabled").checked = Boolean(health.scheduler.enabled);
        if (health.scheduler.time) $("cronTime").value = health.scheduler.time;
      }
      if (health.script_engine) {
        $("scriptEngineHint").textContent = `录屏提词器版 · ${health.script_engine} 执笔（无批注，直接开念）`;
      }
      if (!health.keys?.unifuncs_api_key) {
        $("unifuncsLabel").title = "未配置 UNIFUNCS_API_KEY（可选）";
      }
      const maitian = $("maitianLink");
      if (health.maitian_url) {
        maitian.href = health.maitian_url;
        maitian.hidden = false;
      } else {
        maitian.hidden = true;
      }
      const xhsLink = $("xhsFeishuLink");
      if (health.xhs_feishu_url) {
        xhsLink.href = health.xhs_feishu_url;
        xhsLink.hidden = false;
      } else {
        xhsLink.hidden = true;
      }
    } catch {
      $("envBadge").textContent = "服务未连通";
    }

    const es = new EventSource("/api/events");
    es.addEventListener("init", (e) => {
      const data = JSON.parse(e.data);
      state.radar = data.radar;
      state.runs = data.runs || [];
      renderRunSelect();
      renderRadar();
      loadRunArtifacts(currentRun());
    });
    es.addEventListener("radar_updated", (e) => {
      state.radar = JSON.parse(e.data);
      renderRadar();
      renderLamps();
    });
    es.addEventListener("run_updated", (e) => {
      upsertRun(JSON.parse(e.data));
    });
    es.addEventListener("run_log", (e) => {
      const payload = JSON.parse(e.data);
      const run = state.runs.find((r) => r.id === payload.run_id);
      if (run) {
        run.logs = run.logs || [];
        run.logs.push(payload.entry);
        if (payload.stages) run.stages = payload.stages;
        if (run.id === state.currentRunId) renderCurrentRunViews();
      }
    });
  }

  boot();
})();
