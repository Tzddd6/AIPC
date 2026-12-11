const $ = (selector) => document.querySelector(selector);
const draft = $("#draft");
const viewer = $("#viewer");
const grantButton = $("#grant-button");
const draftButtons = [...document.querySelectorAll("[data-action]")];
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
let operationId;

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
  const active = state?.grant.status === "active";
  const currentApproval = active && state?.approval && state.draft === draft.value;
  const bodyReady = Boolean(draft.value.trim());
  draft.disabled = !state || busy;
  viewer.disabled = !state || busy;
  grantButton.disabled = !state || busy;
  $("#refresh").disabled = busy;
  for (const button of draftButtons) {
    const action = button.dataset.action;
    button.disabled = !state || busy || !bodyReady
      || (action !== "save_draft" && !active)
      || (action === "publish" && (!currentApproval || !state.connector_connected));
  }
  for (const button of $("#post-list").querySelectorAll("button")) button.disabled = busy;
  $("#draft-length").textContent = draft.value.length + " / 500";
  const status = $("#approval-status");
  status.textContent = currentApproval ? "已批准" : bodyReady ? "待审批" : "无草稿";
  status.className = currentApproval ? "pill good" : "pill neutral";
  $("#approval-note").textContent = currentApproval
    ? "审批有效至 " + date(state.approval.expires_at)
    : "批准后才可发布。编辑正文需要重新审批。";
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

function renderPosts() {
  const list = $("#post-list");
  list.replaceChildren();
  for (const post of state.posts) {
    const row = node("li");
    const detail = node("div", "post-detail");
    detail.append(
      node("strong", "", post.body ?? "已撤下的 AI 回复"),
      node("small", "", (post.removed_at ? "已撤下" : "已保留") + " · " + date(post.removed_at ?? post.created_at)),
    );
    row.append(detail);
    if (!post.removed_at) {
      const button = node("button", "button danger-outline", "撤下");
      button.type = "button";
      button.dataset.post = post.id;
      button.setAttribute("aria-label", "撤下 " + post.id);
      row.append(button);
    }
    list.append(row);
  }
}

function renderEvents() {
  const list = $("#event-list");
  list.replaceChildren();
  for (const event of state.events) {
    const row = node("li", event.action === "denied" ? "event-denied" : "");
    row.append(icon(event.action === "authorize" || event.action === "revoke" ? "lock" : "log"),
      node("span", "", event.label), timestamp(event.at));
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

function renderState(useStoredDraft) {
  const connected = $("#connection");
  connected.className = state.connector_connected ? "pill good" : "pill closed";
  connected.replaceChildren(icon("plug"), document.createTextNode(state.connector_connected ? "MCP 已连接" : "MCP 未连接"));
  const active = state.grant.status === "active";
  const receipt = $("#grant-status");
  receipt.className = active ? "pill good" : "pill closed";
  receipt.textContent = {active: "已授权", revoked: "已撤销", expired: "已到期"}[state.grant.status];
  grantButton.textContent = active ? "撤销授权" : "重新授权";
  grantButton.className = "button " + (active ? "danger-outline" : "primary");
  $("#account-name").textContent = state.account.name;
  $("#account-id").textContent = "@" + state.account.id;
  $("#controller").textContent = state.account.controller;
  $("#controller-avatar").textContent = Array.from(state.account.controller)[0];
  $("#controller-avatar").setAttribute("aria-label", state.account.controller);
  $("#platform-name").textContent = state.platform.name;
  document.title = "AIPC · " + state.platform.name;
  $("#grant-id").textContent = state.grant.id;
  $("#grant-expiry").textContent = date(state.grant.expires_at);
  $("#target-title").textContent = state.target?.title ?? (active ? "样例内容暂不可用" : "已停止读取样例内容");
  $("#target-meta").textContent = state.target?.id ?? (active ? "本地 MCP 暂未返回目标" : "重新授权后可读取");
  if (useStoredDraft) draft.value = state.draft;
  viewer.value = state.viewer;
  renderChannels();
  renderQuotas();
  renderPosts();
  renderEvents();
  renderControls();
}

function previewMessage(message) {
  const row = node("p", "preview-message");
  row.append(icon("eye"), node("span", "", message));
  $("#preview").replaceChildren(row);
}

async function refreshPreview() {
  const sequence = ++previewSequence;
  previewMessage("正在检查分发与屏蔽规则");
  try {
    const result = await request("/api/preview?channel=" + encodeURIComponent(channel));
    if (sequence !== previewSequence) return;
    if (!result.visible) {
      const messages = {
        viewer_filtered_ai: "已按观众偏好隐藏 AI 账号的回复。",
        channel_disabled: "试点尚未向此渠道分发 AI 回复。",
        content_not_published: "当前没有可展示的回复。",
      };
      previewMessage(messages[result.reason] || "当前内容不可见。");
      return;
    }
    const replies = result.posts.map((post) => {
      const article = node("article", "reply");
      const head = node("div", "reply-head");
      head.append(node("span", "reply-name", state.account.name), node("span", "ai-tag", "AI 账号"));
      article.append(head, node("p", "", post.body), timestamp(post.created_at));
      return article;
    });
    $("#preview").replaceChildren(...replies);
  } catch {
    if (sequence === previewSequence) previewMessage("本地连接器暂不可用，无法预览。");
  }
}

async function load(useStoredDraft = false) {
  state = await request("/api/state");
  renderState(useStoredDraft);
  await refreshPreview();
}

function messageFor(error) {
  if (error.message === "rate_limited") {
    const quota = state?.quotas.find((item) => item.id === error.details.limit_id);
    return quota?.retry_at
      ? "已达到" + quota.label + "的额度。该窗口将在 " + date(quota.retry_at) + " 释放。"
      : "已达到发帖额度，请查看滚动窗口。";
  }
  return {
    grant_not_active: "当前授权无效，请重新授权。",
    approval_required: "正文、目标或审批状态已变化，请重新批准。",
    target_changed: "目标版本已变化，请重新批准当前草稿。",
    invalid_draft: "请输入 1 至 500 字的回复草稿。",
    post_unavailable: "回复已撤下或不可用。",
    connector_unavailable: "本地 MCP 未连接，请刷新后重试。",
  }[error.message] || "本地操作未完成，请刷新状态后重试。";
}

async function change(command) {
  if (busy) return;
  busy = true;
  renderControls();
  if (command.action === "set_viewer" || command.action === "remove") {
    ++previewSequence;
    previewMessage("正在更新可见内容");
  }
  try {
    await request("/api/action", command);
    const useStoredDraft = ["save_draft", "approve", "publish"].includes(command.action);
    if (command.action === "publish") operationId = undefined;
    await load(useStoredDraft);
    notice({
      authorize: "已签发新的模拟授权", revoke: "授权已撤销，历史内容仍可查看",
      approve: "草稿已批准", save_draft: "草稿已保存",
      publish: "AI 回复已在本地发布", remove: "回复已撤下，操作记录保留",
      set_viewer: "观众偏好已更新",
    }[command.action]);
  } catch (error) {
    await load().catch(() => {});
    notice(messageFor(error), true);
  } finally {
    busy = false;
    renderControls();
  }
}

function confirmAction(title, message, action, buttonText) {
  const dialog = $("#confirm");
  $("#confirm-title").textContent = title;
  $("#confirm-message").textContent = message;
  $("#confirm-action").textContent = buttonText;
  dialog.returnValue = "cancel";
  dialog.addEventListener("close", () => {
    if (dialog.returnValue === "confirm") void change(action);
  }, {once: true});
  dialog.showModal();
}

grantButton.addEventListener("click", () => {
  if (!state) return;
  if (state.grant.status !== "active") {
    void change({action: "authorize"});
    return;
  }
  confirmAction("撤销模拟授权？", "撤销将终止读取和新发布，并作废待使用的审批。已发布的 AI 回复继续保留。",
    {action: "revoke"}, "确认撤销");
});

draft.addEventListener("input", () => {
  operationId = undefined;
  renderControls();
});
for (const button of draftButtons) {
  button.addEventListener("click", () => {
    const action = button.dataset.action;
    const command = {action, body: draft.value};
    if (action === "publish") command.operation_id = operationId ??= crypto.randomUUID();
    void change(command);
  });
}
$("#post-list").addEventListener("click", (event) => {
  const postId = event.target.closest("button[data-post]")?.dataset.post;
  if (postId) confirmAction("撤下这条回复？", "普通用户将看不到这条回复。发布和撤下的操作记录仍会保留。",
    {action: "remove", post_id: postId}, "确认撤下");
});
viewer.addEventListener("change", () => { void change({action: "set_viewer", viewer: viewer.value}); });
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
