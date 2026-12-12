// 总控台扩展视图：课程物料 / 项目总览 / IP 成长，以及剪辑交接、文档查看弹窗。
// 对外暴露 window.AxingHub = { md, openHandoff }，给内容流水线视图复用。
(() => {
  const $ = (id) => document.getElementById(id);

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function toast(msg) {
    const el = $("toast");
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(toast._t);
    toast._t = setTimeout(() => { el.hidden = true; }, 2600);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, { headers: { "Content-Type": "application/json" }, ...opts });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `请求失败 (${res.status})`);
    return data;
  }

  const post = (url, body) => api(url, { method: "POST", body: JSON.stringify(body || {}) });

  async function copy(text, label = "已复制") {
    try {
      await navigator.clipboard.writeText(text);
      toast(label);
    } catch {
      toast("复制失败，请手动选择");
    }
  }

  // ---------- Markdown（含表格、任务列表、删除线） ----------

  function inline(t) {
    return esc(t)
      .replace(/~~(.+?)~~/g, "<del>$1</del>")
      .replace(/==(.+?)==/g, "<mark>$1</mark>")
      .replace(/\[\[(待补[^\]]*)\]\]/g, '<span class="todo-chip">[[$1]]</span>')
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");
  }

  function md(text, base = "") {
    if (!text) return "";
    const lines = text.split("\n");
    const out = [];
    let i = 0;
    let list = null;
    const closeList = () => { if (list) { out.push(`</${list}>`); list = null; } };
    while (i < lines.length) {
      const line = lines[i];
      const t = line.trim();
      if (t.startsWith("```")) {
        closeList();
        const buf = [];
        i += 1;
        while (i < lines.length && !lines[i].trim().startsWith("```")) { buf.push(lines[i]); i += 1; }
        out.push(`<pre>${esc(buf.join("\n"))}</pre>`);
        i += 1;
        continue;
      }
      if (t.startsWith("|") && i + 1 < lines.length && /^\s*\|?\s*:?-{3,}/.test(lines[i + 1])) {
        closeList();
        const cells = (row) => row.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
        const head = cells(line);
        i += 2;
        const rows = [];
        while (i < lines.length && lines[i].trim().startsWith("|")) { rows.push(cells(lines[i])); i += 1; }
        out.push(
          `<table><thead><tr>${head.map((h) => `<th>${inline(h)}</th>`).join("")}</tr></thead><tbody>` +
            rows.map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("") +
            "</tbody></table>"
        );
        continue;
      }
      const img = t.match(/^!\[([^\]]*)\]\(([^)\s]+)\)$/);
      const h = t.match(/^(#{1,4})\s+(.*)$/);
      if (img && base && !/^(https?:|\/)/.test(img[2])) {
        closeList();
        const src = base + img[2].split("/").map(encodeURIComponent).join("/");
        out.push(`<figure class="md-figure"><img src="${esc(src)}" alt="${esc(img[1])}" loading="lazy" /><figcaption>${inline(img[1])}</figcaption></figure>`);
      } else if (h) {
        closeList();
        const lv = Math.min(h[1].length, 3);
        out.push(`<h${lv}>${inline(h[2])}</h${lv}>`);
      } else if (/^[-*]\s+\[[ xX]\]\s+/.test(t)) {
        if (list !== "ul") { closeList(); out.push("<ul>"); list = "ul"; }
        const done = /^[-*]\s+\[[xX]\]/.test(t);
        out.push(`<li class="task">${done ? "☑" : "☐"} ${inline(t.replace(/^[-*]\s+\[[ xX]\]\s+/, ""))}</li>`);
      } else if (/^[-*]\s+/.test(t)) {
        if (list !== "ul") { closeList(); out.push("<ul>"); list = "ul"; }
        out.push(`<li>${inline(t.replace(/^[-*]\s+/, ""))}</li>`);
      } else if (/^\d+\.\s+/.test(t)) {
        if (list !== "ol") { closeList(); out.push("<ol>"); list = "ol"; }
        out.push(`<li>${inline(t.replace(/^\d+\.\s+/, ""))}</li>`);
      } else if (t.startsWith(">")) {
        closeList();
        out.push(`<p class="quote">${inline(t.replace(/^>\s?/, ""))}</p>`);
      } else if (!t || /^-{3,}$/.test(t)) {
        closeList();
      } else {
        closeList();
        out.push(`<p>${inline(t)}</p>`);
      }
      i += 1;
    }
    closeList();
    return out.join("\n");
  }

  function teleprompterHtml(text) {
    return `<div class="teleprompter-view">${String(text || "")
      .split(/\n\s*\n/)
      .filter((p) => p.trim())
      .map((p) => `<p>${esc(p.trim())}</p>`)
      .join("")}</div>`;
  }

  async function fetchOutputText(path) {
    const res = await fetch(`/outputs/${path.split("/").map(encodeURIComponent).join("/")}`);
    if (!res.ok) throw new Error("文件还没生成");
    return res.text();
  }

  // ---------- 视图切换 ----------

  const loaders = {};
  function showView(name) {
    document.body.dataset.view = name;
    document.querySelectorAll(".view-tab").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
    document.querySelectorAll("main.view").forEach((m) => { m.hidden = m.id !== `view-${name}`; });
    try { localStorage.setItem("axing.view", name); } catch { /* 隐私模式 */ }
    if (loaders[name]) loaders[name]();
  }

  // ---------- 弹窗 ----------

  function bindModal(id) {
    const el = $(id);
    el.addEventListener("click", (e) => {
      if (e.target === el || e.target.hasAttribute("data-close")) el.hidden = true;
    });
  }

  let handoffTarget = null;
  function openHandoff(target) {
    handoffTarget = target;
    $("handoffTitle").textContent = target.title || "";
    $("handoffResult").innerHTML = "";
    try {
      const saved = JSON.parse(localStorage.getItem(`axing.handoff.${target.source}.${target.id}`) || "{}");
      $("handoffRaw").value = saved.raw || "";
      $("handoffMats").value = saved.mats || "";
    } catch { /* 无存储 */ }
    $("handoffModal").hidden = false;
  }

  async function runHandoff() {
    if (!handoffTarget) return;
    const body = {
      source: handoffTarget.source,
      id: handoffTarget.id,
      raw_video: $("handoffRaw").value.trim(),
      materials_dir: $("handoffMats").value.trim(),
      platform: $("handoffPlatform").value,
    };
    try {
      localStorage.setItem(
        `axing.handoff.${handoffTarget.source}.${handoffTarget.id}`,
        JSON.stringify({ raw: body.raw_video, mats: body.materials_dir })
      );
    } catch { /* 无存储 */ }
    $("btnHandoffGo").disabled = true;
    try {
      const res = await post("/api/handoff", body);
      const warn = res.warnings?.length ? `<div class="facts-warn">⚠️ ${esc(res.warnings.join("；"))}</div>` : "";
      $("handoffResult").innerHTML = `${warn}
        <div class="hint">已写入同目录 ${esc(res.handoff_file)} · 素材 ${res.materials} 个 · 建议工作目录 ${esc(res.work_dir)}</div>
        <div class="prompt-box"><div class="hub-bar"><strong>一键剪辑提示词</strong><button class="btn btn-xs btn-accent" data-copy="edit">复制</button></div><pre>${esc(res.edit_prompt)}</pre></div>
        <div class="prompt-box"><div class="hub-bar"><strong>开录前提示词（还没录时用）</strong><button class="btn btn-xs" data-copy="prep">复制</button></div><pre>${esc(res.prep_prompt)}</pre></div>`;
      $("handoffResult").querySelector('[data-copy="edit"]').onclick = () => copy(res.edit_prompt, "已复制剪辑提示词");
      $("handoffResult").querySelector('[data-copy="prep"]').onclick = () => copy(res.prep_prompt, "已复制开录前提示词");
    } catch (e) {
      $("handoffResult").innerHTML = `<div class="facts-warn">${esc(e.message)}</div>`;
    } finally {
      $("btnHandoffGo").disabled = false;
    }
  }

  let docTarget = null;
  async function openDoc(projectId, doc) {
    docTarget = { id: projectId, doc };
    $("docTitle").textContent = doc;
    $("docContent").innerHTML = '<div class="empty">读取中…</div>';
    $("docModal").hidden = false;
    try {
      const res = await api(`/api/projects/${encodeURIComponent(projectId)}/doc?path=${encodeURIComponent(doc)}`);
      $("docContent").innerHTML = md(res.content);
    } catch (e) {
      $("docContent").innerHTML = `<div class="empty">${esc(e.message)}（文件夹请用“打开”）</div>`;
    }
  }

  // ---------- 课程物料 ----------

  const course = { data: null, productId: "", jobs: [], jobId: "", tab: "softpost", text: "", poll: null };
  const KIND_LABEL = { softpost: "软文", moments: "朋友圈", script: "口播" };
  const STATUS_LABEL = { pending: "排队", running: "生成中", checking: "核对中", done: "完成", error: "失败" };

  async function loadCourse() {
    try {
      course.data = await api("/api/course");
    } catch (e) {
      $("courseFactsMeta").textContent = e.message;
      return;
    }
    const f = course.data.facts;
    if (!f.ok) {
      $("courseFactsWarn").textContent = f.error;
      return;
    }
    $("courseFactsMeta").textContent = `课程事实总表 · ${f.updated}`;
    $("courseFactsWarn").innerHTML = `价格、期次、链接都来自课程事实总表（最后更新 ${esc(f.updated)}），发之前请核对。
      ${f.pending ? `<details><summary>总表里还没确认的事</summary>${md(f.pending)}</details>` : ""}`;
    if (!course.productId && f.products.length) course.productId = f.products[0].id;
    $("courseProducts").innerHTML = f.products
      .map(
        (p) => `<button type="button" class="product-card ${p.id === course.productId ? "active" : ""} ${p.enabled === false ? "off" : ""}" data-id="${esc(p.id)}">
          <span class="pname">${esc(p.name)}${p.confirmed ? "" : ' <span class="badge warn">价格待你确认</span>'}</span>
          <span class="pprice">${esc(p.price || "未填")}${p.original ? ` <del>${esc(p.original)}</del>` : ""}</span>
          <span class="pstatus">${esc([p.period, p.status].filter(Boolean).join(" · "))}${p.enabled === false ? " · 已停卖" : ""}</span></button>`
      )
      .join("");
    const cur = f.products.find((p) => p.id === course.productId);
    if (cur) {
      $("courseEditor").innerHTML = `
        <div class="field-row">
          <label class="field"><span>现价</span><input data-f="price" value="${esc(cur.price)}" /></label>
          <label class="field"><span>原价</span><input data-f="original" value="${esc(cur.original)}" placeholder="没有就空着" /></label>
        </div>
        <div class="field-row">
          <label class="field"><span>期次</span><input data-f="period" value="${esc(cur.period)}" placeholder="如 第 4 期；空着就不写期次" /></label>
          <label class="field"><span>状态</span><input data-f="status" value="${esc(cur.status)}" /></label>
        </div>
        <div class="field-row editor-foot">
          <label class="checks"><input type="checkbox" data-f="enabled" ${cur.enabled === false ? "" : "checked"} /> 在卖</label>
          <button class="btn btn-xs btn-accent" type="button" id="btnSaveCourse">保存价格期次</button>
        </div>
        <div class="hint">${cur.confirmed ? `你 ${esc(cur.confirmed_at || "")} 确认过` : "还没确认过：现在是从课程事实总表抄来的"} · 资料 ${cur.sources.length} 份 · 配图 ${cur.images.length} 张</div>`;
      $("btnSaveCourse").onclick = async () => {
        const fields = {};
        $("courseEditor").querySelectorAll("[data-f]").forEach((el) => {
          fields[el.dataset.f] = el.type === "checkbox" ? el.checked : el.value;
        });
        try {
          await post(`/api/course/products/${encodeURIComponent(cur.id)}`, { fields });
          toast("已保存，之后生成都按这个价格期次写");
          loadCourse();
        } catch (e) { toast(e.message); }
      };
    }
    $("courseProducts").querySelectorAll(".product-card").forEach((b) => {
      b.onclick = () => { course.productId = b.dataset.id; loadCourse(); };
    });
    const sel = $("coursePlatform");
    if (!sel.options.length) {
      sel.innerHTML = course.data.platforms.map((p) => `<option>${esc(p)}</option>`).join("");
      $("courseEngine").value = course.data.default_engine || "deepseek";
      $("courseStage").innerHTML = '<option value="">不指定</option>' + (course.data.stages || [])
        .map((st) => `<option value="${esc(st.id)}" title="${esc(st.task)}">${esc(st.id)} ${esc(st.name)}（意图 ${esc(st.intent)}）</option>`).join("");
    }
    renderJobs(course.data.jobs);
  }

  function renderJobs(jobs) {
    course.jobs = jobs;
    $("courseJobsMeta").textContent = jobs.length ? `${jobs.length} 个` : "";
    if (!jobs.length) {
      $("courseJobs").innerHTML = '<div class="empty">还没有课程任务。</div>';
    } else {
      if (!course.jobId) course.jobId = jobs[0].id;
      $("courseJobs").innerHTML = jobs
        .map(
          (j) => `<button type="button" class="job-item ${j.id === course.jobId ? "active" : ""}" data-id="${esc(j.id)}">
            <div class="jt">${esc(j.product.name)}</div>
            <div class="jm">${esc(j.created_at)} · ${esc(j.platform)}${j.stage ? ` · 写给 ${esc(j.stage)}` : ""} · ${esc(j.engine)}</div>
            ${j.kinds.map((k) => `<span class="chip ${esc(j.status[k])}">${KIND_LABEL[k]} ${STATUS_LABEL[j.status[k]] || j.status[k]}</span>`).join("")}
          </button>`
        )
        .join("");
      $("courseJobs").querySelectorAll(".job-item").forEach((b) => {
        b.onclick = () => { course.jobId = b.dataset.id; renderJobs(course.jobs); };
      });
    }
    renderCourseContent();
    const busy = jobs.some((j) => Object.values(j.status).some((s) => ["running", "pending", "checking"].includes(s)));
    clearTimeout(course.poll);
    if (busy && document.body.dataset.view === "course") course.poll = setTimeout(refreshJobs, 3000);
  }

  async function refreshJobs() {
    try {
      const data = await api("/api/course");
      course.data = data;
      renderJobs(data.jobs);
    } catch { /* 下次再试 */ }
  }

  const TAB_KIND = { softpost: "softpost", moments: "moments", table: "script", tele: "script" };

  async function renderCourseContent() {
    const job = course.jobs.find((j) => j.id === course.jobId);
    document.querySelectorAll("#courseTabs .tab").forEach((b) => b.classList.toggle("active", b.dataset.ctab === course.tab));
    $("btnCourseOpenHtml").hidden = !(job && course.tab === "softpost" && job.files?.softpost_html);
    if (!job) return;
    $("courseViewTitle").textContent = job.product.name;
    $("courseViewMeta").textContent = `${job.product.price}${job.product.period ? " · " + job.product.period : ""} · ${job.platform}`;
    $("courseSources").innerHTML = job.sources_used?.length
      ? `这次喂给模型：课程事实总表、关于我、IP 说明书、写法规则，加 ${job.sources_used.map((r) => `<a href="#" data-open="${esc(r)}">${esc(r.split("/").pop())}</a>`).join("、")}`
      : "";
    $("courseSources").querySelectorAll("[data-open]").forEach((a) => { a.onclick = (e) => { e.preventDefault(); openKnowledge(a.dataset.open); }; });
    const kind = TAB_KIND[course.tab];
    const status = job.status[kind];
    const f = job.files || {};
    const el = $("courseContent");
    course.text = "";
    if (!job.kinds.includes(kind)) {
      $("courseHint").textContent = "这次没勾这一项，可以点“重跑这项”补生成";
      el.innerHTML = '<div class="empty">这个任务没有生成这一项。</div>';
      return;
    }
    if (status !== "done" && status !== "checking") {
      const waited = Math.max(0, Math.round((Date.now() - new Date(job.created_at.replace(" ", "T")).getTime()) / 1000));
      $("courseHint").textContent = status === "error" ? "生成失败" : `${job.engine} 正在写，已等 ${waited} 秒`;
      el.innerHTML = `<div class="empty">${status === "error" ? esc(job.errors?.[kind]) : `${esc(job.engine)} 正在写…已等 ${waited} 秒（细写一般 1–4 分钟，快写更快）`}</div>`;
      return;
    }
    const by = job.written_by?.[kind] || job.engine;
    const sec = ` · 执笔：${by}${job.write_seconds?.[kind] ? `（写了 ${job.write_seconds[kind]}s）` : ""}`;
    const issues = job.checks?.[kind] || [];
    const checkBox = status === "checking"
      ? `<div class="facts-warn">已经写好，可以先看。正在用 ${esc(job.checked_by?.[kind] || "模型")} 对照事实表核对，核对完会在这里标出没依据的说法。</div>`
      : issues.length
      ? `<div class="facts-warn"><strong>发之前先看：自动核对标出 ${issues.length} 处没依据的说法</strong><ul>${issues
          .map((i) => `<li>${i.quote ? `“${esc(i.quote)}”：` : ""}${esc(i.problem)}</li>`)
          .join("")}</ul></div>`
      : '<div class="hint check-ok">自动核对：没发现事实表以外的说法</div>';
    try {
      if (course.tab === "moments") {
        const posts = f.moments || [];
        course.text = posts.map((p) => p.text).join("\n\n------\n\n");
        $("courseHint").textContent = `${posts.length} 条，每条可单独复制${sec}`;
        el.innerHTML = checkBox + posts
          .map(
            (p, i) => `<div class="moment-card"><div class="mh"><span class="ma">${i + 1}. ${esc(p.angle)}</span>
              <button class="btn btn-xs" data-i="${i}">复制</button></div>
              <div class="mt">${esc(p.text)}</div>
              ${p.image_file ? `<div class="mimg">${/\.html?$/.test(p.image_file) ? "" : `<img src="/api/course/file?path=${encodeURIComponent(p.image_file)}" alt="" loading="lazy" />`}
                <div><div class="mi">配图：${esc(p.image_file)}</div><div class="mi">${esc(p.image)}</div>
                <button class="btn btn-xs" data-open="${esc(p.image_file)}">打开这张图</button></div></div>`
              : `<div class="mi">配图建议（没有现成的图）：${esc(p.image)}</div>`}</div>`
          )
          .join("");
        el.querySelectorAll("[data-open]").forEach((b) => { b.onclick = () => openKnowledge(b.dataset.open); });
        el.querySelectorAll("[data-i]").forEach((b) => { b.onclick = () => copy(posts[+b.dataset.i].text, "已复制这条朋友圈"); });
        return;
      }
      const file = { softpost: f.softpost_file, table: f.script_table_file, tele: f.script_file }[course.tab];
      const text = await fetchOutputText(`课程/${job.id}/${file}`);
      course.text = text;
      if (course.tab === "tele") {
        $("courseHint").textContent = `纯文字，直接贴进提词器 · ${f.script_chars} 字约 ${f.script_seconds} 秒${sec}`;
        el.innerHTML = checkBox + `<div class="tele-view">${teleHtml(text, "x.txt")}</div>`;
      } else if (course.tab === "table") {
        $("courseHint").textContent = `剪辑用：每行标了画面类型和素材 · 缺素材 ${(f.script_missing || []).length} 项${sec}`;
        el.innerHTML = checkBox + md(text);
      } else {
        $("courseHint").textContent = `Markdown，用了 ${(f.softpost_images || []).length} 张现成配图${sec}`;
        el.innerHTML = checkBox + md(text, `/outputs/课程/${encodeURIComponent(job.id)}/`);
      }
    } catch (e) {
      el.innerHTML = `<div class="empty">${esc(e.message)}</div>`;
    }
  }

  async function generateCourse() {
    const kinds = [...document.querySelectorAll("#courseKinds input:checked")].map((c) => c.value);
    if (!course.productId) return toast("先选一门课");
    if (!kinds.length) return toast("至少勾一项");
    $("btnCourseGenerate").disabled = true;
    try {
      const res = await post("/api/course/jobs", {
        product_id: course.productId,
        kinds,
        platform: $("coursePlatform").value,
        seconds: +$("courseSeconds").value || 60,
        engine: $("courseEngine").value,
        effort: $("courseEffort").value,
        stage: $("courseStage").value,
        notes: $("courseNotes").value,
      });
      course.jobId = res.job.id;
      course.tab = kinds.includes("script") ? "tele" : kinds[0] === "moments" ? "moments" : "softpost";
      toast("已开始生成，写好会自动刷新");
      await refreshJobs();
    } catch (e) {
      toast(e.message);
    } finally {
      $("btnCourseGenerate").disabled = false;
    }
  }

  function openKnowledge(rel) {
    post("/api/course/open", { path: rel }).then(() => toast("已用系统打开")).catch((e) => toast(e.message));
  }

  // ---------- 项目总览 ----------

  async function loadProjects() {
    $("projectsMeta").textContent = "读取中…";
    let data;
    try {
      data = await api("/api/projects");
    } catch (e) {
      $("projectsMeta").textContent = e.message;
      return;
    }
    const ps = data.projects;
    const dirty = ps.filter((p) => p.git?.dirty).length;
    const ahead = ps.filter((p) => p.git?.ahead).length;
    $("projectsMeta").textContent = `${ps.length} 个项目 · ${dirty} 个有未提交改动 · ${ahead} 个有没推送的提交 · 清单在 projects.json`;
    $("projectGrid").innerHTML = ps.map(projectCard).join("");
    $("projectGrid").querySelectorAll("[data-doc]").forEach((b) => {
      b.onclick = () => openDoc(b.dataset.pid, b.dataset.doc);
    });
    $("projectGrid").querySelectorAll("[data-open]").forEach((b) => {
      b.onclick = () => post("/api/projects/open", { id: b.dataset.open, doc: "" }).then(() => toast("已在 Finder 打开")).catch((e) => toast(e.message));
    });
  }

  function projectCard(p) {
    if (!p.exists) {
      return `<div class="project-card missing"><div class="ph"><span class="pn">${esc(p.name)}</span><span class="badge warn">本机没有</span></div><div class="pp">${esc(p.abs_path)}</div></div>`;
    }
    const g = p.git || {};
    const badges = [
      g.branch ? `<span class="badge">${esc(g.branch)}</span>` : "",
      g.dirty ? `<span class="badge warn">${g.dirty} 个未提交</span>` : g.branch ? '<span class="badge ok">干净</span>' : "",
      g.ahead ? `<span class="badge hot">${g.ahead} 个没推送</span>` : "",
      p.url ? `<a class="badge" href="${esc(p.url)}" target="_blank" rel="noopener">线上 ↗</a>` : "",
    ].join(" ");
    const cl = p.checklist_status;
    const clHtml = cl
      ? `<div class="hint">清单 ${esc(p.checklist)}：已完成 ${cl.done} / 未完成 ${cl.open}</div>
         <div class="progress"><span style="width:${cl.done + cl.open ? Math.round((cl.done / (cl.done + cl.open)) * 100) : 0}%"></span></div>
         ${cl.items.length ? `<ul class="open-items">${cl.items.slice(0, 5).map((t) => `<li>${esc(t)}</li>`).join("")}${cl.open > 5 ? `<li>…还有 ${cl.open - 5} 项</li>` : ""}</ul>` : ""}`
      : "";
    const children = p.children?.length
      ? `<div class="children">${esc(p.subdirs)}/：${p.children.slice(0, 8).map((c) => esc(c.name) + (c.has_delivery ? " ✓" : "")).join("、")}</div>`
      : "";
    const dirtyFiles = g.dirty_files?.length ? `<div class="pdirty">${esc(g.dirty_files.join("\n"))}${g.dirty > g.dirty_files.length ? "\n…" : ""}</div>` : "";
    const docs = (p.docs_exist || [])
      .map((d) => `<button class="btn btn-xs" data-pid="${esc(p.id)}" data-doc="${esc(d)}">${esc(d.split("/").pop())}</button>`)
      .join("");
    return `<div class="project-card">
      <div class="ph"><span class="pn">${esc(p.name)}</span><span class="pp">${esc(p.path)}</span></div>
      <div class="pr">${esc(p.role || "")}</div>
      <div>${badges}</div>
      ${g.last_date ? `<div class="pcommit">最后提交 ${esc(g.last_date)}：${esc(g.last_msg)}</div>` : ""}
      ${dirtyFiles}${clHtml}${children}
      <div class="pbtns">${docs}<button class="btn btn-xs" data-open="${esc(p.id)}">打开文件夹</button></div>
    </div>`;
  }

  // ---------- 提词器 / 脚本库 ----------

  let teleTarget = "";
  function teleHtml(text, name) {
    const isPlain = /\.txt$/i.test(name) || /〔/.test(text);
    if (!isPlain) return `<div class="markdown-view md-mode">${md(text)}</div>`;
    const blocks = text.split(/\n\s*\n/).filter((b) => b.trim());
    return blocks
      .map((b, i) => {
        const lines = b.split("\n");
        if (i === 0 && /录屏提词器|提词器/.test(lines[0]) && !/^〔/.test(lines[0])) return `<div class="tele-head">${esc(b)}</div>`;
        return lines
          .map((ln) => (/^\s*〔.*〕\s*$/.test(ln) ? `<span class="cue">${esc(ln.trim())}</span>` : `<p>${esc(ln)}</p>`))
          .join("");
      })
      .join("");
  }

  async function openTeleprompter(path) {
    teleTarget = path;
    $("teleTitle").textContent = path.split("/").pop();
    $("telePath").textContent = path;
    $("teleContent").innerHTML = '<div class="empty">读取中…</div>';
    $("teleModal").hidden = false;
    try {
      const res = await api(`/api/scripts/text?path=${encodeURIComponent(path)}`);
      $("teleContent").dataset.raw = res.content;
      $("teleContent").innerHTML = teleHtml(res.content, res.name);
    } catch (e) {
      $("teleContent").innerHTML = `<div class="empty">${esc(e.message)}</div>`;
    }
  }

  function teleSize(delta) {
    const el = $("teleContent");
    const cur = parseInt(getComputedStyle(el).getPropertyValue("--tele-size")) || 22;
    const next = Math.max(14, Math.min(48, cur + delta));
    el.style.setProperty("--tele-size", `${next}px`);
    try { localStorage.setItem("axing.teleSize", String(next)); } catch { /* 无存储 */ }
  }

  async function loadScripts() {
    let data;
    try { data = await api("/api/scripts"); } catch (e) { $("scriptsMeta").textContent = e.message; return; }
    const q = $("scriptsFilter").value.trim();
    const list = data.scripts.filter((s) => !q || s.topic.includes(q) || s.path.includes(q));
    const groups = new Map();
    list.forEach((s) => { if (!groups.has(s.topic)) groups.set(s.topic, []); groups.get(s.topic).push(s); });
    $("scriptsMeta").textContent = `${data.scripts.length} 份脚本，${groups.size} 个作品 / 主题（扫的是 projects.json 里登记的仓库，按最近修改排）`;
    $("scriptsGrid").innerHTML = [...groups.entries()]
      .map(([topic, items]) => `<div class="project-card"><div class="ph"><span class="pn">${esc(topic)}</span><span class="pp">${esc(items[0].project)}</span></div>
        ${items.length > 1 ? `<div><button class="btn btn-xs" data-cleanup="${esc(topic)}">只留最新</button></div>` : ""}
        ${items.map((s) => `<div class="script-row"><div><strong>${esc(s.kind)}</strong>${s.has_cues ? ' <span class="badge ok">带〔〕操作</span>' : ""} · ${esc(s.mtime)}<div class="sp">${esc(s.path)}</div></div>
          <span class="toolbar-btns"><button class="btn btn-xs btn-accent" data-tele="${esc(s.path)}">打开</button><button class="btn btn-xs" data-del="${esc(s.path)}">删除</button></span></div>`).join("")}</div>`)
      .join("") || '<div class="empty">没找到脚本。</div>';
    $("scriptsGrid").querySelectorAll("[data-tele]").forEach((b) => { b.onclick = () => openTeleprompter(b.dataset.tele); });
    $("scriptsGrid").querySelectorAll("[data-del]").forEach((b) => {
      b.onclick = async () => {
        if (!confirm(`把这份脚本移到废纸篓？\n${b.dataset.del}\n（能从废纸篓放回去）`)) return;
        try { const r = await post("/api/scripts/delete", { path: b.dataset.del }); toast(`已移到废纸篓：${r.moved}`); loadScripts(); }
        catch (e) { toast(e.message); }
      };
    });
    $("scriptsGrid").querySelectorAll("[data-cleanup]").forEach((b) => {
      b.onclick = async () => {
        try {
          const plan = await post("/api/scripts/cleanup", { topic: b.dataset.cleanup, dry_run: true });
          if (!plan.drop.length) return toast("已经只有最新版本了");
          const msg = `「${plan.topic}」只留：\n${plan.keep.map((p) => p.split("/").pop()).join("\n")}\n\n移到废纸篓：\n${plan.drop.map((p) => p.split("/").pop()).join("\n")}`;
          if (!confirm(msg)) return;
          await post("/api/scripts/cleanup", { topic: b.dataset.cleanup, dry_run: false });
          toast(`已清理 ${plan.drop.length} 份旧版本`);
          loadScripts();
        } catch (e) { toast(e.message); }
      };
    });
  }

  // ---------- 全局“写作用谁” ----------

  async function loadGlobalWriter() {
    try {
      const h = await api("/api/health");
      const labels = h.engine_labels || {};
      $("globalWriter").innerHTML = Object.entries(labels)
        .map(([k, v]) => `<option value="${esc(k)}" ${k === h.default_writer ? "selected" : ""}>${esc(v)}${h.engine_available?.[k] === false ? "（未配置）" : ""}</option>`)
        .join("");
      const ws = document.getElementById("writerSelect");
      if (ws) ws.value = h.default_writer;
      const ce = document.getElementById("courseEngine");
      if (ce) ce.value = h.default_writer;
    } catch { /* 服务没起来时先不管 */ }
  }

  async function changeGlobalWriter() {
    const v = $("globalWriter").value;
    try {
      await post("/api/settings", { values: { DEFAULT_WRITER: v } });
      toast(`之后的写作都用：${$("globalWriter").selectedOptions[0].textContent}`);
      loadGlobalWriter();
    } catch (e) { toast(e.message); }
  }

  // ---------- 设置 ----------

  async function openSettings() {
    $("settingsModal").hidden = false;
    $("settingsBody").innerHTML = '<div class="empty">读取中…</div>';
    try {
      renderSettings((await api("/api/settings")).settings);
    } catch (e) { $("settingsBody").innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  }

  function renderSettings(list) {
    const groups = new Map();
    list.forEach((s) => { if (!groups.has(s.group)) groups.set(s.group, []); groups.get(s.group).push(s); });
    $("settingsBody").innerHTML = [...groups.entries()].map(([g, items]) => `<h3 class="hub-h3">${esc(g)}</h3>
      ${items.map((s) => {
        const input = s.choices
          ? `<select class="select" data-env="${esc(s.env)}">${s.choices.map((c) => `<option ${c === (s.value || s.default) ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>`
          : `<input data-env="${esc(s.env)}" type="${s.secret ? "password" : "text"}" autocomplete="off"
              value="${s.secret ? "" : esc(s.value)}" placeholder="${esc(s.secret ? (s.value || "还没配，粘贴 Key") : (s.default ? `默认 ${s.default}` : ""))}" />`;
        return `<label class="field setting-row"><span>${esc(s.label)} ${s.secret ? (s.configured ? `<span class="badge ok">${esc(s.value)}</span>` : '<span class="badge warn">未配置</span>') : ""}
            ${s.site ? `<a href="${esc(s.site)}" target="_blank" rel="noopener">去 ${esc(s.site_label || s.site)} 拿 ↗</a>` : ""}</span>
          ${input}${s.note ? `<span class="hint">${esc(s.note)}</span>` : ""}</label>`;
      }).join("")}`).join("");
  }

  async function saveSettings() {
    const values = {};
    $("settingsBody").querySelectorAll("[data-env]").forEach((el) => { values[el.dataset.env] = el.value; });
    try {
      const res = await post("/api/settings", { values });
      toast(res.changed.length ? `已保存：${res.changed.join("、")}` : "没有改动");
      renderSettings(res.settings);
      loadGlobalWriter();
    } catch (e) { toast(e.message); }
  }

  // ---------- 今天 ----------

  const KIND_HINT = { 计划: "计划表里今天这一格", 马上到: "3 天内要到", 刚过期: "刚过去，确认做完没有", 还没拍: "有脚本还没拍", 清单: "清单里没勾" };

  function todoRow(it) {
    return `<div class="todo-row ${it.done ? "done" : ""}">
      <input type="checkbox" data-done="${esc(it.id)}" ${it.done ? "checked" : ""} title="勾掉（只记在看板）" />
      <div class="todo-main">
        <div class="todo-text">${esc(it.text)}</div>
        ${it.scripts?.length || it.convert ? `<div class="todo-scripts">${(it.scripts || []).slice(0, 3).map((p, n) => `<button class="btn btn-xs ${n === 0 ? "btn-accent" : ""}" data-tele="${esc(p)}">${n === 0 ? "打开脚本" : "其他版本"}：${esc(p.split("/").pop())}</button>`).join("")}
          ${it.convert ? `<button class="btn btn-xs" data-convert='${esc(JSON.stringify(it.convert))}'>生成〔〕提词器版（${esc(String(it.convert.seconds))} 秒）</button>` : ""}</div>` : ""}
        <div class="todo-src"><span class="chip ${it.kind === "刚过期" ? "error" : it.kind === "计划" ? "done" : "pending"}">${esc(it.kind)}</span>
          ${it.when ? `<strong>${esc(it.when)}</strong> · ` : ""}${esc(it.project)} · <a href="#" data-src="${esc(it.source)}">${esc(it.source)}</a></div>
      </div></div>`;
  }

  async function loadToday() {
    let t;
    try { t = await api("/api/today"); } catch (e) { $("todayPicks").innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
    $("todayTitle").textContent = `今天（${t.date} 周${t.weekday}）建议先做`;
    const open = t.items.filter((i) => !i.done).length;
    $("todayMeta").textContent = `共 ${t.items.length} 条，未完成 ${open}`;
    $("todayPicks").innerHTML = t.picks.map(todoRow).join("") || '<div class="empty">今天没有挑出待办。</div>';
    const groups = {};
    t.items.forEach((i) => { (groups[i.kind] = groups[i.kind] || []).push(i); });
    $("todayAll").innerHTML = Object.entries(groups)
      .map(([k, list]) => `<details class="ip-q" ${k === "刚过期" || k === "还没拍" ? "open" : ""}><summary>${esc(k)}（${list.length}）<span class="hint"> ${esc(KIND_HINT[k] || "")}</span></summary>${list.map(todoRow).join("")}</details>`)
      .join("");
    $("todayChangesMeta").textContent = `${t.changes.length} 个项目`;
    $("todayChanges").innerHTML = t.changes
      .map((c) => `<div class="project-card"><div class="ph"><span class="pn">${esc(c.project)}</span><span class="pp">${esc(c.path)}</span></div>
        ${c.commits.length ? `<div class="hint">今天的提交</div><ul class="open-items">${c.commits.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
        ${c.touched.length ? `<div class="hint">今天改了还没提交</div><div class="pdirty">${esc(c.touched.join("\n"))}</div>` : ""}</div>`)
      .join("") || '<div class="empty">今天各仓库还没有改动。</div>';
    document.querySelectorAll("#view-today [data-done]").forEach((cb) => {
      cb.onchange = () => post("/api/today/done", { id: cb.dataset.done, done: cb.checked }).then(loadToday).catch((e) => toast(e.message));
    });
    document.querySelectorAll("#view-today [data-tele]").forEach((b) => { b.onclick = () => openTeleprompter(b.dataset.tele); });
    document.querySelectorAll("#view-today [data-convert]").forEach((b) => {
      b.onclick = async () => {
        const c = JSON.parse(b.dataset.convert);
        b.disabled = true;
        b.textContent = "DeepSeek 正在改写成提词器版，约 1–3 分钟…";
        try {
          const res = await post("/api/scripts/convert", c);
          toast(`已生成：${res.teleprompter_file}（${res.engine}）`);
          await loadToday();
          openTeleprompter(res.teleprompter_path);
        } catch (e) { toast(e.message); b.disabled = false; b.textContent = "重试生成"; }
      };
    });
    document.querySelectorAll("#view-today [data-src]").forEach((a) => {
      a.onclick = (e) => { e.preventDefault(); post("/api/today/open", { source: a.dataset.src }).then(() => toast("已用系统打开")).catch((er) => toast(er.message)); };
    });
  }

  // ---------- IP 成长 ----------

  const ip = { data: null };

  async function loadIp() {
    try {
      ip.data = await api("/api/ip");
    } catch (e) {
      $("ipManual").innerHTML = `<div class="empty">${esc(e.message)}</div>`;
      return;
    }
    const { plan, metrics, months, journal } = ip.data;
    if (!plan.ok) {
      $("ipManual").innerHTML = `<div class="empty">没找到 IP 总方案：${esc(plan.path)}</div>`;
    } else {
      $("ipManualMeta").textContent = `IP 待办 ${plan.todos.open} 项未完成 · 只读，改请去 aboutaxing`;
      $("ipManual").innerHTML = md(plan.manual);
      const openQ = plan.open_questions.filter((q) => !q.closed).length;
      const openGap = plan.data_gaps.filter((q) => !q.closed).length;
      $("ipQMeta").textContent = `问题 ${openQ} · 数据缺口 ${openGap}`;
      const qHtml = (items) =>
        items
          .sort((a, b) => a.closed - b.closed)
          .map((q) => `<details class="ip-q ${q.closed ? "closed" : ""}"><summary>${q.no}. ${esc(q.title)}${q.closed ? "（已答）" : ""}</summary><div class="qt">${esc(q.text)}</div></details>`)
          .join("");
      $("ipQuestions").innerHTML = qHtml(plan.open_questions) || '<div class="empty">无</div>';
      $("ipGaps").innerHTML = qHtml(plan.data_gaps) || '<div class="empty">无</div>';
      $("ipChanges").innerHTML = md(plan.recent_changes.join("\n"));
    }

    if (!$("ipMonth").value) $("ipMonth").value = new Date().toISOString().slice(0, 7);
    if (!$("ipMetricInputs").children.length) {
      $("ipMetricInputs").innerHTML = metrics
        .map((m) => `<label class="field"><span>${esc(m.label)}（${esc(m.unit)}）</span><input type="number" step="any" data-key="${esc(m.key)}" /></label>`)
        .join("");
    }
    fillMonthForm();
    $("ipMonthMeta").textContent = months.length ? `已记 ${months.length} 个月` : "还没记过";
    $("ipMonths").innerHTML = months.length
      ? `<table><thead><tr><th>月份</th>${metrics.map((m) => `<th title="${esc(m.label)}">${esc(m.label.slice(0, 6))}</th>`).join("")}</tr></thead><tbody>
          ${months
            .map(
              (r) => `<tr><td>${esc(r.month)}</td>${metrics.map((m) => `<td>${r[m.key] ?? "—"}</td>`).join("")}</tr>` +
                (r.note ? `<tr><td></td><td class="note" colspan="${metrics.length}">${esc(r.note)}</td></tr>` : "")
            )
            .join("")}</tbody></table>`
      : "";
    $("ipJournal").innerHTML = journal
      .map((j) => `<div class="je ${j.kind === "ai" ? "ai" : ""}"><div class="jts">${esc(j.ts)}${j.kind === "ai" ? " · AI 提的问题" : ""}</div><div class="jtx">${esc(j.text)}</div></div>`)
      .join("") || '<div class="empty">还没有笔记。</div>';
    loadOutput();
  }

  function fillMonthForm() {
    const row = (ip.data?.months || []).find((r) => r.month === $("ipMonth").value) || {};
    $("ipMetricInputs").querySelectorAll("input").forEach((inp) => { inp.value = row[inp.dataset.key] ?? ""; });
    $("ipMonthNote").value = row.note || "";
  }

  async function loadOutput() {
    // 这个月在总控台里产出了什么（文章任务 + 课程任务），对照“每周至少一件主线内容”
    try {
      const [st, cs] = await Promise.all([api("/api/state"), api("/api/course")]);
      const month = new Date().toISOString().slice(0, 7);
      const runs = (st.runs || []).filter((r) => String(r.created_at || r.id).replace(/^(\d{4})(\d{2}).*/, "$1-$2").startsWith(month) || String(r.created_at || "").startsWith(month));
      const jobs = (cs.jobs || []).filter((j) => String(j.created_at).startsWith(month));
      $("ipOutput").textContent = `本月在总控台：文章 ${runs.length} 篇、课程物料 ${jobs.length} 次。说明书要求每周至少一件主线内容。`;
    } catch { /* 忽略 */ }
  }

  // ---------- 绑定 ----------

  function bind() {
    document.querySelectorAll(".view-tab[data-view]").forEach((b) => { b.onclick = () => showView(b.dataset.view); });
    loaders.today = loadToday;
    bindModal("settingsModal");
    $("globalWriter").onchange = changeGlobalWriter;
    loadGlobalWriter();
    $("btnSettings").onclick = (e) => { e.stopPropagation(); openSettings(); };
    $("btnSettingsSave").onclick = saveSettings;
    loaders.scripts = loadScripts;
    bindModal("teleModal");
    $("scriptsFilter").oninput = loadScripts;
    $("btnTeleBigger").onclick = () => teleSize(2);
    $("btnTeleSmaller").onclick = () => teleSize(-2);
    $("btnTeleCopy").onclick = () => copy($("teleContent").dataset.raw || "", "已复制全文");
    $("btnTeleOpen").onclick = () => teleTarget && post("/api/scripts/open", { path: teleTarget }).then(() => toast("已用系统打开")).catch((e) => toast(e.message));
    try {
      const size = localStorage.getItem("axing.teleSize");
      if (size) $("teleContent").style.setProperty("--tele-size", `${size}px`);
    } catch { /* 无存储 */ }
    loaders.course = loadCourse;
    loaders.projects = loadProjects;
    loaders.ip = loadIp;
    bindModal("handoffModal");
    bindModal("docModal");
    $("btnHandoffGo").onclick = runHandoff;
    $("btnDocOpen").onclick = () => {
      if (docTarget) post("/api/projects/open", docTarget).then(() => toast("已用系统打开")).catch((e) => toast(e.message));
    };

    $("btnCourseGenerate").onclick = generateCourse;
    document.querySelectorAll("#courseTabs .tab").forEach((b) => {
      b.onclick = () => { course.tab = b.dataset.ctab; renderCourseContent(); };
    });
    $("btnCourseCopy").onclick = () => (course.text ? copy(course.text) : toast("没有可复制的内容"));
    $("btnCourseRetry").onclick = async () => {
      if (!course.jobId) return toast("先选一个课程任务");
      try {
        await post(`/api/course/jobs/${encodeURIComponent(course.jobId)}/retry`, { kind: TAB_KIND[course.tab] });
        toast("已重跑");
        refreshJobs();
      } catch (e) { toast(e.message); }
    };
    $("btnCourseOpenHtml").onclick = () => {
      const job = course.jobs.find((j) => j.id === course.jobId);
      if (job?.files?.softpost_html) window.open(`/outputs/课程/${encodeURIComponent(job.id)}/${encodeURIComponent(job.files.softpost_html)}`, "_blank");
    };
    $("btnCourseHandoff").onclick = () => {
      const job = course.jobs.find((j) => j.id === course.jobId);
      if (!job) return toast("先选一个课程任务");
      if (job.status.script !== "done") return toast("这个任务的课程口播还没生成好");
      openHandoff({ source: "course", id: job.id, title: `${job.product.name} 课程口播` });
    };

    $("btnProjectsRefresh").onclick = loadProjects;
    $("btnTodayRefresh").onclick = loadToday;

    $("ipMonth").onchange = fillMonthForm;
    $("ipMonthForm").onsubmit = async (e) => {
      e.preventDefault();
      const values = {};
      $("ipMetricInputs").querySelectorAll("input").forEach((inp) => { values[inp.dataset.key] = inp.value; });
      try {
        await post("/api/ip/month", { month: $("ipMonth").value, values, note: $("ipMonthNote").value });
        toast("已记下");
        loadIp();
      } catch (err) { toast(err.message); }
    };
    $("ipJournalForm").onsubmit = async (e) => {
      e.preventDefault();
      try {
        await post("/api/ip/journal", { text: $("ipJournalText").value });
        $("ipJournalText").value = "";
        loadIp();
      } catch (err) { toast(err.message); }
    };
    $("btnIpReflect").onclick = async () => {
      $("btnIpReflect").disabled = true;
      $("btnIpReflect").textContent = "想问题中…";
      try {
        await post("/api/ip/reflect", {});
        loadIp();
      } catch (err) {
        toast(err.message);
      } finally {
        $("btnIpReflect").disabled = false;
        $("btnIpReflect").textContent = "帮我想想";
      }
    };

    let initial = "today";
    try { initial = localStorage.getItem("axing.view") || "today"; } catch { /* 隐私模式 */ }
    // 链接直达：#view=scripts、#tele=<脚本路径>（截图、收藏书签都能用）
    const hash = new URLSearchParams(location.hash.slice(1));
    if (hash.get("view")) initial = hash.get("view");
    showView(document.querySelector(`.view-tab[data-view="${initial}"]`) ? initial : "pipeline");
    if (hash.get("tele")) openTeleprompter(hash.get("tele"));
  }

  window.AxingHub = { md, openHandoff, teleprompterHtml: (text) => `<div class="tele-view tele-compact">${teleHtml(text, "x.txt")}</div>` };
  document.addEventListener("DOMContentLoaded", bind);
})();
