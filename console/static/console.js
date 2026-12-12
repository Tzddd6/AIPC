const $ = (selector) => document.querySelector(selector);
const draft = $("#draft");
const viewer = $("#viewer");
const grantButton = $("#grant-button");
const levelPicker = $("#autonomy");
const durationLabels = {60: "1 分钟", 900: "15 分钟", 3600: "1 小时", 86400: "24 小时"};
const reportReasons = {spam: "重复刷屏", misleading: "误导信息", harassment: "骚扰攻击"};
const reviewLabels = {
  pending: "待审核", dismissed: "举报已驳回", hidden: "已隐藏，可申诉", appealed: "申诉待复核",
  restored: "已恢复", removed: "已撤下",
};
const levelLabels = {L0: "L0 · 只读", L1: "L1 · 可写草稿", L2: "L2 · 逐条审批"};
const grantLabels = {active: "已授权", paused: "已暂停", revoked: "已撤销", expired: "已到期", policy_changed: "需要重新授权"};
const draftButtons = [...document.querySelectorAll("[data-action]")];
const targetLabels = {public: "公开", self_only: "仅自己可见", comments_disabled: "关闭评论", selected_comments: "精选评论"};
const channelLabels = {
  thread: "原讨论页", search: "搜索", recommendation: "推荐流", hot_list: "热榜",
  notification: "通知", direct_message: "私信", cross_community: "跨社区",
};
const dateFormat = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
});

let state;
let channel;
let busy = false;
let previewSequence = 0;
let noticeTimer;
let selection = {};
let lastPublication;
let draftId = "";
let commentPage;
let pageNumber = 0;
let commentsById = new Map();
let auditEvents;
let auditFilter;

function selectedDraft() {
  return state?.drafts?.find((item) => item.id === draftId);
}

function savedDraft() {
  const approval = state?.approval;
  return selectedDraft() || {
    body: state?.draft ?? "", parent_id: state?.draft_parent_id ?? approval?.parent_id ?? null, approval,
  };
}

function hasUnsavedDraft(saved = savedDraft()) {
  return Boolean(state && (saved.body.replace(/\r\n?/g, "\n") !== draft.value
    || saved.parent_id !== ($("#reply-parent").value || null)));
}

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(svg.namespaceURI, "use");
  use.setAttribute("href", "#i-" + name);
  svg.append(use);
  svg.setAttribute("aria-hidden", "true");
  return svg;
}

function date(seconds) {
  return dateFormat.format(new Date(seconds * 1000));
}

function timestamp(seconds) {
  const el = node("time", "", date(seconds));
  el.dateTime = new Date(seconds * 1000).toISOString();
  return el;
}

function query(path, extra = {}) {
  const params = new URLSearchParams({...selection, ...extra});
  return path + "?" + params;
}

function notice(text, error = false) {
  const el = $("#notification");
  el.textContent = text;
  el.className = error ? "notification error" : "notification";
  el.hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => { el.hidden = true; }, 5100);
}

async function request(path, body) {
  const options = body ? {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body),
  } : {};
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) throw Object.assign(new Error(result.error), {details: result});
  return result;
}

function renderControls() {
  const active = state?.grant.status === "active" && state.grant.policy_version === state.policy_version;
  const saved = savedDraft();
  const {approval} = saved;
  const unsaved = hasUnsavedDraft(saved);
  const currentApproval = active && approval && !unsaved && saved.body === draft.value && approval.parent_id === saved.parent_id;
  const bodyReady = Boolean(draft.value.trim());
  const readOnly = state?.autonomy_level === "L0";
  const canApprove = !readOnly && state?.autonomy_level !== "L1";
  levelPicker.disabled = busy || !active;
  $("#edit-policy").disabled = busy || !state;
  $("#show-identity").disabled = busy || !state;
  draft.disabled = !state || busy || readOnly;
  viewer.disabled = !state || busy;
  grantButton.disabled = !state || busy;
  $("#shorten").disabled = busy || !active;
  for (const id of ["platform-picker", "account-picker", "reply-parent", "recipient", "admission-switch", "ai-reply-switch",
    "draft-picker", "platform-admission", "target-state", "work-filter", "selected-comments-approval", "read-comments"]) {
    $("#" + id).disabled = !state || busy;
  }
  $("#reply-parent").disabled = draft.disabled;
  for (const reply of document.querySelectorAll("#comment-list button")) reply.disabled = draft.disabled;
  $("#new-draft").disabled = draft.disabled || !bodyReady;
  $("#cancel-draft").disabled = !saved.id || busy || readOnly;
  $("#next-comments").disabled = busy || !commentPage?.next_cursor;
  $("#issue-token").disabled = busy || !active;
  $("#read-data").disabled = busy || !active;
  $("#pause-grant").disabled = busy || !state || !["active", "paused"].includes(state.grant.status);
  $("#retry-publish").hidden = !lastPublication;
  $("#retry-publish").disabled = busy || !active || !canApprove;
  $("#refresh").disabled = busy;
  for (const button of draftButtons) {
    const action = button.dataset.action;
    button.disabled = draft.disabled || !bodyReady
      || (action !== "save_draft" && (!canApprove || !active || !state.target))
      || (action === "approve" && saved.id && unsaved)
      || (action === "publish" && (!currentApproval || !state.connector_connected));
  }
  for (const button of document.querySelectorAll("#moderation-posts button, #post-list button, #delivery-list button, .report-link")) button.disabled = busy;
  $("#draft-length").textContent = draft.value.length + " / 500";
  const status = $("#approval-status");
  status.textContent = !canApprove ? levelLabels[state.autonomy_level] : currentApproval ? "已批准" : bodyReady ? "待审批" : "无草稿";
  status.className = currentApproval ? "pill good" : "pill neutral";
  const note = $("#approval-note");
  const guidance = unsaved ? "有未保存的修改。" : !canApprove ? "需要 L2 权限才能审批和发布。" : currentApproval
    ? "审批有效至 " + date(approval.expires_at) : "批准后才可发布。编辑正文需要重新审批。";
  if (note.textContent !== guidance) note.textContent = guidance;
  note.classList.toggle("unsaved", unsaved);
  const binding = $("#binding-status");
  binding.hidden = !currentApproval;
  binding.textContent = currentApproval
    ? "SHA-256 " + approval.content_sha256 + " · 目标 " + approval.target_version
    : "";
}

function renderQuotas() {
  const list = $("#quota-list");
  list.replaceChildren();
  for (const quota of state.quotas) {
    const full = quota.used >= quota.max_posts;
    const row = node("div", "quota-row");
    const heading = node("div", "quota-title");
    heading.append(node("strong", "", quota.label), node("span", full ? "full" : "", quota.used + " / " + quota.max_posts));
    const meter = node("progress", full ? "quota-progress full" : "quota-progress");
    meter.max = quota.max_posts;
    meter.value = quota.used;
    meter.setAttribute("aria-label", quota.label);
    row.append(heading, meter);
    if (quota.retry_at) row.append(node("small", "", "本窗口下次释放 " + date(quota.retry_at)));
    list.append(row);
  }
}

function reviewButton(post, action, label) {
  const button = node("button", "button quiet", label);
  button.type = "button";
  button.addEventListener("click", () => {
    const command = {action, post_id: post.id};
    if (action === "uphold_report") {
      confirmAction("维持处理并撤下？", "将清除回复正文，保留 AI 标记和审计记录。", () => void change(command), "确认撤下");
    } else {
      void change(command);
    }
  });
  return button;
}

function renderPosts() {
  const list = $("#post-list");
  const moderation = $("#moderation-posts");
  list.replaceChildren();
  moderation.replaceChildren();
  for (const post of state.posts) {
    const report = state.reports?.[post.id];
    const author = state.accounts.find((account) => account.id === post.account_id)?.name || post.account_id;
    const row = node("li");
    const detail = node("div", "post-detail");
    detail.append(
      node("strong", "", post.body ?? "已撤下的 AI 回复"),
      node("small", "", (post.removed_at ? "已撤下" : "已保留") + " · " + date(post.removed_at ?? post.created_at)),
    );
    if (report) detail.append(node("small", "", author + " · " + reviewLabels[report.status]));
    row.append(detail);
    if (report?.status === "hidden" && post.account_id === state.account.id) {
      row.append(reviewButton(post, "appeal", "申请复核"));
    }
    list.append(row);
    if (!post.removed_at) {
      const moderate = node("li");
      const button = node("button", "button danger-outline", "撤下");
      button.type = "button";
      button.dataset.post = post.id;
      button.setAttribute("aria-label", "撤下 " + post.id);
      const info = node("div", "post-detail");
      info.append(node("strong", "", author + " · " + post.body));
      if (report) info.append(node("small", "", reportReasons[report.reason] + " · " + reviewLabels[report.status]));
      const actions = node("div", "review-actions");
      if (report?.status === "pending") {
        actions.append(reviewButton(post, "dismiss_report", "驳回"), reviewButton(post, "hide_reported", "暂时隐藏"));
      } else if (report?.status === "appealed") {
        actions.append(reviewButton(post, "restore_post", "恢复展示"), reviewButton(post, "uphold_report", "维持撤下"));
      } else {
        actions.append(button);
      }
      moderate.append(info, actions);
      moderation.append(moderate);
    }
  }
}

function renderEvents() {
  const list = $("#event-list");
  list.replaceChildren();
  const events = auditEvents ?? state.events;
  if (!events.length) list.append(node("li", "muted", "暂无匹配记录"));
  for (const event of events) {
    const row = node("li", event.action === "denied" ? "event-denied" : "");
    const label = node("span", "", event.label);
    if (event.operation_id) label.append(node("small", "event-link", "操作 " + event.operation_id));
    if (event.delivery_id) label.append(node("small", "event-link", "交付 " + event.delivery_id));
    row.append(icon(event.action === "authorize" || event.action === "revoke" ? "lock" : "log"),
      label, timestamp(event.at));
    list.append(row);
  }
}

function renderChannels() {
  const options = state.governance.delivery.preview_channels;
  if (!options.includes(channel)) channel = options[0];
  $("#channels").replaceChildren(...options.map((value) => {
    const button = node("button", value === channel ? "channel active" : "channel", channelLabels[value]);
    button.type = "button";
    button.dataset.channel = value;
    button.setAttribute("aria-pressed", String(value === channel));
    return button;
  }));
}

function fillOptions(select, options, selected) {
  select.replaceChildren(...options.map(([value, title]) => {
    const option = node("option", "", title);
    option.value = value;
    return option;
  }));
  if (options.some(([value]) => value === selected)) select.value = selected;
}

function renderDraftSelection(useStoredDraft) {
  const saved = savedDraft();
  if (!saved.id) draftId = "";
  fillOptions($("#draft-picker"), [["", "当前草稿"], ...(state.drafts || []).map((item) =>
    [item.id, (item.approval ? "已批准 · " : "待审批 · ") + item.body.slice(0, 22)])], draftId);
  if (useStoredDraft) draft.value = saved.body;
  const parent = $("#reply-parent");
  const selected = useStoredDraft ? saved.parent_id || "" : parent.value;
  const options = new Map([["", "回复原始讨论"]]);
  const hidden = state.admission_policy?.hide_pending ? ["hidden", "appealed", "pending"] : ["hidden", "appealed"];
  for (const post of state.posts.filter((item) => item.removed_at === null
    && !hidden.includes(state.reports?.[item.id]?.status))) {
    options.set(post.id, "回复 AI · " + (post.body || "").slice(0, 35));
  }
  for (const comment of commentsById.values()) {
    options.set(comment.comment_id, "回复" + (comment.author_type === "ai" ? " AI · " : "观众 · ") + comment.summary);
  }
  if (selected && !options.has(selected)) options.set(selected, "回复 " + selected);
  fillOptions(parent, [...options], selected);
}

function renderComments() {
  const list = $("#comment-list");
  list.replaceChildren();
  const status = $("#comments-status");
  status.textContent = commentPage ? `第 ${pageNumber} 页 · ${commentPage.comments.length} 条` : "";
  for (const comment of commentPage?.comments || []) {
    const item = node("li");
    const detail = node("div", "post-detail");
    detail.append(node("strong", "", comment.summary), node("small", "", (comment.author_type === "ai" ? "AI 账号" : "观众")
      + (comment.parent_id ? " · 楼中楼回复 " + comment.parent_id : " · 主评论")));
    const reply = node("button", "button quiet", "回复");
    reply.type = "button";
    reply.addEventListener("click", () => {
      $("#reply-parent").value = comment.comment_id;
      draft.focus();
      renderControls();
    });
    item.append(detail, reply);
    list.append(item);
  }
}

function renderData() {
  const recipients = state.data_uses.map((rule) => [rule.recipient, rule.recipient]);
  const select = $("#recipient");
  fillOptions(select, [...recipients, ["unlisted-recipient", "未获准接收方"]], select.value);
  showDataRule();
  const list = $("#delivery-list");
  list.replaceChildren();
  if (!state.deliveries.length) list.append(node("li", "muted", "暂无交付记录"));
  for (const delivery of state.deliveries) {
    const row = node("li");
    const details = node("div", "post-detail");
    details.append(node("strong", "", delivery.recipient + " · " + delivery.data_category),
      node("small", "", delivery.purpose + " · 保留 " + delivery.retention_seconds + " 秒"),
      node("span", "event-link", delivery.id));
    row.append(details);
    if (delivery.deletion_receipt) {
      row.append(node("span", "pill good", "收到删除回执"));
    } else if (delivery.deletion_requested_at !== null) {
      const button = node("button", "button secondary", "记录删除回执");
      button.dataset.delivery = delivery.id;
      button.dataset.recipient = delivery.recipient;
      details.append(node("small", "awaiting", "已请求删除 · " + ({
        grant_revoked: "许可撤销", grant_expired: "许可到期", retention_expired: "保留到期",
      }[delivery.deletion_reason] || "触发删除")));
      row.append(button);
    } else {
      row.append(node("span", "pill neutral", "保留中"));
    }
    list.append(row);
  }
}

function showDataRule() {
  const rule = state?.data_uses.find((item) => item.recipient === $("#recipient").value);
  $("#data-rule").textContent = rule
    ? rule.data_category + " · " + rule.purpose + " · 保留 " + rule.retention_seconds + " 秒"
    : "接收方不在许可名单中，读取请求将被拒绝。";
}

function renderState(useStoredDraft) {
  const connected = $("#connection");
  connected.className = state.connector_connected ? "pill good" : "pill closed";
  connected.replaceChildren(icon("plug"), document.createTextNode(state.connector_connected ? "MCP 已连接" : "MCP 未连接"));
  const stale = state.grant.policy_version !== state.policy_version;
  const active = state.grant.status === "active" && !stale;
  const receipt = $("#grant-status");
  receipt.className = active ? "pill good" : "pill closed";
  receipt.textContent = stale ? "需要重新授权" : grantLabels[state.grant.status];
  $("#level-control").hidden = !state.autonomy_level;
  levelPicker.value = state.autonomy_level || "";
  $("#edit-policy").hidden = !state.admission_policy || !state.policy_limits;
  for (const option of levelPicker.options) option.disabled = option.value > (state.admission_policy?.max_level || "L2");
  $("#show-identity").textContent = "查看身份卡与权限 →";
  const revocable = !stale && ["active", "paused"].includes(state.grant.status);
  grantButton.textContent = revocable ? "撤销授权" : "重新授权";
  grantButton.className = "button " + (revocable ? "danger-outline" : "primary");
  $("#pause-grant").textContent = state.grant.status === "paused" ? "恢复授权" : "暂停授权";
  $("#account-name").textContent = state.account.name;
  $("#account-id").textContent = "@" + state.account.id;
  $("#controller").textContent = state.account.controller;
  $("#controller-avatar").textContent = Array.from(state.account.controller)[0];
  $("#controller-avatar").setAttribute("aria-label", state.account.controller);
  $(".identity .account-avatar").classList.toggle("alternate", state.account.id !== state.accounts[0].id);
  $("#policy-version").textContent = "策略 " + state.policy_version.replace(/^policy-(.{8}).+$/, "$1");
  $("#policy-version").title = state.policy_version;
  $("#skill-check").textContent = state.skill_verified ? "Skill SHA-256 已验证" : "Skill 校验未完成";
  fillOptions($("#platform-picker"), state.platforms.map((platform) => [platform.id, platform.name]), state.platform.id);
  fillOptions($("#account-picker"), state.accounts.map((account) => [account.id, account.name]), state.account.id);
  const token = state.token;
  $("#token-status").textContent = token
    ? token.fingerprint + " · " + (token.expires_at * 1000 <= Date.now() ? "已到期" : "有效至 " + date(token.expires_at))
    : "未签发";
  document.title = "AIPC · " + state.platform.name;
  const grantId = state.grant.id;
  $("#grant-id").textContent = grantId.length > 24 ? grantId.slice(0, 15) + "…" + grantId.slice(-6) : grantId;
  $("#grant-id").title = grantId;
  $("#grant-expiry").textContent = date(state.grant.expires_at);
  $("#shorten").hidden = !active || !state.grant_durations?.some((seconds) => seconds < state.grant.expires_at - Date.now() / 1000);
  $("#target-title").textContent = state.target?.title ?? (active ? "样例内容暂不可用" : "已停止读取样例内容");
  $("#target-meta").textContent = (state.target?.id ?? state.target_id) + (state.target_state ? " · " + targetLabels[state.target_state] : "");
  const capabilities = state.capabilities || [];
  for (const [selector, capability] of [["#draft-tools", "reply_drafts"], ["#comments-panel", "comment_pages"],
    ["#work-filter-row", "work_ai_labels"], ["#target-state-row", "work_ai_labels"],
    ["#platform-admission-row", "admission_levels"], ["#audit-filter", "linked_audit"]]) {
    $(selector).hidden = !capabilities.includes(capability);
  }
  $("#selected-comments-row").hidden = !capabilities.includes("work_ai_labels") || state.target_state !== "selected_comments";
  $("#selected-comments-approval").checked = state.community.selected_comments_approved === true;
  $("#target-state").value = state.target_state || "public";
  $("#platform-admission").checked = state.platform_enabled !== false;
  $("#work-filter").checked = state.viewer.hide_ai_generated_works === true;
  $("#admission-levels").textContent = capabilities.includes("admission_levels")
    ? `平台 ${state.platform_enabled ? "开放" : "熔断"} · 账号 ${receipt.textContent} · 稿件 ${state.community.enabled ? targetLabels[state.target_state] : "熔断"}` : "";
  renderDraftSelection(useStoredDraft);
  renderComments();
  viewer.value = state.viewer.preference === "hide_this_ai" && state.viewer.blocked_account !== state.account.id
    ? "show" : state.viewer.preference;
  $("#admission-switch").checked = state.community.enabled;
  $("#ai-reply-switch").checked = state.community.allow_ai_to_ai_reply;
  $("#admission-status").textContent = state.community.enabled ? "准入已开放" : "已熔断";
  $("#admission-status").className = state.community.enabled ? "pill good" : "pill closed";
  $("#shared-quota").textContent = state.quotas.filter((row) => row.scope === "target_all_ai")
    .map((row) => row.label + " · " + row.used + " / " + row.max_posts).join(" ｜ ");
  renderChannels();
  renderQuotas();
  renderPosts();
  renderEvents();
  renderData();
  renderControls();
}

const identityCard = $("#identity-card");
let identitySequence = 0;
identityCard.addEventListener("close", () => { ++identitySequence; });

async function showIdentity(account) {
  const sequence = ++identitySequence;
  const fields = $("#identity-fields");
  const summary = $("#identity-summary");
  fields.replaceChildren();
  $("#identity-name").textContent = "AI 身份卡";
  $("#identity-handle").textContent = "";
  summary.textContent = "正在读取账号声明…";
  identityCard.showModal();
  try {
    const card = await request(query("/api/identity", {account}));
    if (sequence !== identitySequence) return;
    $("#identity-name").textContent = card.name;
    $("#identity-card .account-avatar").classList.toggle("alternate", card.account_id !== state.accounts[0].id);
    $("#identity-handle").textContent = card.platform + " · @" + card.account_id + " · 本地模拟";
    const status = grantLabels[card.status] || "状态未知";
    summary.textContent = status + " · " + (levelLabels[card.level] || "权限等级未声明")
      + (card.target_admitted ? "" : " · 当前目标不可用");
    const rows = [
      ["身份核验", {verified_demo: "本地模拟声明签名有效", invalid: "签名校验失败"}[card.verification] || "未核验"],
      ["许可到期", date(card.expires_at)],
      ["管理方", card.controller],
      ["模型提供方", card.model_provider || "未声明"],
      ["授权资源", card.resources.join("、")],
      ["发布上限", card.limits.map((item) => item.label + " · " + item.max_posts + " 条").join("\n")],
      ["数据使用", card.data_uses.map((rule) => {
        const data = rule.data_category === "public_thread_text" ? "公开讨论文本" : rule.data_category;
        const purpose = rule.purpose === "task_execution" ? "执行任务" : rule.purpose;
        return rule.recipient + " · " + data + " · " + purpose + " · 保留 " + rule.retention_seconds + " 秒";
      }).join("\n")],
    ];
    for (const [label, value] of rows) {
      const row = node("div");
      row.append(node("dt", "", label), node("dd", "", value || "无"));
      fields.append(row);
    }
  } catch {
    if (sequence === identitySequence) summary.textContent = "身份信息暂不可用，请关闭后重试。";
  }
}

$("#show-identity").addEventListener("click", () => void showIdentity(selection.account));

function previewMessage(message) {
  const row = node("p", "preview-message");
  row.append(icon("eye"), node("span", "", message));
  $("#preview").replaceChildren(row);
}

async function refreshPreview() {
  const sequence = ++previewSequence;
  previewMessage("正在检查分发与屏蔽规则");
  try {
    const result = await request(query("/api/preview", {channel}));
    if (sequence !== previewSequence) return;
    const work = result.work && node("p", "preview-work", result.work.title
      + (result.work.contains_ai_generated_content ? " · 含有 AI 生成内容" : "")
      + (result.work.author_type === "ai" ? " · AI 账号" : ""));
    if (!result.visible) {
      const messages = {
        viewer_filtered_ai: "已按观众偏好隐藏 AI 账号的回复。",
        viewer_filtered_ai_work: "已按观众偏好隐藏含 AI 标签的作品。",
        target_self_only: "这份稿件仅自己可见。",
        target_comments_disabled: "这份稿件已关闭评论。",
        target_selected_comments: "这份稿件处于精选评论模式。",
        channel_disabled: "试点尚未向此渠道分发 AI 回复。",
        content_not_published: "当前没有可展示的回复。",
      };
      previewMessage(messages[result.reason] || "当前内容不可见。");
      if (work) $("#preview").prepend(work);
      return;
    }
    const replies = result.posts.map((post) => {
      const article = node("article", "reply");
      const head = node("div", "reply-head");
      const author = node("button", "identity-link", post.author_name);
      author.type = "button";
      author.setAttribute("aria-label", "查看身份卡 · " + post.author_name);
      author.addEventListener("click", () => void showIdentity(post.account_id));
      const portrait = node("span", "account-avatar");
      portrait.classList.toggle("alternate", post.account_id !== state.accounts[0].id);
      portrait.append(icon("landscape"));
      head.append(portrait, author, node("span", "ai-tag", "AI 账号"));
      if (state.reports) {
        const report = state.reports[post.id];
        if (report) {
          head.append(node("small", "muted", reviewLabels[report.status]));
        } else {
          const flag = node("button", "identity-link report-link", "举报");
          flag.type = "button";
          flag.addEventListener("click", () => {
            $("#report-author").textContent = post.author_name + " · " + post.body.slice(0, 60);
            openChoice("#report-dialog", () => void change({
              action: "report", post_id: post.id, reason: $("#report-reason").value,
            }));
          });
          head.append(flag);
        }
      }
      article.append(head, node("p", "", post.body), timestamp(post.created_at));
      return article;
    });
    $("#preview").replaceChildren(...(work ? [work, ...replies] : replies));
  } catch {
    if (sequence === previewSequence) previewMessage("本地连接器暂不可用，无法预览。");
  }
}

async function load(useStoredDraft = false) {
  const next = await request(query("/api/state"));
  if (state && (state.target?.version !== next.target?.version || state.target_state !== next.target_state
      || state.policy_version !== next.policy_version)) {
    commentPage = undefined;
    pageNumber = 0;
    commentsById.clear();
  }
  state = next;
  selection = {platform: state.platform.id, account: state.account.id};
  if (auditFilter) auditEvents = (await request(query("/api/audit", auditFilter))).events;
  renderState(useStoredDraft);
  await refreshPreview();
}

function messageFor(error) {
  if (error.message === "rate_limited") {
    const quota = state?.quotas.find((item) => item.id === error.details.limit_id);
    return error.details.retry_at
      ? "已达到" + (quota?.label || "读取") + "额度。可在 " + date(error.details.retry_at) + " 重试。"
      : "已达到发帖额度，请查看滚动窗口。";
  }
  const reason = {
    grant_changed: "授权已变化，请刷新后重新选择权限。",
    cannot_extend: "新的期限必须早于当前到期时间。",
    invalid_duration: "请选择有效的授权时长。",
    invalid_policy: "请核对平台允许的审批时长和分发渠道。",
    platform_policy_limit: "超过平台准入政策上限，请刷新后重试。",
    already_reported: "这条回复已有举报记录。",
    review_changed: "审核状态已变化，请按最新状态操作。",
    author_only: "请切换至这条回复的作者账号申请复核。",
    read_only: "只读权限下无法修改草稿。",
    approval_disabled: "需要 L2 权限才能审批和发布。",
    data_use_denied: "接收方或用途未获授权，未交付数据。",
    community_closed: "版主已停止本讨论串的 AI 准入。",
    grant_not_active: "当前授权无效，请重新授权。",
    platform_stopped: "平台级熔断已停止 AI 读取和发布。",
    account_paused: "这个 AI 账号已暂停。",
    target_self_only: "稿件仅自己可见，读取和发布已拦截。",
    target_comments_disabled: "UP 主已关闭评论，读取和发布已拦截。",
    target_selected_comments: "精选评论模式需要特批，读取和发布已拦截。",
    draft_changed: "草稿已被修改，请刷新并重新核对。",
    target_changed: "目标版本已变化，请重新批准当前草稿。",
  }[error.details?.reason];
  if (reason) return reason;
  return {
    grant_not_active: "当前授权无效，请重新授权。",
    approval_required: "正文、目标或审批状态已变化，请重新批准。",
    target_changed: "目标版本已变化，请重新批准当前草稿。",
    invalid_draft: "请输入 1 至 500 字的回复草稿。",
    post_unavailable: "回复已撤下或不可用。",
    connector_unavailable: "本地 MCP 未连接，请刷新后重试。",
    authorization_unavailable: "本地连接器暂不可用。",
    admission_denied: "当前授权或社区规则拒绝此操作。",
    invalid_token: "模拟令牌已失效，请重新签发。",
    ai_reply_denied: "当前规则禁止 AI 回复其他 AI。",
    policy_changed: "策略版本变化，需要重新授权。",
  }[error.message] || "本地操作未完成，请刷新状态后重试。";
}

async function change(command) {
  if (busy) return;
  busy = true;
  renderControls();
  if (["remove", "report", "hide_reported", "uphold_report", "restore_post", "set_platform_policy"].includes(command.action)) {
    commentPage = undefined;
    commentsById.clear();
    pageNumber = 0;
  }
  if (["set_viewer", "remove", "report", "hide_reported", "uphold_report", "restore_post", "set_platform_policy"].includes(command.action)) {
    ++previewSequence;
    previewMessage("正在更新可见内容");
  }
  try {
    const result = await request("/api/action", {...command, platform: selection.platform, account_id: selection.account});
    const useStoredDraft = ["save_draft", "create_draft", "edit_draft", "cancel_draft", "approve", "publish"].includes(command.action);
    if (command.action === "create_draft") draftId = result.draft_id;
    if (["cancel_draft", "publish"].includes(command.action) && command.draft_id === draftId) draftId = "";
    if (command.action === "publish") lastPublication = command;
    await load(useStoredDraft);
    notice({
      set_platform_policy: result.changed ? "政策已生效，本平台账号需要重新授权" : "政策未变化，现有授权保留",
      set_autonomy: "自主权限已更新，旧令牌和审批已失效",
      shorten_grant: "授权已缩短，旧令牌和审批已失效",
      report: "举报已提交，等待版主审核", dismiss_report: "举报已驳回",
      hide_reported: "回复已隐藏，作者可在内容保留面板申请复核",
      appeal: "申诉已提交", restore_post: "已恢复展示，仍按观众偏好分发", uphold_report: "回复已撤下",
      authorize: "已签发新的模拟授权", revoke: "授权已撤销，历史内容仍可查看",
      approve: "草稿已批准", save_draft: "草稿已保存",
      create_draft: "新草稿已保存", edit_draft: "草稿已更新", cancel_draft: "草稿已取消",
      publish: "AI 回复已在本地发布", remove: "回复已撤下，操作记录保留",
      set_viewer: "观众偏好已更新",
      set_work_filter: "作品级屏蔽已更新", set_target_state: "稿件状态已更新",
      set_platform_admission: "平台准入已更新", set_selected_comments_approval: "精选评论特批已更新",
      pause: "授权已暂停", resume: "授权已恢复", issue_token: "已签发短期模拟令牌",
      set_admission: "版主准入规则已更新", set_ai_reply: "AI 回复规则已更新",
      read: "模拟数据已交付", record_deletion: "已记录模拟删除回执",
    }[command.action]);
    if (result.replayed) notice("幂等重试返回同一回复，额度未重复扣减");
  } catch (error) {
    await load().catch(() => {});
    notice(messageFor(error), true);
  } finally {
    busy = false;
    renderControls();
  }
}

async function loadComments(cursor) {
  if (busy) return;
  busy = true;
  renderControls();
  const version = state.target?.version;
  try {
    const page = await request("/api/action", {action: "list_comments", cursor, recipient: $("#recipient").value,
      platform: selection.platform, account_id: selection.account});
    await load();
    if (version !== state.target?.version) return;
    if (!cursor) commentsById.clear();
    for (const item of page.comments) commentsById.set(item.comment_id, {...item, deliveryId: page.delivery.id});
    commentPage = page;
    pageNumber = cursor ? pageNumber + 1 : 1;
    renderComments();
    renderDraftSelection(false);
  } catch (error) {
    await load().catch(() => {});
    $("#comments-status").textContent = messageFor(error);
    notice(messageFor(error), true);
  } finally {
    busy = false;
    renderControls();
  }
}

function openChoice(selector, onConfirm, cancelFocus) {
  const dialog = $(selector);
  dialog.returnValue = "cancel";
  dialog.addEventListener("close", () => {
    if (dialog.returnValue === "confirm") onConfirm();
    else cancelFocus?.focus();
  }, {once: true});
  dialog.showModal();
}

function confirmAction(title, message, onConfirm, buttonText, {cancelText = "取消", cancelFocus} = {}) {
  $("#confirm-title").textContent = title;
  $("#confirm-message").textContent = message;
  $("#confirm-cancel").textContent = cancelText;
  $("#confirm-action").textContent = buttonText;
  openChoice("#confirm", onConfirm, cancelFocus);
}

$("#edit-policy").addEventListener("click", () => {
  const {admission_policy: policy, policy_limits: limits, policy_version: previous_version} = state;
  $("#policy-scope").textContent = state.platform.name + " · 仅影响本平台模拟账号";
  fillOptions($("#policy-level"), Object.entries(levelLabels), policy.max_level);
  fillOptions($("#policy-duration"), Object.entries(durationLabels), String(policy.max_grant_seconds));
  const approval = $("#policy-approval");
  approval.max = limits.approval_seconds;
  approval.value = policy.approval_seconds;
  $("#policy-pending").checked = policy.hide_pending;
  const channels = $("#policy-channels");
  channels.replaceChildren(...limits.channels.map((channel) => {
    const label = node("label");
    const box = node("input");
    box.type = "checkbox";
    box.value = channel;
    box.checked = policy.channels.includes(channel);
    label.append(box, " " + (channelLabels[channel] || channel));
    return label;
  }));
  openChoice("#policy-dialog", () => void change({
    action: "set_platform_policy", previous_version,
    policy: {
      max_level: $("#policy-level").value, max_grant_seconds: Number($("#policy-duration").value),
      approval_seconds: approval.valueAsNumber, hide_pending: $("#policy-pending").checked,
      channels: [...channels.querySelectorAll("input:checked")].map((box) => box.value),
    },
  }));
});

function confirmDraftSwitch(picker, currentValue, switchTo) {
  const nextValue = picker.value;
  if (!hasUnsavedDraft()) {
    switchTo(nextValue);
    return;
  }
  picker.value = currentValue;
  confirmAction("放弃未保存的修改？", "切换后将丢弃当前草稿中未保存的正文和回复对象修改。",
    () => switchTo(nextValue), "放弃修改", {cancelText: "继续编辑", cancelFocus: picker});
}

levelPicker.addEventListener("change", () => {
  const level = levelPicker.value;
  const previous = state.autonomy_level;
  levelPicker.value = previous;
  if (level === previous) return;
  const command = {action: "set_autonomy", level, previous_level: previous, grant_id: state.grant.id};
  confirmAction("更改自主权限？", state.account.name + " 将改为「" + levelLabels[level]
    + "」。现有令牌和审批将失效，草稿仍会保留。", () => void change(command), "确认更改");
});

function chooseDuration(shorten) {
  const grantId = state.grant.id;
  const previous_version = state.policy_version;
  const remaining = state.grant.expires_at - Date.now() / 1000;
  const options = state.grant_durations.filter((seconds) => !shorten || seconds < remaining);
  if (!options.length) return notice("当前授权即将到期，已无法缩短。");
  $("#duration-title").textContent = shorten ? "缩短授权" : "重新授权";
  $("#duration-note").textContent = shorten ? "将立即作废旧令牌和审批。到期后停止读取与发布，并请求删除已交付数据。"
    : "授权到期后停止读取与发布，并向接收方请求删除数据。";
  fillOptions($("#duration"), options.map((seconds) => [String(seconds), durationLabels[seconds]]),
    String(shorten ? options[0] : options.at(-1)));
  openChoice("#duration-dialog", () => void change({
    action: shorten ? "shorten_grant" : "authorize", grant_id: grantId, previous_version, duration_seconds: Number($("#duration").value),
  }));
}

$("#shorten").addEventListener("click", () => chooseDuration(true));
grantButton.addEventListener("click", () => {
  if (!state) return;
  if (!["active", "paused"].includes(state.grant.status) || state.grant.policy_version !== state.policy_version) {
    if (state.grant_durations) chooseDuration(false);
    else void change({action: "authorize"});
    return;
  }
  confirmAction("撤销模拟授权？", "撤销将终止读取和新发布，并作废待使用的审批。已发布的 AI 回复继续保留。",
    () => void change({action: "revoke"}), "确认撤销");
});

draft.addEventListener("input", () => {
  renderControls();
});
$("#reply-parent").addEventListener("change", renderControls);
for (const button of draftButtons) {
  button.addEventListener("click", () => {
    const action = button.dataset.action;
    const queued = selectedDraft();
    const command = {action, body: draft.value, parent_id: $("#reply-parent").value || null};
    if (queued) command.draft_id = queued.id;
    if (action === "save_draft" && queued) command.action = "edit_draft";
    if (action === "approve") {
      if (queued) {
        command.draft_revision = queued.revision;
        command.target_version = state.target.version;
      } else {
        command.operation_id = crypto.randomUUID();
      }
    }
    if (action === "publish") {
      const approval = queued ? queued.approval : state.approval;
      command.operation_id = approval.operation_id;
      command.target_version = approval.target_version;
    }
    void change(command);
  });
}
$("#draft-picker").addEventListener("change", (event) => {
  confirmDraftSwitch(event.currentTarget, draftId, (next) => {
    draftId = next;
    renderDraftSelection(true);
    renderControls();
  });
});
$("#new-draft").addEventListener("click", () => {
  const parentId = $("#reply-parent").value || null;
  void change({action: "create_draft", body: draft.value, parent_id: parentId,
    delivery_id: commentsById.get(parentId)?.deliveryId ?? commentPage?.delivery.id ?? null});
});
$("#cancel-draft").addEventListener("click", () => {
  if (draftId) confirmAction("取消这条草稿？", "取消后，这条草稿和它的审批将从队列移除。",
    () => void change({action: "cancel_draft", draft_id: draftId}), "确认取消");
});
$("#moderation-posts").addEventListener("click", (event) => {
  const postId = event.target.closest("button[data-post]")?.dataset.post;
  if (postId) confirmAction("撤下这条回复？", "普通用户将看不到这条回复。发布和撤下的操作记录仍会保留。",
    () => void change({action: "remove", post_id: postId}), "确认撤下");
});
viewer.addEventListener("change", () => { void change({action: "set_viewer", viewer: viewer.value}); });
$("#work-filter").addEventListener("change", (event) => { void change({action: "set_work_filter", enabled: event.target.checked}); });
$("#issue-token").addEventListener("click", () => { void change({action: "issue_token"}); });
$("#pause-grant").addEventListener("click", () => { void change({action: state.grant.status === "paused" ? "resume" : "pause"}); });
$("#retry-publish").addEventListener("click", () => { if (lastPublication) void change(lastPublication); });
$("#admission-switch").addEventListener("change", (event) => { void change({action: "set_admission", enabled: event.target.checked}); });
$("#ai-reply-switch").addEventListener("change", (event) => { void change({action: "set_ai_reply", enabled: event.target.checked}); });
$("#platform-admission").addEventListener("change", (event) => { void change({action: "set_platform_admission", enabled: event.target.checked}); });
$("#target-state").addEventListener("change", (event) => { void change({action: "set_target_state", target_state: event.target.value}); });
$("#selected-comments-approval").addEventListener("change", (event) => {
  void change({action: "set_selected_comments_approval", enabled: event.target.checked});
});
$("#read-comments").addEventListener("click", () => { void loadComments(null); });
$("#next-comments").addEventListener("click", () => { if (commentPage?.next_cursor) void loadComments(commentPage.next_cursor); });
$("#recipient").addEventListener("change", showDataRule);
$("#read-data").addEventListener("click", () => { void change({action: "read", recipient: $("#recipient").value}); });
$("#delivery-list").addEventListener("click", (event) => {
  const data = event.target.closest("button[data-delivery]")?.dataset;
  if (data) void change({action: "record_deletion", delivery_id: data.delivery, recipient: data.recipient});
});
$("#audit-filter").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  const id = $("#audit-id").value.trim();
  const filter = id ? {[$("#audit-key").value]: id} : undefined;
  busy = true;
  renderControls();
  try {
    auditEvents = filter ? (await request(query("/api/audit", filter))).events : undefined;
    auditFilter = filter;
    renderEvents();
  } catch (error) {
    notice(messageFor(error), true);
  } finally {
    busy = false;
    renderControls();
  }
});

async function switchContext(next) {
  const previous = selection;
  busy = true;
  renderControls();
  ++previewSequence;
  previewMessage("正在切换模拟账号");
  selection = next;
  lastPublication = undefined;
  draftId = "";
  commentPage = undefined;
  pageNumber = 0;
  commentsById.clear();
  auditFilter = undefined;
  auditEvents = undefined;
  $("#audit-id").value = "";
  try {
    await load(true);
  } catch {
    selection = previous;
    await load(true).catch(() => {});
    notice("无法切换，请刷新后重试。", true);
  } finally {
    busy = false;
    renderControls();
  }
}
$("#platform-picker").addEventListener("change", (event) => {
  confirmDraftSwitch(event.currentTarget, selection.platform, (platform) => void switchContext({platform}));
});
$("#account-picker").addEventListener("change", (event) => {
  confirmDraftSwitch(event.currentTarget, selection.account, (account) => void switchContext({...selection, account}));
});
$("#channels").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-channel]");
  if (!button) return;
  channel = button.dataset.channel;
  for (const option of $("#channels").querySelectorAll("button")) {
    const selected = option === button;
    option.classList.toggle("active", selected);
    option.setAttribute("aria-pressed", String(selected));
  }
  void refreshPreview();
});
$("#refresh").addEventListener("click", async () => {
  busy = true;
  renderControls();
  try {
    await load(!state);
    notice("状态已刷新");
  } catch {
    notice("无法读取本地状态", true);
  } finally {
    busy = false;
    renderControls();
  }
});
function updateNav() {
  const current = location.hash || "#overview";
  for (const link of document.querySelectorAll(".nav a")) {
    if (link.hash === current) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
}
window.addEventListener("hashchange", updateNav);
updateNav();
load(true).catch(() => {
  previewMessage("本地服务暂不可用。");
  notice("读取失败，请刷新状态。", true);
});
setInterval(() => {
  if (!state || busy || document.hidden) return;
  const now = Date.now() / 1000;
  if (state.quotas.some((quota) => quota.retry_at && quota.retry_at <= now)
      || savedDraft().approval?.expires_at <= now
      || state.deliveries.some((delivery) => delivery.deletion_requested_at === null && delivery.expires_at <= now)
      || (["active", "paused"].includes(state.grant.status) && state.grant.expires_at <= now)) {
    void load().catch(() => {});
  }
}, 2000);
