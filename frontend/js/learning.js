const $ = (id) => document.getElementById(id);
let resourceId, quiz;
let materials = [];
let working = false;
let practiceView = "quiz";
let questionIndex = 0;
const draftKey = (id) => `learning-draft-${id}`;
function hasOpenQuiz() {
  return quiz?.status === "answering";
}
function confirmLeave() {
  return (
    !hasOpenQuiz() ||
    confirm("当前练习还未提交，草稿已保存在此浏览器。确定切换吗？")
  );
}
function el(tag, value) {
  const e = document.createElement(tag);
  e.textContent = value;
  return e;
}
async function api(path, body, raw = false) {
  const response = await fetch(
    "/api/learning" + path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: raw ? {} : { "Content-Type": "application/json" },
          body: raw ? body : JSON.stringify(body),
        },
  );
  const data = await response.json();
  if (!response.ok)
    throw Error(typeof data.detail === "string" ? data.detail : "输入无效");
  return data;
}
async function busy(action, message = "正在加载…") {
  if (working) return;
  working = true;
  $("workspace").setAttribute("aria-busy", "true");
  document.querySelectorAll("button").forEach((b) => (b.disabled = true));
  $("status").className = "muted";
  $("status").textContent = message;
  try {
    await action();
    $("status").textContent = "";
  } catch (e) {
    $("status").className = "error";
    $("status").textContent = e.message;
  } finally {
    working = false;
    $("workspace").setAttribute("aria-busy", "false");
    document.querySelectorAll("button").forEach((b) => (b.disabled = false));
    syncPracticeView();
  }
}
async function refresh() {
  materials = await api("/materials");
  renderMaterials();
}
function renderMaterials() {
  const query = $("search").value.trim().toLowerCase();
  const records = materials.filter((r) =>
    r.title.toLowerCase().includes(query),
  );
  $("materials").replaceChildren();
  if (!records.length)
    $("materials").append(
      el("p", query ? "没有匹配的材料。" : "还没有材料，从上方添加一份吧。"),
    );
  records.forEach((r) => {
    const button = el("button", "");
    button.className = "material-card";
    button.dataset.resourceId = String(r.id);
    const title = el("span", r.title);
    title.className = "material-title";
    const meta = el(
      "span",
      `${r.knowledge_count} 个知识点 · ${r.status === "ready" ? "可练习" : "待提取 · 点击重试"}`,
    );
    meta.className = "material-meta";
    button.append(title, meta);
    button.onclick = () => {
      if (working || !confirmLeave()) return;
      busy(
        async () => {
          if (r.status !== "ready") await api(`/materials/${r.id}/extract`, {});
          await choose(r.id, r.title);
          if (r.status !== "ready") await refresh();
        },
        r.status === "ready" ? "正在读取学习记录…" : "正在提取知识点，请稍候…",
      );
    };
    $("materials").append(button);
  });
  updateMaterialSelection();
}
function updateMaterialSelection() {
  for (const button of $("materials").querySelectorAll(".material-card")) {
    const selected = button.dataset.resourceId === String(resourceId);
    button.classList.toggle("active", selected);
    button.setAttribute("aria-pressed", String(selected));
  }
}
async function showKnowledge() {
  const points = await api(`/materials/${resourceId}/knowledge`);
  $("knowledge").replaceChildren();
  const details = document.createElement("div");
  $("stats").replaceChildren(
    ...[
      [points.length, "知识点"],
      [points.filter((p) => p.practice_guidance).length, "待针对性复习"],
      [points.reduce((sum, p) => sum + p.attempts, 0), "累计作答"],
    ].map(([value, label]) => {
      const item = el("div", "");
      item.className = "stat";
      item.append(el("b", String(value)), el("span", label));
      return item;
    }),
  );
  points.forEach((p) => {
    const a = el("details", "");
    a.className = "knowledge-item";
    const title = el("summary", p.name);
    if (p.practice_guidance) title.append(el("span", "练习重点"));
    a.append(
      title,
      el("p", p.explanation),
      el("p", `Agent 引用：${p.evidence}`),
      el(
        "p",
        `练习 ${p.attempts} · 错误 ${p.errors} · 连对 ${p.streak} · 权重 ${p.weight}`,
      ),
    );
    if (p.practice_guidance) {
      a.append(
        el("p", `可能的误解：${p.practice_guidance.possible_misunderstanding}`),
        el("p", `下次检测：${p.practice_guidance.next_check}`),
      );
    }
    details.append(a);
  });
  $("knowledge").append(details);
  $("stats").hidden = false;
  $("knowledge-empty").hidden = true;
}
async function choose(id, title) {
  document.querySelector(".practice-grid").classList.remove("library-open");
  $("library-toggle").setAttribute("aria-expanded", "false");
  resourceId = id;
  quiz = null;
  localStorage.removeItem("learning-quiz");
  $("overview").hidden = false;
  $("empty").hidden = true;
  $("knowledge-panel").hidden = false;
  $("subtitle").textContent = "每轮少量练习，让反馈决定下一步。";
  updateMaterialSelection();
  $("heading").textContent = title;
  $("controls").hidden = false;
  $("quiz").hidden = true;
  $("report").replaceChildren();
  $("trace-box").hidden = true;
  $("stats").hidden = true;
  $("knowledge").replaceChildren();
  syncPracticeView();
  await showKnowledge();
}
function renderQuiz() {
  practiceView = quiz.status === "graded" ? "report" : "quiz";
  $("heading").title = $("heading").textContent;
  $("subtitle").textContent = quiz.status === "graded" ? "" : "本轮答案自动保存";
  $("overview").hidden = true;
  $("empty").hidden = true;
  $("knowledge-panel").hidden = false;
  $("draft-note").textContent = "答案自动保存在此浏览器";
  const draft = JSON.parse(localStorage.getItem(draftKey(quiz.id)) || "{}");
  questionIndex = Math.max(0, quiz.questions.findIndex(q => !draft[q.id]?.trim()));
  $("questions").replaceChildren();
  $("report").replaceChildren();
  $("trace-box").hidden = true;
  quiz.questions.forEach((q, index) => {
    const f = el("fieldset", "");
    f.append(
      el(
        "legend",
        `${index + 1}. ${q.kind === "choice" ? "选择题" : "填空题"}`,
      ),
      el("pre", q.prompt),
    );
    if (q.kind === "choice")
      q.options.forEach((option, i) => {
        const label = el("label", ""),
          input = document.createElement("input");
        input.type = "radio";
        input.name = q.id;
        input.value = "ABCD"[i];
        input.required = true;
        input.checked = (quiz.answers?.[q.id] ?? draft[q.id]) === input.value;
        input.disabled = quiz.status === "graded";
        label.className = "option";
        label.append(
          input,
          document.createTextNode(` ${"ABCD"[i]}. ${option}`),
        );
        f.append(label);
      });
    else {
      const label = el("label", "你的答案"),
        input = document.createElement("input");
      input.type = "text";
      input.name = q.id;
      input.maxLength = 2000;
      input.required = true;
      input.value = quiz.answers?.[q.id] ?? draft[q.id] ?? "";
      label.className = "answer-label";
      input.disabled = quiz.status === "graded";
      label.append(input);
      f.append(label);
    }
    $("questions").append(f);
  });
  updateProgress();
  if (quiz.status === "graded") renderReport();
  syncPracticeView();
}
function updateProgress() {
  if (!quiz) return;
  const count = quiz.status === "graded" ? Object.keys(quiz.answers || {}).length
    : [...new FormData($("quiz")).values()].filter(value => String(value).trim()).length;
  $("progress").textContent = `已答 ${count} / ${quiz.questions.length} 题`;
  $("answer-progress").max = quiz.questions.length;
  $("answer-progress").value = count;
  $("submit-quiz").disabled = working || count !== quiz.questions.length;
}
function showQuestion(index) {
  questionIndex = index;
  [...$("questions").children].forEach((question, i) => {
    question.hidden = i !== index;
  });
  $("question-position").textContent = `第 ${index + 1} / ${quiz.questions.length} 题`;
  $("previous-question").disabled = working || index === 0;
  $("next-question").disabled = working || index === quiz.questions.length - 1;
}
function syncPracticeView() {
  const graded = quiz?.status === "graded";
  $("practice-tabs").hidden = !quiz;
  $("quiz").hidden = !quiz || practiceView !== "quiz";
  $("report").hidden = !graded || practiceView !== "report";
  $("trace-box").hidden = !graded;
  $("controls").hidden = !resourceId || hasOpenQuiz();
  $("submit-bar").hidden = graded;
  $("quiz-tab").setAttribute("aria-pressed", String(practiceView === "quiz"));
  $("report-tab").setAttribute("aria-pressed", String(practiceView === "report"));
  $("report-tab").disabled = working || !graded;
  if (quiz) {
    $("question-navigation").hidden = quiz.questions.length < 2;
    showQuestion(questionIndex);
    updateProgress();
  }
}
$("previous-question").onclick = () => showQuestion(questionIndex - 1);
$("next-question").onclick = () => showQuestion(questionIndex + 1);
$("quiz-tab").onclick = () => {
  practiceView = "quiz";
  syncPracticeView();
};
$("report-tab").onclick = () => {
  practiceView = "report";
  syncPracticeView();
};
function renderReport(onlyWrong = false) {
  const report = $("report");
  report.replaceChildren();
  const hero = el("div", "");
  hero.className = "report-hero";
  hero.append(el("span", "本轮练习报告"));
  const score = el("div", `${quiz.correct_count} / ${quiz.questions.length}`);
  score.className = "score";
  score.append(el("small", "题正确"));
  hero.append(score, el("p", quiz.report.summary));
  report.append(hero);
  const filters = el("div", "");
  filters.className = "report-filter";
  [
    [false, "全部题目"],
    [true, `只看错题（${quiz.questions.length - quiz.correct_count}）`],
  ].forEach(([value, label]) => {
    const button = el("button", label);
    button.type = "button";
    button.setAttribute("aria-pressed", String(value === onlyWrong));
    button.onclick = () => renderReport(value);
    filters.append(button);
  });
  report.append(filters);
  const grades = quiz.report.grades.filter((g) => !onlyWrong || !g.correct);
  if (!grades.length) report.append(el("p", "本轮没有错题，继续保持。"));
  grades.forEach((g) => {
    const q = quiz.questions.find((q) => q.id === g.question_id),
      card = el("article", "");
    card.className = "review-card";
    const badge = el("span", g.correct ? "回答正确" : "需要复习");
    badge.className = "badge " + (g.correct ? "correct" : "wrong");
    card.append(badge, el("pre", q.prompt));
    if (q.kind === "choice") {
      const options = el("div", "");
      q.options.forEach((option, i) =>
        options.append(el("p", `${"ABCD"[i]}. ${option}`)),
      );
      card.append(options);
    }
    const compare = el("div", "");
    compare.className = "answer-compare";
    [
      ["你的答案", quiz.answers[q.id]],
      ["参考答案", q.answer],
    ].forEach(([label, value]) => {
      const box = el("div", "");
      box.className = "answer-box";
      box.append(el("span", label), document.createTextNode(value));
      compare.append(box);
    });
    card.append(compare, el("p", g.feedback));
    if (g.guidance) {
      const note = el("div", "");
      note.className = "guidance";
      note.append(
        el("strong", "从错误中找到的线索"),
        el("p", g.guidance.possible_misunderstanding),
        el("p", `下次检测：${g.guidance.next_check}`),
      );
      card.append(note);
    }
    if (q.adaptation) {
      const d = el("details", "");
      d.append(el("summary", "这道题为什么这样出？"), el("p", q.adaptation));
      card.append(d);
    }
    report.append(card);
  });
  const next = el("div", "");
  next.className = "next-step";
  next.append(el("h3", "下一步怎么练"), el("p", quiz.report.advice));
  const button = el("button", "继续练习");
  button.className = "ui-btn";
  button.type = "button";
  button.onclick = () => $("generate").click();
  next.append(button);
  report.append(next);
  $("trace-box").hidden = false;
  $("trace").textContent = JSON.stringify(quiz.trace, null, 2);
}
$("search").oninput = renderMaterials;
$("quiz").addEventListener("input", () => {
  if (hasOpenQuiz()) {
    localStorage.setItem(
      draftKey(quiz.id),
      JSON.stringify(Object.fromEntries(new FormData($("quiz")))),
    );
    $("draft-note").textContent = "草稿已自动保存";
    updateProgress();
  }
});

$("upload").onclick = () =>
  busy(async () => {
    if (!confirmLeave()) return;
    const file = $("file").files[0];
    if (!file) throw Error("请先选择文件");
    if (file.size > 20 * 1024 * 1024)
      throw Error("文件不能超过 20 MB，请拆分后上传。");
    const r = await api(
      "/materials?filename=" + encodeURIComponent(file.name),
      file,
      true,
    );
    await refresh();
    await api(`/materials/${r.id}/extract`, {});
    await choose(r.id, r.title);
    $("upload-panel").open = false;
    await refresh();
  }, "正在上传并提取知识点，可能需要几十秒…");
$("generate").onclick = () =>
  busy(async () => {
    if (!confirmLeave()) return;
    quiz = await api("/quizzes", {
      resource_id: resourceId,
      count: Number($("count").value),
    });
    localStorage.setItem("learning-quiz", quiz.id);
    renderQuiz();
    $("quiz").scrollIntoView({ block: "start" });
  }, "正在生成本轮题目，请稍候…");
$("quiz").onsubmit = (e) => {
  e.preventDefault();
  if (!hasOpenQuiz()) return;
  const answers = Object.fromEntries(new FormData(e.target));
  busy(async () => {
    quiz = await api(`/quizzes/${quiz.id}/submit`, { answers });
    localStorage.removeItem(draftKey(quiz.id));
    renderQuiz();
    await showKnowledge();
    $("report").scrollIntoView({ block: "start" });
  }, "正在批改答卷并生成报告，请稍候…");
};
await busy(async () => {
  await refresh();
  const saved = localStorage.getItem("learning-quiz");
  if (saved) {
    quiz = await api("/quizzes/" + encodeURIComponent(saved));
    resourceId = quiz.resource_id;
    $("heading").textContent =
      materials.find((r) => r.id === resourceId)?.title || "上次练习";
    $("subtitle").textContent =
      quiz.status === "graded"
        ? "上次报告已恢复，可以回看反馈或继续练习。"
        : "已恢复上次练习，答案草稿会自动保留。";
    renderMaterials();
    $("controls").hidden = false;
    renderQuiz();
    await showKnowledge();
  }
});

$("library-toggle").onclick = () => {
  const open = document.querySelector(".practice-grid").classList.toggle("library-open");
  $("library-toggle").setAttribute("aria-expanded", String(open));
};
