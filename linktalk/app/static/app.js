/* LinkTalk single-page application.
   Vanilla JavaScript, no build step. All user-provided strings are inserted
   with textContent / DOM nodes — never interpolated into HTML. */

(() => {
  "use strict";

  const API_BASE = "/api/v1";
  const TOKEN_KEY = "linktalk_token";
  const LAST_ROOM_KEY = "linktalk_last_room";
  const MAX_MESSAGE_LENGTH = 2000;
  const DEFAULT_LINK_LIMIT = 100;

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const byId = (id) => document.getElementById(id);

  const numberFormatter = new Intl.NumberFormat();
  const timeFormatter = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
  const dateFormatter = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" });
  const dateTimeFormatter = new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
  const dayFormatter = new Intl.DateTimeFormat(undefined, { weekday: "long", month: "short", day: "numeric" });

  class ApiError extends Error {
    constructor(status, code, message, details = null) {
      super(message || "Request failed.");
      this.name = "ApiError";
      this.status = status;
      this.code = code;
      this.details = details;
    }
  }

  const state = {
    token: localStorage.getItem(TOKEN_KEY) || null,
    user: null,
    authMode: "login",
    view: "links",
    sessionExpiredShown: false,

    links: [],
    linksTotal: 0,
    modalCode: null,
    modalLink: null,
    modalInitial: null,
    modalStats: null,
    statsRequestSeq: 0,

    rooms: [],
    activeRoomId: null,
    activeRoom: null,
    members: [],
    membersLoaded: false,
    onlineUserIds: new Set(),
    membersRequestSeq: 0,
    roomsLoaded: false,

    messages: [],
    historyLoaded: false,
    historyLoading: false,
    historyError: false,
    historySeq: 0,
    hasMoreMessages: false,
    nextBeforeId: null,

    ws: null,
    wsRoomId: null,
    wsIntentionalClose: true,
    wsHadOpen: false,
    reconnectAttempt: 0,
    reconnectTimer: null,
    manualTypingSent: false,
    typingResetTimer: null,

    typingUsers: new Map(),
    sendingMessage: false,
    unreadCount: 0,
  };

  const el = {
    authView: byId("auth-view"),
    workspace: byId("workspace"),
    authError: byId("auth-error"),
    authTitle: byId("auth-title"),
    authSubtitle: byId("auth-subtitle"),
    authTabs: $$(".auth-tab"),
    loginForm: byId("login-form"),
    registerForm: byId("register-form"),
    loginUsername: byId("login-username"),
    loginPassword: byId("login-password"),
    registerUsername: byId("register-username"),
    registerEmail: byId("register-email"),
    registerPassword: byId("register-password"),
    loginSubmit: byId("login-submit"),
    registerSubmit: byId("register-submit"),

    userAvatar: byId("user-avatar"),
    userName: byId("user-name"),
    userEmail: byId("user-email"),
    logoutBtn: byId("logout-btn"),
    topbarBrand: byId("topbar-brand"),
    navTabs: $$(".nav-tab"),
    viewPanels: $$("[data-view-panel]"),
    navLinksCount: byId("nav-links-count"),
    chatUnreadBadge: byId("chat-unread-badge"),

    refreshLinksBtn: byId("refresh-links-btn"),
    statTotalLinks: byId("stat-total-links"),
    statTotalClicks: byId("stat-total-clicks"),
    statActiveLinks: byId("stat-active-links"),
    statTopLink: byId("stat-top-link"),
    linkForm: byId("link-form"),
    linkUrl: byId("link-url"),
    linkTitle: byId("link-title"),
    linkAlias: byId("link-alias"),
    linkExpiry: byId("link-expiry"),
    shortDomainPrefix: byId("short-domain-prefix"),
    linkFormError: byId("link-form-error"),
    linkSubmit: byId("link-submit"),
    linksEmpty: byId("links-empty"),
    linksList: byId("links-list"),
    linksMeta: byId("links-meta"),

    chatShell: $(".chat-shell"),
    roomsMeta: byId("rooms-meta"),
    newRoomBtn: byId("new-room-btn"),
    roomForm: byId("room-form"),
    roomName: byId("room-name"),
    roomDescription: byId("room-description"),
    roomFormError: byId("room-form-error"),
    roomSubmit: byId("room-submit"),
    roomCancelBtn: byId("room-cancel-btn"),
    roomsEmpty: byId("rooms-empty"),
    roomsList: byId("rooms-list"),
    chatPlaceholder: byId("chat-placeholder"),
    chatRoom: byId("chat-room"),
    roomTitle: byId("room-title"),
    roomDescriptionEl: byId("room-desc-display"),
    roomMemberCount: byId("room-member-count"),
    wsStatus: byId("ws-status"),
    wsStatusText: byId("ws-status-text"),
    refreshRoomBtn: byId("refresh-room-btn"),
    joinGate: byId("join-gate"),
    joinRoomName: byId("join-room-name"),
    joinRoomBtn: byId("join-room-btn"),
    chatActive: byId("chat-active"),
    messagesScroll: byId("messages-scroll"),
    loadOlderBtn: byId("load-older-btn"),
    messagesList: byId("messages-list"),
    messagesEmpty: byId("messages-empty"),
    messagesEmptyText: byId("messages-empty-text"),
    typingIndicator: byId("typing-indicator"),
    messageForm: byId("message-form"),
    messageInput: byId("message-input"),
    sendBtn: byId("send-btn"),
    membersList: byId("members-list"),
    memberCountBadge: byId("member-count-badge"),
    onlineCount: byId("online-count"),
    leaveRoomBtn: byId("leave-room-btn"),
    deleteRoomBtn: byId("delete-room-btn"),
    roomActions: byId("room-actions"),
    mobileLeaveBtns: $$(".js-leave-room"),
    mobileDeleteBtns: $$(".js-delete-room"),

    linkDialog: byId("link-dialog"),
    modalTitle: byId("modal-title"),
    modalShortUrl: byId("modal-short-url"),
    copyModalUrlBtn: byId("copy-modal-url-btn"),
    modalClicks: byId("modal-clicks"),
    modalLastClick: byId("modal-last-click"),
    modalStatus: byId("modal-status"),
    editLinkForm: byId("edit-link-form"),
    editLinkUrl: byId("edit-link-url"),
    editLinkTitle: byId("edit-link-title"),
    editLinkExpiry: byId("edit-link-expiry"),
    editLinkActive: byId("edit-link-active"),
    editLinkError: byId("edit-link-error"),
    saveLinkBtn: byId("save-link-btn"),
    deleteLinkBtn: byId("delete-link-btn"),
    modalClose: byId("modal-close"),
    clicksList: byId("clicks-list"),

    confirmDialog: byId("confirm-dialog"),
    confirmCard: $(".confirm-card"),
    confirmTitle: byId("confirm-title"),
    confirmMessage: byId("confirm-message"),
    confirmOkBtn: byId("confirm-ok-btn"),
    confirmCancelBtn: byId("confirm-cancel-btn"),

    toastRegion: byId("toast-region"),
  };

  /* ============================== Utilities ============================== */

  function cleanMessage(value) {
    return String(value || "")
      .replace(/^Value error,\s*/i, "")
      .replace(/^Assertion failed,\s*/i, "")
      .trim();
  }

  function errorMessage(error, fallback = "Something went wrong. Please try again.") {
    if (error instanceof ApiError) {
      if (Array.isArray(error.details) && error.details.length) {
        const first = error.details[0] || {};
        const text = cleanMessage(first.message || "");
        if (text) {
          if (first.field && first.field !== "request") return `${text} (${first.field})`;
          return text;
        }
      }
      return cleanMessage(error.message) || fallback;
    }
    return fallback;
  }

  function isExpiredSession(error) {
    return error instanceof ApiError && error.status === 401 && error.code !== "invalid_credentials";
  }

  function parseDate(value) {
    if (!value) return null;
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? null : date;
  }

  function formatDateTime(value) {
    const date = parseDate(value);
    return date ? dateTimeFormatter.format(date) : "—";
  }

  function formatDate(value) {
    const date = parseDate(value);
    return date ? dateFormatter.format(date) : "—";
  }

  function toLocalInput(value) {
    const date = parseDate(value);
    if (!date) return "";
    const pad = (n) => String(n).padStart(2, "0");
    return (
      `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
      `T${pad(date.getHours())}:${pad(date.getMinutes())}`
    );
  }

  function initials(username) {
    const parts = String(username || "?").trim().split(/[\s_.-]+/).filter(Boolean);
    if (!parts.length) return "?";
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }

  function avatarClass(id) {
    return `avatar-c${Math.abs(Number(id) || 0) % 6}`;
  }

  function createAvatar(user, sizeClass = "") {
    const node = document.createElement("span");
    node.className = `avatar ${avatarClass(user.id)}${sizeClass ? ` ${sizeClass}` : ""}`;
    node.setAttribute("aria-hidden", "true");
    node.textContent = initials(user.username);
    return node;
  }

  function displayShortUrl(url) {
    return String(url || "").replace(/^https?:\/\//i, "");
  }

  function setLoading(button, loading, label) {
    if (!button) return;
    if (loading) {
      if (!button.dataset.idleHtml) button.dataset.idleHtml = button.innerHTML;
      button.disabled = true;
      button.classList.add("is-loading");
      button.setAttribute("aria-busy", "true");
      if (label) button.textContent = label;
    } else {
      button.disabled = false;
      button.classList.remove("is-loading");
      button.removeAttribute("aria-busy");
      if (button.dataset.idleHtml) button.innerHTML = button.dataset.idleHtml;
    }
  }

  function toast(message, type = "info") {
    if (!message) return;
    while (el.toastRegion.children.length >= 4) el.toastRegion.firstElementChild.remove();
    const node = document.createElement("div");
    node.className = `toast toast-${type}`;
    node.setAttribute("role", type === "error" ? "alert" : "status");
    node.textContent = message;
    el.toastRegion.append(node);
    requestAnimationFrame(() => node.classList.add("is-visible"));
    setTimeout(() => {
      node.classList.remove("is-visible");
      setTimeout(() => node.remove(), 260);
    }, 4200);
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch {
      /* fall through to the legacy path */
    }
    try {
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.top = "-1000px";
      area.style.opacity = "0";
      document.body.append(area);
      area.select();
      const ok = document.execCommand("copy");
      area.remove();
      return ok;
    } catch {
      return false;
    }
  }

  async function copyAndToast(text, successMessage = "Copied to clipboard.") {
    const ok = await copyText(text);
    if (ok) toast(successMessage, "success");
    else toast("Could not copy automatically. Select the link text and copy it manually.", "error");
  }

  function confirmAction({ title, message, confirmLabel = "Confirm", danger = true }) {
    return new Promise((resolve) => {
      if (el.confirmDialog.open) el.confirmDialog.close("cancel");
      el.confirmTitle.textContent = title;
      el.confirmMessage.textContent = message;
      el.confirmOkBtn.textContent = confirmLabel;
      el.confirmOkBtn.className = danger ? "btn btn-danger" : "btn btn-primary";
      el.confirmCard.classList.toggle("is-neutral", !danger);
      el.confirmDialog.returnValue = "";
      const onClose = () => {
        el.confirmDialog.removeEventListener("close", onClose);
        resolve(el.confirmDialog.returnValue === "confirm");
      };
      el.confirmDialog.addEventListener("close", onClose);
      el.confirmDialog.showModal();
    });
  }

  function enableBackdropClose(dialog) {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close("cancel");
    });
  }

  async function api(path, { method = "GET", body, auth = true } = {}) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (auth && state.token) headers.Authorization = `Bearer ${state.token}`;

    let response;
    try {
      response = await fetch(`${API_BASE}${path}`, {
        method,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });
    } catch {
      throw new ApiError(0, "network_error", "Cannot reach the server. Check your connection and try again.");
    }

    if (response.status === 204) return null;

    let payload = null;
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      try {
        payload = await response.json();
      } catch {
        payload = null;
      }
    }

    if (!response.ok) {
      const detail = payload && typeof payload === "object" ? payload.error : null;
      const error = new ApiError(
        response.status,
        (detail && detail.code) || "http_error",
        (detail && detail.message) || `Request failed (${response.status}).`,
        detail ? detail.details : null,
      );
      if (response.status === 401 && auth && state.token) expireSession();
      throw error;
    }

    return payload;
  }

  /* ================================ Auth ================================ */

  function hideAuthError() {
    el.authError.hidden = true;
    el.authError.textContent = "";
  }

  function showAuthError(message) {
    el.authError.textContent = message;
    el.authError.hidden = false;
  }

  function setAuthMode(mode) {
    state.authMode = mode === "register" ? "register" : "login";
    const isLogin = state.authMode === "login";
    for (const tab of el.authTabs) {
      const active = tab.dataset.authTab === state.authMode;
      tab.classList.toggle("is-active", active);
      tab.setAttribute("aria-selected", String(active));
    }
    el.loginForm.hidden = !isLogin;
    el.registerForm.hidden = isLogin;
    el.authTitle.textContent = isLogin ? "Welcome back" : "Create your account";
    el.authSubtitle.textContent = isLogin
      ? "Sign in to manage your links and join the conversation."
      : "One account for short links, click analytics, and live chat rooms.";
    hideAuthError();
  }

  function showAuthView() {
    el.authView.hidden = false;
    el.workspace.hidden = true;
    setAuthMode(state.authMode);
    if (el.linkDialog.open) el.linkDialog.close("cancel");
    if (el.confirmDialog.open) el.confirmDialog.close("cancel");
  }

  function resetSessionState() {
    closeSocket();
    clearReconnectTimer();
    state.user = null;
    state.links = [];
    state.linksTotal = 0;
    state.modalCode = null;
    state.modalLink = null;
    state.modalInitial = null;
    state.modalStats = null;
    state.statsRequestSeq += 1;
    state.rooms = [];
    state.roomsLoaded = false;
    state.activeRoomId = null;
    state.activeRoom = null;
    state.members = [];
    state.membersLoaded = false;
    state.onlineUserIds = new Set();
    resetChatState();
    resetUnread();
    state.typingUsers.clear();
    el.linksList.replaceChildren();
    el.roomsList.replaceChildren();
    el.membersList.replaceChildren();
    el.messagesList.replaceChildren();
    el.clicksList.replaceChildren();
    el.typingIndicator.textContent = "";
    el.chatShell.classList.remove("has-room");
    el.chatRoom.hidden = true;
    el.chatPlaceholder.hidden = false;
    el.linkForm.reset();
  }

  function expireSession() {
    if (!state.token) return;
    state.token = null;
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(LAST_ROOM_KEY);
    resetSessionState();
    state.authMode = "login";
    showAuthView();
    if (!state.sessionExpiredShown) {
      state.sessionExpiredShown = true;
      toast("Your session expired. Please sign in again.", "error");
    }
  }

  function handleLogout() {
    state.token = null;
    localStorage.removeItem(TOKEN_KEY);
    resetSessionState();
    state.authMode = "login";
    el.loginForm.reset();
    el.registerForm.reset();
    showAuthView();
    toast("You have been signed out.", "info");
  }

  async function acceptSession(data) {
    state.token = data.access_token;
    localStorage.setItem(TOKEN_KEY, state.token);
    state.sessionExpiredShown = false;
    el.loginForm.reset();
    el.registerForm.reset();
    hideAuthError();
    await enterWorkspace(data.user);
  }

  async function handleLogin(event) {
    event.preventDefault();
    hideAuthError();
    const username = el.loginUsername.value.trim();
    const password = el.loginPassword.value;
    if (!username || !password) {
      showAuthError("Enter your username and password.");
      return;
    }
    setLoading(el.loginSubmit, true, "Signing in…");
    try {
      const data = await api("/auth/login", {
        method: "POST",
        body: { username, password },
        auth: false,
      });
      await acceptSession(data);
    } catch (error) {
      showAuthError(errorMessage(error, "Could not sign in. Please try again."));
    } finally {
      setLoading(el.loginSubmit, false);
    }
  }

  async function handleRegister(event) {
    event.preventDefault();
    hideAuthError();
    const username = el.registerUsername.value.trim();
    const email = el.registerEmail.value.trim();
    const password = el.registerPassword.value;
    if (!/^[A-Za-z0-9_]{3,30}$/.test(username)) {
      showAuthError("Username must be 3–30 characters using letters, numbers, or underscores.");
      return;
    }
    if (!email) {
      showAuthError("Enter your email address.");
      return;
    }
    if (password.length < 8) {
      showAuthError("Password must be at least 8 characters long.");
      return;
    }
    setLoading(el.registerSubmit, true, "Creating account…");
    try {
      const data = await api("/auth/register", {
        method: "POST",
        body: { username, email, password },
        auth: false,
      });
      await acceptSession(data);
      toast(`Welcome to LinkTalk, ${data.user.username}!`, "success");
    } catch (error) {
      showAuthError(errorMessage(error, "Could not create your account. Please try again."));
    } finally {
      setLoading(el.registerSubmit, false);
    }
  }

  async function enterWorkspace(user) {
    state.user = user;
    el.userName.textContent = user.username;
    el.userEmail.textContent = user.email || "";
    el.userAvatar.textContent = initials(user.username);
    el.userAvatar.className = `avatar ${avatarClass(user.id)}`;
    el.shortDomainPrefix.textContent = `${location.host}/`;
    el.authView.hidden = true;
    el.workspace.hidden = false;
    state.links = [];
    state.linksTotal = 0;
    state.rooms = [];
    state.roomsLoaded = false;
    state.activeRoomId = null;
    state.activeRoom = null;
    state.members = [];
    state.onlineUserIds = new Set();
    resetChatState();
    resetUnread();
    renderLinks();
    renderRooms();
    renderChatPlaceholder();
    switchView("links", { silent: true });
    await Promise.all([loadLinks(), loadRooms()]);
  }

  function switchView(view, { silent = false } = {}) {
    const target = view === "chat" ? "chat" : "links";
    state.view = target;
    for (const panel of el.viewPanels) {
      panel.hidden = panel.dataset.viewPanel !== target;
    }
    for (const tab of el.navTabs) {
      const active = tab.dataset.view === target;
      tab.classList.toggle("is-active", active);
      if (active) tab.setAttribute("aria-current", "page");
      else tab.removeAttribute("aria-current");
    }
    if (target === "chat") {
      resetUnread();
      if (!state.activeRoomId) {
        const saved = Number(localStorage.getItem(LAST_ROOM_KEY) || 0);
        if (saved && state.rooms.some((room) => room.id === saved)) selectRoom(saved);
      } else if (state.activeRoom && state.activeRoom.is_member && !socketIsLive()) {
        ensureSocketForActiveRoom();
      }
    } else if (!silent) {
      loadLinks({ silent: true });
    }
  }

  /* ================================ Links ================================ */

  function showLinkFormError(message) {
    el.linkFormError.textContent = message;
    el.linkFormError.hidden = false;
  }

  function hideLinkFormError() {
    el.linkFormError.hidden = true;
    el.linkFormError.textContent = "";
  }

  function showEditError(message) {
    el.editLinkError.textContent = message;
    el.editLinkError.hidden = false;
  }

  function hideEditError() {
    el.editLinkError.hidden = true;
    el.editLinkError.textContent = "";
  }

  function makeBadge(text, className) {
    const badge = document.createElement("span");
    badge.className = `badge ${className}`;
    badge.textContent = text;
    return badge;
  }

  async function loadLinks({ silent = false } = {}) {
    if (!state.user) return;
    if (!silent) {
      el.refreshLinksBtn.disabled = true;
      el.refreshLinksBtn.classList.add("is-spinning");
    }
    try {
      const page = await api(`/links?page_size=${DEFAULT_LINK_LIMIT}`);
      if (!state.user) return;
      state.links = Array.isArray(page && page.items) ? page.items : [];
      state.linksTotal = Number(page && page.total != null ? page.total : state.links.length);
      renderLinks();
    } catch (error) {
      if (!isExpiredSession(error)) toast(errorMessage(error, "Could not load your links."), "error");
    } finally {
      el.refreshLinksBtn.disabled = false;
      el.refreshLinksBtn.classList.remove("is-spinning");
    }
  }

  function renderLinkStats() {
    const links = state.links;
    const total = state.linksTotal || links.length;
    const clicks = links.reduce((sum, link) => sum + (Number(link.click_count) || 0), 0);
    const active = links.filter((link) => link.is_active && !link.expired).length;
    let top = null;
    for (const link of links) {
      if (!top || (Number(link.click_count) || 0) > (Number(top.click_count) || 0)) top = link;
    }
    el.statTotalLinks.textContent = numberFormatter.format(total);
    el.statTotalClicks.textContent = numberFormatter.format(clicks);
    el.statActiveLinks.textContent = numberFormatter.format(active);
    if (top && top.click_count > 0) {
      el.statTopLink.textContent = `/${top.code}`;
      el.statTopLink.title = `${numberFormatter.format(top.click_count)} clicks`;
    } else {
      el.statTopLink.textContent = "—";
      el.statTopLink.title = "";
    }
    el.navLinksCount.textContent = numberFormatter.format(total);
    el.navLinksCount.hidden = total === 0;
  }

  function renderLinks() {
    renderLinkStats();
    el.linksList.replaceChildren();
    const links = state.links;
    el.linksEmpty.hidden = links.length > 0;
    el.linksList.hidden = links.length === 0;
    if (!links.length) {
      el.linksMeta.textContent = "";
      return;
    }
    const fragment = document.createDocumentFragment();
    for (const link of links) fragment.append(createLinkCard(link));
    el.linksList.append(fragment);
    if (state.linksTotal > links.length) {
      el.linksMeta.textContent = `Showing ${links.length} of ${numberFormatter.format(state.linksTotal)}`;
    } else {
      el.linksMeta.textContent = `${links.length} ${links.length === 1 ? "link" : "links"}`;
    }
  }

  function createLinkCard(link) {
    const card = document.createElement("article");
    card.className = `link-card${!link.is_active || link.expired ? " is-inactive" : ""}`;
    card.dataset.code = link.code;

    const main = document.createElement("div");
    main.className = "link-main";

    const favicon = document.createElement("span");
    favicon.className = "link-favicon";
    favicon.setAttribute("aria-hidden", "true");
    favicon.textContent = (link.code || "?").slice(0, 1).toUpperCase();

    const info = document.createElement("div");
    info.className = "link-info";

    const titleRow = document.createElement("div");
    titleRow.className = "link-title-row";
    const heading = document.createElement("h3");
    heading.textContent = link.title || `/${link.code}`;
    titleRow.append(heading);
    if (!link.is_active) titleRow.append(makeBadge("Inactive", "badge-rose"));
    else if (link.expired) titleRow.append(makeBadge("Expired", "badge-amber"));
    else titleRow.append(makeBadge("Active", "badge-mint"));
    if (link.expires_at && link.is_active && !link.expired) titleRow.append(makeBadge("Timed", "badge-violet"));

    const shortLink = document.createElement("a");
    shortLink.className = "link-short-url";
    shortLink.href = link.short_url;
    shortLink.target = "_blank";
    shortLink.rel = "noopener noreferrer";
    shortLink.title = `Open ${link.short_url}`;
    shortLink.textContent = displayShortUrl(link.short_url);

    const destination = document.createElement("p");
    destination.className = "link-dest";
    destination.title = link.original_url;
    destination.textContent = link.original_url;

    const meta = document.createElement("div");
    meta.className = "link-meta";
    const created = document.createElement("span");
    created.textContent = `Created ${formatDate(link.created_at)}`;
    const expiry = document.createElement("span");
    expiry.textContent = link.expires_at ? `Expires ${formatDateTime(link.expires_at)}` : "No expiry";
    meta.append(created, expiry);

    info.append(titleRow, shortLink, destination, meta);
    main.append(favicon, info);

    const side = document.createElement("div");
    side.className = "link-side";

    const clickStat = document.createElement("div");
    clickStat.className = "click-stat";
    const clickCount = document.createElement("strong");
    clickCount.textContent = numberFormatter.format(Number(link.click_count) || 0);
    const clickLabel = document.createElement("span");
    clickLabel.textContent = Number(link.click_count) === 1 ? "click" : "clicks";
    clickStat.append(clickCount, clickLabel);

    const actions = document.createElement("div");
    actions.className = "link-actions";

    const copyButton = document.createElement("button");
    copyButton.type = "button";
    copyButton.className = "btn btn-secondary btn-xs";
    copyButton.textContent = "Copy";
    copyButton.title = "Copy short link";
    copyButton.addEventListener("click", () => copyAndToast(link.short_url, "Short link copied."));

    const detailsButton = document.createElement("button");
    detailsButton.type = "button";
    detailsButton.className = "btn btn-secondary btn-xs";
    detailsButton.textContent = "Details";
    detailsButton.title = "View analytics and edit this link";
    detailsButton.addEventListener("click", () => openLinkModal(link.code));

    const deleteButton = document.createElement("button");
    deleteButton.type = "button";
    deleteButton.className = "btn btn-danger-ghost btn-xs";
    deleteButton.textContent = "Delete";
    deleteButton.addEventListener("click", () => deleteLinkWithConfirm(link));

    actions.append(copyButton, detailsButton, deleteButton);
    side.append(clickStat, actions);
    card.append(main, side);
    return card;
  }

  async function handleCreateLink(event) {
    event.preventDefault();
    hideLinkFormError();
    const originalUrl = el.linkUrl.value.trim();
    const title = el.linkTitle.value.trim();
    const customAlias = el.linkAlias.value.trim();
    const expiryValue = el.linkExpiry.value;

    if (!originalUrl) {
      showLinkFormError("Enter a destination URL to shorten.");
      el.linkUrl.focus();
      return;
    }
    if (customAlias && !/^[A-Za-z0-9_-]{3,32}$/.test(customAlias)) {
      showLinkFormError("Custom alias must be 3–32 characters using letters, digits, hyphens, or underscores.");
      el.linkAlias.focus();
      return;
    }

    const payload = { original_url: originalUrl };
    if (title) payload.title = title;
    if (customAlias) payload.custom_alias = customAlias;
    if (expiryValue) {
      const expiryDate = new Date(expiryValue);
      if (Number.isNaN(expiryDate.getTime())) {
        showLinkFormError("Enter a valid expiry date.");
        return;
      }
      if (expiryDate.getTime() <= Date.now()) {
        showLinkFormError("Expiry must be in the future.");
        return;
      }
      payload.expires_at = expiryDate.toISOString();
    }

    setLoading(el.linkSubmit, true, "Shortening…");
    try {
      const created = await api("/links", { method: "POST", body: payload });
      state.links = [created, ...state.links.filter((link) => link.code !== created.code)].slice(
        0,
        DEFAULT_LINK_LIMIT,
      );
      state.linksTotal += 1;
      renderLinks();
      el.linkForm.reset();
      toast(`Short link ready: ${displayShortUrl(created.short_url)}`, "success");
    } catch (error) {
      if (!isExpiredSession(error)) {
        showLinkFormError(errorMessage(error, "Could not create the short link."));
      }
    } finally {
      setLoading(el.linkSubmit, false);
    }
  }

  function populateLinkModal(link) {
    state.modalLink = link;
    state.modalInitial = {
      original_url: link.original_url,
      title: link.title || "",
      expires_at: toLocalInput(link.expires_at),
      is_active: Boolean(link.is_active),
    };
    el.modalTitle.textContent = link.title || `/${link.code}`;
    el.modalShortUrl.textContent = displayShortUrl(link.short_url);
    el.modalShortUrl.href = link.short_url;
    el.modalShortUrl.title = link.short_url;
    el.modalClicks.textContent = numberFormatter.format(Number(link.click_count) || 0);
    el.modalStatus.textContent = !link.is_active ? "Inactive" : link.expired ? "Expired" : "Active";
    if (state.modalStats) {
      el.modalLastClick.textContent = state.modalStats.last_clicked_at
        ? formatDateTime(state.modalStats.last_clicked_at)
        : "Never";
    } else {
      el.modalLastClick.textContent = "—";
    }
    el.editLinkUrl.value = link.original_url;
    el.editLinkTitle.value = link.title || "";
    el.editLinkExpiry.value = toLocalInput(link.expires_at);
    el.editLinkActive.checked = Boolean(link.is_active);
    hideEditError();
  }

  function hostFromUrl(value) {
    try {
      return new URL(value).host;
    } catch {
      return value;
    }
  }

  function renderClicks(clicks) {
    el.clicksList.replaceChildren();
    if (!Array.isArray(clicks) || clicks.length === 0) {
      const empty = document.createElement("p");
      empty.className = "clicks-empty";
      empty.textContent = "No clicks yet. Share the link and check back soon.";
      el.clicksList.append(empty);
      return;
    }
    const fragment = document.createDocumentFragment();
    for (const click of clicks) {
      const row = document.createElement("div");
      row.className = "click-row";

      const top = document.createElement("div");
      top.className = "click-row-top";
      const source = document.createElement("strong");
      source.textContent = click.referrer ? hostFromUrl(click.referrer) : "Direct visit";
      if (click.referrer) source.title = click.referrer;
      const time = document.createElement("time");
      time.dateTime = click.clicked_at;
      time.textContent = formatDateTime(click.clicked_at);
      top.append(source, time);
      row.append(top);

      if (click.referrer) {
        const referrer = document.createElement("div");
        referrer.className = "click-row-ref";
        referrer.textContent = click.referrer;
        referrer.title = click.referrer;
        row.append(referrer);
      }

      const agent = document.createElement("div");
      agent.className = "click-row-agent";
      agent.textContent = click.user_agent || "Unknown device";
      agent.title = click.user_agent || "Unknown device";
      row.append(agent);
      fragment.append(row);
    }
    el.clicksList.append(fragment);
  }

  async function loadLinkStats(code) {
    const seq = ++state.statsRequestSeq;
    try {
      const stats = await api(`/links/${encodeURIComponent(code)}/stats`);
      if (seq !== state.statsRequestSeq || state.modalCode !== code) return;
      state.modalStats = stats;
      const link = state.links.find((item) => item.code === code);
      if (link) {
        link.click_count = stats.click_count;
        link.is_active = stats.is_active;
        link.expired = stats.expired;
        link.original_url = stats.original_url;
        link.title = stats.title;
        link.expires_at = stats.expires_at;
        renderLinks();
      }
      if (state.modalLink && state.modalLink.code === code) {
        state.modalLink.click_count = stats.click_count;
        state.modalLink.is_active = stats.is_active;
        state.modalLink.expired = stats.expired;
      }
      if (el.linkDialog.open && state.modalCode === code) {
        el.modalClicks.textContent = numberFormatter.format(stats.click_count || 0);
        el.modalLastClick.textContent = stats.last_clicked_at
          ? formatDateTime(stats.last_clicked_at)
          : "Never";
        el.modalStatus.textContent = !stats.is_active ? "Inactive" : stats.expired ? "Expired" : "Active";
        renderClicks(stats.recent_clicks);
      }
    } catch (error) {
      if (seq !== state.statsRequestSeq) return;
      if (isExpiredSession(error)) return;
      if (error instanceof ApiError && error.status === 404) {
        if (el.linkDialog.open) el.linkDialog.close("cancel");
        toast("That link no longer exists.", "error");
        loadLinks({ silent: true });
        return;
      }
      renderClicks([]);
      const note = el.clicksList.querySelector(".clicks-empty");
      if (note) note.textContent = "Could not load click analytics right now.";
    }
  }

  async function openLinkModal(code) {
    const link = state.links.find((item) => item.code === code);
    if (!link) return;
    state.modalCode = code;
    state.modalStats = null;
    populateLinkModal(link);
    const loading = document.createElement("p");
    loading.className = "clicks-empty";
    loading.textContent = "Loading recent clicks…";
    el.clicksList.replaceChildren(loading);
    if (!el.linkDialog.open) el.linkDialog.showModal();
    await loadLinkStats(code);
  }

  async function handleEditLink(event) {
    event.preventDefault();
    if (!state.modalCode || !state.modalLink || !state.modalInitial) return;
    hideEditError();

    const url = el.editLinkUrl.value.trim();
    const title = el.editLinkTitle.value.trim();
    const expiryValue = el.editLinkExpiry.value;
    const active = el.editLinkActive.checked;

    if (!url) {
      showEditError("Destination URL is required.");
      return;
    }

    const payload = {};
    if (url !== state.modalInitial.original_url) payload.original_url = url;
    if (title !== state.modalInitial.title) payload.title = title || null;
    if (active !== state.modalInitial.is_active) payload.is_active = active;
    if (expiryValue !== state.modalInitial.expires_at) {
      if (!expiryValue) {
        payload.expires_at = null;
      } else {
        const expiryDate = new Date(expiryValue);
        if (Number.isNaN(expiryDate.getTime())) {
          showEditError("Enter a valid expiry date.");
          return;
        }
        if (expiryDate.getTime() <= Date.now()) {
          showEditError("Expiry must be in the future.");
          return;
        }
        payload.expires_at = expiryDate.toISOString();
      }
    }

    if (Object.keys(payload).length === 0) {
      toast("No changes to save.", "info");
      return;
    }

    const code = state.modalCode;
    setLoading(el.saveLinkBtn, true, "Saving…");
    try {
      const updated = await api(`/links/${encodeURIComponent(code)}`, {
        method: "PATCH",
        body: payload,
      });
      const index = state.links.findIndex((item) => item.code === updated.code);
      if (index >= 0) state.links[index] = updated;
      else state.links.unshift(updated);
      state.modalCode = updated.code;
      state.modalStats = null;
      populateLinkModal(updated);
      renderLinks();
      toast("Link updated.", "success");
      loadLinkStats(updated.code);
    } catch (error) {
      if (!isExpiredSession(error)) {
        showEditError(errorMessage(error, "Could not update the link."));
      }
    } finally {
      setLoading(el.saveLinkBtn, false);
    }
  }

  async function deleteLinkWithConfirm(link) {
    const ok = await confirmAction({
      title: "Delete this short link?",
      message: `The short link /${link.code} and its click history will be permanently removed. The destination URL itself is not affected.`,
      confirmLabel: "Delete link",
      danger: true,
    });
    if (!ok) return;
    try {
      await api(`/links/${encodeURIComponent(link.code)}`, { method: "DELETE" });
      state.links = state.links.filter((item) => item.code !== link.code);
      state.linksTotal = Math.max(0, state.linksTotal - 1);
      if (state.modalCode === link.code) {
        state.modalCode = null;
        state.modalLink = null;
        state.modalInitial = null;
        state.modalStats = null;
        if (el.linkDialog.open) el.linkDialog.close("cancel");
      }
      renderLinks();
      toast("Link deleted.", "success");
    } catch (error) {
      if (!isExpiredSession(error)) {
        toast(errorMessage(error, "Could not delete the link."), "error");
      }
    }
  }

  /* ================================= Chat ================================ */

  function renderUnread() {
    const count = state.unreadCount;
    el.chatUnreadBadge.hidden = count === 0;
    el.chatUnreadBadge.textContent = count > 99 ? "99+" : String(count);
  }

  function resetUnread() {
    state.unreadCount = 0;
    renderUnread();
  }

  function bumpUnread() {
    state.unreadCount = Math.min(state.unreadCount + 1, 999);
    renderUnread();
  }

  function clearTypingResetTimer() {
    if (state.typingResetTimer) {
      clearTimeout(state.typingResetTimer);
      state.typingResetTimer = null;
    }
  }

  function clearRemoteTyping() {
    for (const entry of state.typingUsers.values()) {
      if (entry.timer) clearTimeout(entry.timer);
    }
    state.typingUsers.clear();
    el.typingIndicator.textContent = "";
  }

  function resetChatState() {
    state.historySeq += 1;
    state.messages = [];
    state.historyLoaded = false;
    state.historyLoading = false;
    state.historyError = false;
    state.hasMoreMessages = false;
    state.nextBeforeId = null;
    state.sendingMessage = false;
    state.manualTypingSent = false;
    clearTypingResetTimer();
    clearRemoteTyping();
    el.messagesList.replaceChildren();
    el.messagesEmpty.hidden = true;
    el.messagesEmptyText.textContent = "No messages yet. Say hello!";
    el.loadOlderBtn.hidden = true;
    el.loadOlderBtn.disabled = false;
    el.typingIndicator.textContent = "";
    el.messageInput.value = "";
    autoResizeComposer();
  }

  function syncActiveRoomFromState() {
    if (!state.activeRoomId) {
      state.activeRoom = null;
      return;
    }
    const room = state.rooms.find((item) => item.id === state.activeRoomId);
    if (!room) {
      const hadActive = Boolean(state.activeRoom);
      closeSocket();
      clearReconnectTimer();
      state.activeRoomId = null;
      state.activeRoom = null;
      state.members = [];
      state.membersLoaded = false;
      state.onlineUserIds = new Set();
      resetChatState();
      localStorage.removeItem(LAST_ROOM_KEY);
      updateRoomActions();
      renderMembers();
      renderChatPlaceholder();
      if (hadActive) toast("The room you were in no longer exists.", "info");
      return;
    }
    const previous = state.activeRoom;
    state.activeRoom = room;
    if (previous && previous.is_member && !room.is_member) {
      closeSocket();
      clearReconnectTimer();
      state.members = [];
      state.membersLoaded = false;
      state.onlineUserIds = new Set();
      resetChatState();
    }
  }

  function replaceRoomEntry(room) {
    const index = state.rooms.findIndex((item) => item.id === room.id);
    if (index >= 0) state.rooms[index] = room;
    else state.rooms.unshift(room);
    if (state.activeRoomId === room.id) state.activeRoom = room;
    renderRooms();
  }

  async function loadRooms() {
    if (!state.user) return;
    try {
      const page = await api("/rooms?page_size=100");
      if (!state.user) return;
      state.rooms = Array.isArray(page && page.items) ? page.items : [];
      state.roomsLoaded = true;
      const activeBefore = state.activeRoomId;
      syncActiveRoomFromState();
      renderRooms();
      if (state.activeRoom) renderRoomPanel();
      else if (!activeBefore) renderChatPlaceholder();
    } catch (error) {
      if (!isExpiredSession(error)) toast(errorMessage(error, "Could not load chat rooms."), "error");
    }
  }

  function renderRooms() {
    el.roomsList.replaceChildren();
    const rooms = state.rooms;
    const count = rooms.length;
    el.roomsMeta.textContent = state.roomsLoaded
      ? `${count} ${count === 1 ? "room" : "rooms"}`
      : "Loading rooms…";
    el.roomsEmpty.hidden = !state.roomsLoaded || count > 0;
    el.roomsList.hidden = count === 0;
    const fragment = document.createDocumentFragment();
    for (const room of rooms) {
      const item = document.createElement("button");
      item.type = "button";
      item.className = `room-item${room.id === state.activeRoomId ? " is-active" : ""}`;
      item.dataset.roomId = String(room.id);
      item.setAttribute("role", "listitem");
      item.title = room.description || room.name;

      const hash = document.createElement("span");
      hash.className = "room-hash";
      hash.setAttribute("aria-hidden", "true");
      hash.textContent = "#";

      const info = document.createElement("span");
      info.className = "room-info";
      const nameRow = document.createElement("span");
      nameRow.className = "room-name-row";
      const name = document.createElement("span");
      name.className = "room-name";
      name.textContent = room.name;
      nameRow.append(name);
      if (room.is_member) {
        const dot = document.createElement("i");
        dot.className = "room-joined-dot";
        dot.title = "Joined";
        dot.setAttribute("aria-label", "Joined");
        nameRow.append(dot);
      }
      const sub = document.createElement("span");
      sub.className = "room-sub";
      sub.textContent = room.description || `Owned by ${room.owner.username}`;
      info.append(nameRow, sub);

      const memberCount = document.createElement("span");
      memberCount.className = "room-count-mini";
      memberCount.textContent = numberFormatter.format(Number(room.member_count) || 0);
      memberCount.title = `${room.member_count} ${room.member_count === 1 ? "member" : "members"}`;

      item.append(hash, info, memberCount);
      item.addEventListener("click", () => selectRoom(room.id));
      fragment.append(item);
    }
    el.roomsList.append(fragment);
  }

  function renderChatPlaceholder() {
    el.chatShell.classList.remove("has-room");
    el.chatRoom.hidden = true;
    el.chatPlaceholder.hidden = false;
    updateRoomActions();
  }

  function updateRoomActions() {
    const room = state.activeRoom;
    const member = Boolean(room && room.is_member);
    const owner = Boolean(room && room.role === "owner");
    el.leaveRoomBtn.hidden = !member || owner;
    el.deleteRoomBtn.hidden = !owner;
    for (const button of el.mobileLeaveBtns) button.hidden = !member || owner;
    for (const button of el.mobileDeleteBtns) button.hidden = !owner;
    el.roomActions.hidden = el.leaveRoomBtn.hidden && el.deleteRoomBtn.hidden;
  }

  function updateOnlineCount(count) {
    const dot = document.createElement("i");
    dot.setAttribute("aria-hidden", "true");
    el.onlineCount.replaceChildren(dot, document.createTextNode(` ${count} online`));
  }

  function renderMembers() {
    const room = state.activeRoom;
    const members = state.members;
    if (!room) {
      el.membersList.replaceChildren();
      el.memberCountBadge.textContent = "0";
      updateOnlineCount(0);
      return;
    }
    el.memberCountBadge.textContent = numberFormatter.format(
      Number(room.member_count != null ? room.member_count : members.length),
    );
    el.membersList.replaceChildren();
    if (!members.length) {
      const empty = document.createElement("div");
      empty.className = "members-empty";
      empty.textContent = state.membersLoaded ? "No members yet." : "Loading members…";
      el.membersList.append(empty);
      updateOnlineCount(state.onlineUserIds.size);
      return;
    }
    const fragment = document.createDocumentFragment();
    for (const member of members) {
      const user = member.user;
      const online = state.onlineUserIds.has(user.id);
      const row = document.createElement("div");
      row.className = `member-item${online ? " is-online" : ""}`;
      row.title = `${user.username} · ${online ? "online" : "offline"}`;

      const avatarWrap = document.createElement("span");
      avatarWrap.className = "member-avatar-wrap";
      avatarWrap.append(createAvatar(user));
      const dot = document.createElement("span");
      dot.className = "member-dot";
      dot.setAttribute("aria-hidden", "true");
      avatarWrap.append(dot);

      const name = document.createElement("span");
      name.className = "member-name";
      name.textContent = user.username;
      if (state.user && user.id === state.user.id) {
        const you = document.createElement("span");
        you.className = "member-you";
        you.textContent = " (you)";
        name.append(you);
      }

      row.append(avatarWrap, name);
      if (member.role === "owner") {
        const role = document.createElement("span");
        role.className = "member-role";
        role.textContent = "Owner";
        row.append(role);
      }
      fragment.append(row);
    }
    el.membersList.append(fragment);
    updateOnlineCount(state.onlineUserIds.size);
  }

  async function fetchMembers(roomId) {
    const seq = ++state.membersRequestSeq;
    try {
      const members = await api(`/rooms/${roomId}/members`);
      if (seq !== state.membersRequestSeq || state.activeRoomId !== roomId) return;
      state.members = Array.isArray(members) ? members : [];
      state.membersLoaded = true;
      renderMembers();
    } catch (error) {
      if (seq !== state.membersRequestSeq || state.activeRoomId !== roomId) return;
      if (isExpiredSession(error)) return;
      if (error instanceof ApiError && error.status === 404) {
        toast("That room no longer exists.", "error");
        loadRooms();
        return;
      }
      state.membersLoaded = true;
      renderMembers();
    }
  }

  function renderRoomPanel() {
    const room = state.activeRoom;
    if (!room) {
      renderChatPlaceholder();
      return;
    }
    el.chatShell.classList.add("has-room");
    el.chatPlaceholder.hidden = true;
    el.chatRoom.hidden = false;
    el.roomTitle.textContent = `#${room.name}`;
    el.roomDescriptionEl.textContent = room.description || "";
    el.roomDescriptionEl.hidden = !room.description;
    el.roomMemberCount.textContent = `${numberFormatter.format(Number(room.member_count) || 0)} ${
      Number(room.member_count) === 1 ? "member" : "members"
    }`;
    el.joinGate.hidden = Boolean(room.is_member);
    el.chatActive.hidden = !room.is_member;
    el.joinRoomName.textContent = `#${room.name}`;
    el.wsStatus.hidden = !room.is_member;
    updateRoomActions();
    renderMembers();
    if (room.is_member) {
      const live = state.ws && state.wsRoomId === room.id;
      if (live && state.ws.readyState === WebSocket.OPEN) updateWsStatus("connected", "Live");
      else if (live || !state.reconnectTimer) updateWsStatus("connecting", "Connecting…");
    } else {
      updateWsStatus("disconnected", "Not connected");
    }
  }

  function selectRoom(roomId) {
    const room = state.rooms.find((item) => item.id === roomId);
    if (!room) return;
    if (state.activeRoomId === room.id) {
      if (room.is_member && !socketIsLive()) ensureSocketForActiveRoom();
      return;
    }
    closeSocket();
    clearReconnectTimer();
    clearTypingResetTimer();
    if (el.roomForm && !el.roomForm.hidden) closeRoomForm();
    state.reconnectAttempt = 0;
    state.activeRoomId = room.id;
    state.activeRoom = room;
    localStorage.setItem(LAST_ROOM_KEY, String(room.id));
    state.members = [];
    state.membersLoaded = false;
    state.onlineUserIds = new Set();
    resetChatState();
    resetUnread();
    renderRooms();
    renderRoomPanel();
    if (!room.is_member) {
      fetchMembers(room.id);
      return;
    }
    fetchMembers(room.id);
    loadMessages({ initial: true });
    connectSocket(room.id);
  }

  function ensureSocketForActiveRoom() {
    const room = state.activeRoom;
    if (!room || !room.is_member || !state.user) return;
    if (socketIsLive() || state.reconnectTimer) return;
    state.reconnectAttempt = 0;
    fetchMembers(room.id);
    loadMessages({ initial: true });
    connectSocket(room.id);
  }

  async function handleCreateRoom(event) {
    event.preventDefault();
    hideRoomFormError();
    const name = el.roomName.value.trim();
    const description = el.roomDescription.value.trim();
    if (name.length < 2) {
      showRoomFormError("Room name must be at least 2 characters long.");
      el.roomName.focus();
      return;
    }
    setLoading(el.roomSubmit, true, "Creating…");
    try {
      const payload = { name };
      if (description) payload.description = description;
      const created = await api("/rooms", { method: "POST", body: payload });
      replaceRoomEntry(created);
      closeRoomForm();
      toast(`Room #${created.name} created.`, "success");
      selectRoom(created.id);
    } catch (error) {
      if (!isExpiredSession(error)) showRoomFormError(errorMessage(error, "Could not create the room."));
    } finally {
      setLoading(el.roomSubmit, false);
    }
  }

  async function joinActiveRoom() {
    const room = state.activeRoom;
    if (!room || room.is_member) return;
    setLoading(el.joinRoomBtn, true, "Joining…");
    try {
      const joined = await api(`/rooms/${room.id}/join`, { method: "POST" });
      replaceRoomEntry(joined);
      state.activeRoomId = joined.id;
      state.activeRoom = joined;
      localStorage.setItem(LAST_ROOM_KEY, String(joined.id));
      state.members = [];
      state.membersLoaded = false;
      state.onlineUserIds = new Set();
      resetChatState();
      clearTypingResetTimer();
      clearReconnectTimer();
      state.reconnectAttempt = 0;
      renderRooms();
      renderRoomPanel();
      toast(`You joined #${joined.name}.`, "success");
      fetchMembers(joined.id);
      loadMessages({ initial: true });
      connectSocket(joined.id);
    } catch (error) {
      if (!isExpiredSession(error)) toast(errorMessage(error, "Could not join the room."), "error");
      if (error instanceof ApiError && error.status === 404) loadRooms();
    } finally {
      setLoading(el.joinRoomBtn, false);
    }
  }

  async function leaveActiveRoom() {
    const room = state.activeRoom;
    if (!room || !room.is_member) return;
    if (room.role === "owner") {
      toast("Room owners can't leave. Delete the room instead.", "info");
      return;
    }
    const ok = await confirmAction({
      title: `Leave #${room.name}?`,
      message:
        "You will stop receiving live messages and won't be able to read or send messages here until you join again.",
      confirmLabel: "Leave room",
      danger: true,
    });
    if (!ok) return;
    closeSocket();
    clearReconnectTimer();
    try {
      await api(`/rooms/${room.id}/leave`, { method: "POST" });
      const updated = {
        ...room,
        is_member: false,
        role: null,
        member_count: Math.max(0, Number(room.member_count) - 1),
      };
      state.rooms = state.rooms.map((item) => (item.id === updated.id ? updated : item));
      state.activeRoomId = updated.id;
      state.activeRoom = updated;
      state.members = [];
      state.membersLoaded = false;
      state.onlineUserIds = new Set();
      resetChatState();
      renderRooms();
      renderRoomPanel();
      fetchMembers(updated.id);
      toast(`You left #${room.name}.`, "info");
      loadRooms();
    } catch (error) {
      if (!isExpiredSession(error)) toast(errorMessage(error, "Could not leave the room."), "error");
      ensureSocketForActiveRoom();
    }
  }

  function removeActiveRoom(roomId, message) {
    state.rooms = state.rooms.filter((room) => room.id !== roomId);
    if (state.activeRoomId === roomId) {
      closeSocket();
      clearReconnectTimer();
      clearTypingResetTimer();
      state.activeRoomId = null;
      state.activeRoom = null;
      state.members = [];
      state.membersLoaded = false;
      state.onlineUserIds = new Set();
      resetChatState();
      localStorage.removeItem(LAST_ROOM_KEY);
      renderMembers();
      updateRoomActions();
    }
    renderRooms();
    if (!state.activeRoom) renderChatPlaceholder();
    if (message) toast(message, "info");
  }

  async function deleteActiveRoom() {
    const room = state.activeRoom;
    if (!room || room.role !== "owner") return;
    const ok = await confirmAction({
      title: `Delete #${room.name}?`,
      message:
        "This permanently removes the room, its memberships, and every message in its history. This cannot be undone.",
      confirmLabel: "Delete room",
      danger: true,
    });
    if (!ok) return;
    closeSocket();
    clearReconnectTimer();
    const roomId = room.id;
    try {
      await api(`/rooms/${roomId}`, { method: "DELETE" });
      removeActiveRoom(roomId, `Room #${room.name} was deleted.`);
      loadRooms();
    } catch (error) {
      if (!isExpiredSession(error)) toast(errorMessage(error, "Could not delete the room."), "error");
      const stillThere = await api(`/rooms/${roomId}`).catch(() => null);
      if (stillThere) ensureSocketForActiveRoom();
      else loadRooms();
    }
  }

  /* ------------------------------ Messages ------------------------------ */

  function setLoadOlderBusy(busy) {
    el.loadOlderBtn.disabled = busy;
    el.loadOlderBtn.textContent = busy ? "Loading…" : "Load earlier messages";
  }

  function autoResizeComposer() {
    const input = el.messageInput;
    if (!input) return;
    input.style.height = "auto";
    const next = Math.min(Math.max(input.scrollHeight + 2, 44), 140);
    input.style.height = `${next}px`;
  }

  function isNearBottom() {
    const box = el.messagesScroll;
    return box.scrollHeight - box.scrollTop - box.clientHeight < 96;
  }

  function scrollToBottom() {
    el.messagesScroll.scrollTop = el.messagesScroll.scrollHeight;
  }

  function dayKey(value) {
    const date = parseDate(value);
    if (!date) return "";
    return `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}`;
  }

  function dayLabel(value) {
    const date = parseDate(value);
    if (!date) return "";
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
    const day = new Date(date.getFullYear(), date.getMonth(), date.getDate());
    if (day.getTime() === today.getTime()) return "Today";
    if (day.getTime() === yesterday.getTime()) return "Yesterday";
    if (date.getFullYear() === now.getFullYear()) return dayFormatter.format(date);
    return dateFormatter.format(date);
  }

  function renderMessages() {
    el.messagesList.replaceChildren();
    const messages = state.messages;

    if (messages.length === 0) {
      if (state.historyLoading && !state.historyLoaded) {
        el.messagesEmpty.hidden = false;
        el.messagesEmptyText.textContent = "Loading messages…";
      } else if (state.historyError) {
        el.messagesEmpty.hidden = false;
        el.messagesEmptyText.textContent = "Couldn't load messages. Use refresh to try again.";
      } else if (state.historyLoaded) {
        el.messagesEmpty.hidden = false;
        el.messagesEmptyText.textContent = "No messages yet. Say hello!";
      } else {
        el.messagesEmpty.hidden = true;
      }
      return;
    }
    el.messagesEmpty.hidden = true;

    const fragment = document.createDocumentFragment();
    let lastDay = null;
    for (const message of messages) {
      const key = dayKey(message.created_at);
      if (key && key !== lastDay) {
        const divider = document.createElement("div");
        divider.className = "date-divider";
        const label = document.createElement("span");
        label.textContent = dayLabel(message.created_at);
        divider.append(label);
        fragment.append(divider);
        lastDay = key;
      }
      const own = Boolean(state.user && message.author.id === state.user.id);
      const article = document.createElement("article");
      article.className = `message${own ? " is-own" : ""}`;
      article.dataset.messageId = String(message.id);

      const body = document.createElement("div");
      body.className = "message-body";
      const meta = document.createElement("div");
      meta.className = "message-meta";
      const author = document.createElement("strong");
      author.textContent = own ? "You" : message.author.username;
      const time = document.createElement("time");
      const created = parseDate(message.created_at);
      time.dateTime = message.created_at;
      time.textContent = created ? timeFormatter.format(created) : "";
      time.title = formatDateTime(message.created_at);
      meta.append(author, time);

      const bubble = document.createElement("div");
      bubble.className = "message-bubble";
      bubble.textContent = message.content;
      body.append(meta, bubble);
      article.append(createAvatar(message.author), body);
      fragment.append(article);
    }
    el.messagesList.append(fragment);
  }

  async function loadMessages({ initial = false } = {}) {
    const room = state.activeRoom;
    if (!room || !room.is_member || !state.user) return;
    if (!initial && (state.historyLoading || !state.hasMoreMessages || !state.nextBeforeId)) return;

    const roomId = room.id;
    const seq = initial ? ++state.historySeq : state.historySeq;
    const beforeId = initial ? null : state.nextBeforeId;
    const hadHistory = state.historyLoaded;
    const nearBottomBefore = isNearBottom();
    const previousScrollHeight = el.messagesScroll.scrollHeight;
    const previousScrollTop = el.messagesScroll.scrollTop;

    state.historyLoading = true;
    if (initial) state.historyError = false;
    setLoadOlderBusy(true);
    if (initial && !hadHistory) renderMessages();

    try {
      const query = new URLSearchParams({ limit: "50" });
      if (!initial && beforeId) query.set("before_id", String(beforeId));
      const page = await api(`/rooms/${roomId}/messages?${query.toString()}`);
      if (seq !== state.historySeq || state.activeRoomId !== roomId) return;
      const items = Array.isArray(page && page.items) ? page.items : [];
      if (initial) {
        state.messages = items;
        state.historyLoaded = true;
        state.historyError = false;
      } else {
        const known = new Set(state.messages.map((message) => message.id));
        const older = items.filter((message) => !known.has(message.id));
        state.messages = [...older, ...state.messages];
      }
      state.hasMoreMessages = Boolean(page && page.has_more);
      state.nextBeforeId = page && page.next_before_id != null ? page.next_before_id : null;
      el.loadOlderBtn.hidden = !state.hasMoreMessages;
      renderMessages();
      if (initial) {
        if (!hadHistory || nearBottomBefore) scrollToBottom();
        else el.messagesScroll.scrollTop = previousScrollTop;
      } else {
        const grown = el.messagesScroll.scrollHeight - previousScrollHeight;
        el.messagesScroll.scrollTop = previousScrollTop + Math.max(0, grown);
      }
    } catch (error) {
      if (seq !== state.historySeq || state.activeRoomId !== roomId) return;
      if (isExpiredSession(error)) return;
      if (error instanceof ApiError && error.status === 404) {
        toast("That room no longer exists.", "error");
        loadRooms();
        return;
      }
      if (error instanceof ApiError && error.status === 403) {
        toast(errorMessage(error, "Join this room to read its messages."), "info");
        loadRooms();
        return;
      }
      state.historyError = true;
      if (!initial) toast(errorMessage(error, "Could not load earlier messages."), "error");
      renderMessages();
    } finally {
      if (seq === state.historySeq) {
        state.historyLoading = false;
        setLoadOlderBusy(false);
        if (state.historyError && state.messages.length === 0) renderMessages();
      }
    }
  }

  function addMessage(message) {
    if (!message || state.activeRoomId == null) return;
    if (message.room_id !== state.activeRoomId) return;
    if (state.messages.some((item) => item.id === message.id)) return;
    const nearBottom = isNearBottom();
    const own = Boolean(state.user && message.author && message.author.id === state.user.id);
    const watching = state.view === "chat" && !document.hidden;
    state.messages.push(message);
    state.historyLoaded = true;
    state.historyError = false;
    renderMessages();
    if (nearBottom || own) scrollToBottom();
    if (message.author && state.typingUsers.has(message.author.id)) removeTypingUser(message.author.id);
    if (!own && (!watching || !nearBottom)) bumpUnread();
  }

  function removeTypingUser(userId) {
    const entry = state.typingUsers.get(userId);
    if (entry && entry.timer) clearTimeout(entry.timer);
    if (state.typingUsers.delete(userId)) renderTypingIndicator();
  }

  function renderTypingIndicator() {
    const names = Array.from(state.typingUsers.values())
      .map((entry) => entry.username)
      .filter(Boolean);
    el.typingIndicator.textContent = "";
    if (!names.length) return;
    let text;
    if (names.length === 1) text = `${names[0]} is typing…`;
    else if (names.length === 2) text = `${names[0]} and ${names[1]} are typing…`;
    else text = `${names[0]}, ${names[1]} and ${names.length - 2} more are typing…`;
    el.typingIndicator.textContent = text;
  }

  function handleRemoteTyping(data) {
    if (!data || data.room_id !== state.activeRoomId) return;
    const user = data.user;
    if (!user || (state.user && user.id === state.user.id)) return;
    const existing = state.typingUsers.get(user.id);
    if (existing && existing.timer) clearTimeout(existing.timer);
    if (data.is_typing) {
      const timer = setTimeout(() => {
        state.typingUsers.delete(user.id);
        renderTypingIndicator();
      }, 5000);
      state.typingUsers.set(user.id, { username: user.username, timer });
    } else {
      state.typingUsers.delete(user.id);
    }
    renderTypingIndicator();
  }

  function stopLocalTyping() {
    clearTypingResetTimer();
    if (state.manualTypingSent) {
      state.manualTypingSent = false;
      sendWsEvent({ type: "typing", is_typing: false });
    }
  }

  function handleComposerInput() {
    autoResizeComposer();
    if (!socketIsOpen()) return;
    if (!el.messageInput.value.trim()) {
      stopLocalTyping();
      return;
    }
    if (!state.manualTypingSent) {
      state.manualTypingSent = true;
      sendWsEvent({ type: "typing", is_typing: true });
    }
    clearTypingResetTimer();
    state.typingResetTimer = setTimeout(() => {
      state.typingResetTimer = null;
      stopLocalTyping();
    }, 2200);
  }

  async function handleSendMessage(event) {
    event.preventDefault();
    const room = state.activeRoom;
    if (!room || !room.is_member || state.sendingMessage) return;
    const content = el.messageInput.value.trim();
    if (!content) {
      el.messageInput.focus();
      return;
    }
    if (content.length > MAX_MESSAGE_LENGTH) {
      toast("Messages can be at most 2000 characters.", "error");
      return;
    }
    stopLocalTyping();
    if (socketIsOpen() && state.wsRoomId === room.id) {
      el.messageInput.value = "";
      autoResizeComposer();
      sendWsEvent({ type: "message", content });
      el.messageInput.focus();
      return;
    }
    state.sendingMessage = true;
    setLoading(el.sendBtn, true);
    try {
      const message = await api(`/rooms/${room.id}/messages`, {
        method: "POST",
        body: { content },
      });
      el.messageInput.value = "";
      autoResizeComposer();
      addMessage(message);
      el.messageInput.focus();
    } catch (error) {
      if (!isExpiredSession(error)) toast(errorMessage(error, "Could not send your message."), "error");
    } finally {
      state.sendingMessage = false;
      setLoading(el.sendBtn, false);
    }
  }

  /* ------------------------------ WebSocket ------------------------------ */

  function updateWsStatus(kind, text) {
    el.wsStatus.classList.remove(
      "status-connected",
      "status-connecting",
      "status-reconnecting",
      "status-disconnected",
    );
    el.wsStatus.classList.add(`status-${kind}`);
    el.wsStatusText.textContent = text;
  }

  function socketIsOpen() {
    return Boolean(
      state.ws &&
        state.ws.readyState === WebSocket.OPEN &&
        state.wsRoomId === state.activeRoomId,
    );
  }

  function socketIsLive() {
    return Boolean(
      state.ws &&
        state.wsRoomId === state.activeRoomId &&
        (state.ws.readyState === WebSocket.OPEN || state.ws.readyState === WebSocket.CONNECTING),
    );
  }

  function clearReconnectTimer() {
    if (state.reconnectTimer) {
      clearTimeout(state.reconnectTimer);
      state.reconnectTimer = null;
    }
  }

  function sendWsEvent(event) {
    if (!socketIsOpen()) return false;
    try {
      state.ws.send(JSON.stringify(event));
      return true;
    } catch {
      return false;
    }
  }

  function closeSocket() {
    clearReconnectTimer();
    state.wsIntentionalClose = true;
    const socket = state.ws;
    state.ws = null;
    state.wsRoomId = null;
    state.wsHadOpen = false;
    if (socket) {
      socket.onopen = null;
      socket.onmessage = null;
      socket.onerror = null;
      socket.onclose = null;
      try {
        socket.close(1000, "Closing connection");
      } catch {
        /* already closed */
      }
    }
  }

  function connectSocket(roomId) {
    if (!state.token || !state.user) return;
    clearReconnectTimer();
    const previous = state.ws;
    state.wsIntentionalClose = false;
    if (previous) {
      previous.onopen = null;
      previous.onmessage = null;
      previous.onerror = null;
      previous.onclose = null;
      try {
        previous.close(1000, "Switching rooms");
      } catch {
        /* already closed */
      }
      state.ws = null;
    }

    const protocol = location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${protocol}//${location.host}${API_BASE}/ws/rooms/${roomId}`;
    let socket;
    try {
      // Tokens travel as a subprotocol pair rather than in the URL so they stay
      // out of access logs and browser history.
      socket = new WebSocket(url, ["bearer", state.token]);
    } catch {
      scheduleReconnect(roomId);
      return;
    }

    state.ws = socket;
    state.wsRoomId = roomId;
    state.wsHadOpen = false;
    if (state.activeRoomId === roomId) updateWsStatus("connecting", "Connecting…");

    socket.onopen = () => {
      if (state.ws !== socket) return;
      state.wsHadOpen = true;
      state.reconnectAttempt = 0;
      if (state.activeRoomId === roomId) updateWsStatus("connected", "Live");
    };

    socket.onmessage = (event) => {
      if (state.ws !== socket || typeof event.data !== "string") return;
      let payload;
      try {
        payload = JSON.parse(event.data);
      } catch {
        return;
      }
      if (!payload || typeof payload !== "object" || typeof payload.type !== "string") return;
      handleSocketEvent(payload.type, payload.data || {}, roomId);
    };

    socket.onerror = () => {
      /* An onclose event always follows; reconnect logic lives there. */
    };

    socket.onclose = (closeEvent) => {
      if (state.ws !== socket) return;
      state.ws = null;
      state.wsRoomId = null;
      state.wsHadOpen = false;
      handleSocketClosed(roomId, closeEvent);
    };
  }

  function handleSocketClosed(roomId, closeEvent) {
    if (state.wsIntentionalClose || state.activeRoomId !== roomId) return;
    const room = state.activeRoom;
    if (!room || !room.is_member) {
      updateWsStatus("disconnected", "Not connected");
      return;
    }
    const code = closeEvent && closeEvent.code;

    if (code === 4401) {
      expireSession();
      return;
    }
    if (code === 4403) {
      updateWsStatus("disconnected", "Access denied");
      toast("You don't have access to this room anymore.", "error");
      loadRooms();
      return;
    }
    if (code === 4404) {
      updateWsStatus("disconnected", "Room unavailable");
      loadRooms();
      return;
    }
    if (code === 4004) {
      removeActiveRoom(roomId, "The room was deleted by its owner.");
      loadRooms();
      return;
    }
    if (code === 4003) {
      updateWsStatus("disconnected", "Not connected");
      loadRooms();
      return;
    }
    scheduleReconnect(roomId);
  }

  function scheduleReconnect(roomId) {
    clearReconnectTimer();
    if (state.wsIntentionalClose || state.activeRoomId !== roomId) return;
    const room = state.activeRoom;
    if (!room || !room.is_member) {
      updateWsStatus("disconnected", "Not connected");
      return;
    }
    const attempt = state.reconnectAttempt;
    state.reconnectAttempt = Math.min(attempt + 1, 7);
    const delay = Math.min(1000 * 2 ** Math.min(attempt, 4), 12000) + Math.floor(Math.random() * 350);
    updateWsStatus("reconnecting", "Reconnecting…");
    state.reconnectTimer = setTimeout(async () => {
      state.reconnectTimer = null;
      if (state.activeRoomId !== roomId || !state.activeRoom || !state.activeRoom.is_member) return;
      let fresh;
      try {
        fresh = await api(`/rooms/${roomId}`);
      } catch (error) {
        if (isExpiredSession(error)) return;
        if (state.activeRoomId !== roomId) return;
        if (error instanceof ApiError && error.status === 404) {
          toast("That room no longer exists.", "error");
          await loadRooms();
          return;
        }
        if (error instanceof ApiError && error.status === 403) {
          await loadRooms();
          return;
        }
        scheduleReconnect(roomId);
        return;
      }
      if (state.activeRoomId !== roomId) return;
      replaceRoomEntry(fresh);
      state.activeRoom = fresh;
      if (!fresh.is_member) {
        closeSocket();
        resetChatState();
        renderRoomPanel();
        fetchMembers(roomId);
        return;
      }
      renderRoomPanel();
      loadMessages({ initial: true });
      fetchMembers(roomId);
      connectSocket(roomId);
    }, delay);
  }

  function applyOnlineUsers(users) {
    const next = new Set();
    if (Array.isArray(users)) {
      for (const user of users) {
        if (user && user.id != null) next.add(user.id);
      }
    }
    state.onlineUserIds = next;
    renderMembers();
  }

  function handleRoomUpdated(data) {
    if (!data || data.id == null) return;
    const room = state.rooms.find((item) => item.id === data.id);
    if (!room) return;
    const previousName = room.name;
    const previousDescription = room.description;
    if (data.name != null) room.name = data.name;
    if (Object.prototype.hasOwnProperty.call(data, "description")) {
      room.description = data.description;
    }
    if (data.updated_at) room.updated_at = data.updated_at;
    if (state.activeRoomId === room.id) {
      state.activeRoom = room;
      el.roomTitle.textContent = `#${room.name}`;
      el.roomDescriptionEl.textContent = room.description || "";
      el.roomDescriptionEl.hidden = !room.description;
      el.joinRoomName.textContent = `#${room.name}`;
    }
    renderRooms();
    if (room.name !== previousName) toast(`Room renamed to #${room.name}.`, "info");
    else if (room.description !== previousDescription) toast(`Details for #${room.name} were updated.`, "info");
  }

  function handleMemberJoined(data) {
    if (!data || data.room_id == null) return;
    const room = state.rooms.find((item) => item.id === data.room_id);
    if (room) {
      if (typeof data.member_count === "number") room.member_count = data.member_count;
      if (state.activeRoomId === room.id) {
        state.activeRoom = room;
        el.roomMemberCount.textContent = `${numberFormatter.format(Number(room.member_count) || 0)} ${
          Number(room.member_count) === 1 ? "member" : "members"
        }`;
        renderMembers();
      }
      renderRooms();
    }
    if (state.activeRoomId === data.room_id) fetchMembers(data.room_id);
    if (
      data.user &&
      state.activeRoomId === data.room_id &&
      state.user &&
      data.user.id !== state.user.id
    ) {
      toast(`${data.user.username} joined the room.`, "info");
    }
  }

  function handleMemberLeft(data) {
    if (!data || data.room_id == null) return;
    const room = state.rooms.find((item) => item.id === data.room_id);
    if (room) {
      if (typeof data.member_count === "number") room.member_count = data.member_count;
      if (state.activeRoomId === room.id) {
        state.activeRoom = room;
        el.roomMemberCount.textContent = `${numberFormatter.format(Number(room.member_count) || 0)} ${
          Number(room.member_count) === 1 ? "member" : "members"
        }`;
        if (data.user && state.typingUsers.has(data.user.id)) removeTypingUser(data.user.id);
        renderMembers();
      }
      renderRooms();
    }
    if (state.activeRoomId === data.room_id) fetchMembers(data.room_id);
    if (
      data.user &&
      state.activeRoomId === data.room_id &&
      state.user &&
      data.user.id !== state.user.id
    ) {
      toast(`${data.user.username} left the room.`, "info");
    }
  }

  function handleSocketError(data) {
    if (!data) return;
    const message = cleanMessage(data.message) || "The realtime connection reported an error.";
    toast(message, "error");
  }

  function handleSocketEvent(type, data, roomId) {
    if (state.activeRoomId !== roomId) return;
    switch (type) {
      case "connected":
        state.reconnectAttempt = 0;
        updateWsStatus("connected", "Live");
        el.wsStatus.hidden = false;
        applyOnlineUsers(data.online_users);
        break;
      case "presence":
        if (data.room_id === roomId) applyOnlineUsers(data.online_users);
        break;
      case "message":
        addMessage(data);
        break;
      case "typing":
        handleRemoteTyping(data);
        break;
      case "room_updated":
        handleRoomUpdated(data);
        break;
      case "room_deleted":
        if (data.room_id === roomId) {
          removeActiveRoom(roomId, "The room was deleted by its owner.");
          loadRooms();
        } else if (data.room_id != null) {
          state.rooms = state.rooms.filter((room) => room.id !== data.room_id);
          renderRooms();
        }
        break;
      case "member_joined":
        handleMemberJoined(data);
        break;
      case "member_left":
        handleMemberLeft(data);
        break;
      case "error":
        handleSocketError(data);
        break;
      case "pong":
      default:
        break;
    }
  }

  /* ---------------------------- Room helpers ----------------------------- */

  function showRoomFormError(message) {
    el.roomFormError.textContent = message;
    el.roomFormError.hidden = false;
  }

  function hideRoomFormError() {
    el.roomFormError.hidden = true;
    el.roomFormError.textContent = "";
  }

  function openRoomForm() {
    el.roomForm.hidden = false;
    hideRoomFormError();
    el.roomName.focus();
  }

  function closeRoomForm() {
    el.roomForm.hidden = true;
    el.roomForm.reset();
    hideRoomFormError();
  }

  async function refreshActiveRoom() {
    const room = state.activeRoom;
    if (!room) return;
    el.refreshRoomBtn.disabled = true;
    el.refreshRoomBtn.classList.add("is-spinning");
    try {
      const fresh = await api(`/rooms/${room.id}`);
      const wasMember = Boolean(state.activeRoom && state.activeRoom.is_member);
      if (state.activeRoomId !== room.id) return;
      replaceRoomEntry(fresh);
      state.activeRoom = fresh;
      renderRoomPanel();
      fetchMembers(fresh.id);
      if (fresh.is_member) {
        await loadMessages({ initial: true });
        if (!socketIsLive()) {
          state.reconnectAttempt = 0;
          connectSocket(fresh.id);
        }
      } else if (wasMember) {
        closeSocket();
        state.onlineUserIds = new Set();
        resetChatState();
        renderRoomPanel();
        fetchMembers(fresh.id);
      }
    } catch (error) {
      if (isExpiredSession(error)) return;
      if (error instanceof ApiError && error.status === 404) {
        toast("That room no longer exists.", "error");
        loadRooms();
      } else {
        toast(errorMessage(error, "Could not refresh the room."), "error");
      }
    } finally {
      el.refreshRoomBtn.disabled = false;
      el.refreshRoomBtn.classList.remove("is-spinning");
    }
  }

  /* ----------------------------- Event wiring ----------------------------- */

  function bindEvents() {
    for (const tab of el.authTabs) {
      tab.addEventListener("click", () => setAuthMode(tab.dataset.authTab));
    }
    el.loginForm.addEventListener("submit", handleLogin);
    el.registerForm.addEventListener("submit", handleRegister);
    el.logoutBtn.addEventListener("click", handleLogout);

    el.topbarBrand.addEventListener("click", (event) => {
      event.preventDefault();
      switchView("links");
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
    for (const tab of el.navTabs) {
      tab.addEventListener("click", () => switchView(tab.dataset.view));
    }

    // Links
    el.refreshLinksBtn.addEventListener("click", () => loadLinks());
    el.linkForm.addEventListener("submit", handleCreateLink);
    el.editLinkForm.addEventListener("submit", handleEditLink);
    el.deleteLinkBtn.addEventListener("click", () => {
      const link = state.modalLink;
      if (link) deleteLinkWithConfirm(link);
    });
    el.modalClose.addEventListener("click", () => el.linkDialog.close("cancel"));
    el.copyModalUrlBtn.addEventListener("click", () => {
      const link = state.modalLink;
      if (link) copyAndToast(link.short_url, "Short link copied.");
    });
    el.linkDialog.addEventListener("close", () => {
      state.modalCode = null;
      state.modalLink = null;
      state.modalInitial = null;
      state.modalStats = null;
      state.statsRequestSeq += 1;
      hideEditError();
    });
    enableBackdropClose(el.linkDialog);
    enableBackdropClose(el.confirmDialog);

    // Chat rooms
    el.newRoomBtn.addEventListener("click", () => {
      if (el.roomForm.hidden) openRoomForm();
      else closeRoomForm();
    });
    el.roomCancelBtn.addEventListener("click", closeRoomForm);
    el.roomForm.addEventListener("submit", handleCreateRoom);
    el.joinRoomBtn.addEventListener("click", joinActiveRoom);
    el.leaveRoomBtn.addEventListener("click", leaveActiveRoom);
    el.deleteRoomBtn.addEventListener("click", deleteActiveRoom);
    for (const button of el.mobileLeaveBtns) button.addEventListener("click", leaveActiveRoom);
    for (const button of el.mobileDeleteBtns) button.addEventListener("click", deleteActiveRoom);
    el.refreshRoomBtn.addEventListener("click", refreshActiveRoom);
    el.loadOlderBtn.addEventListener("click", () => loadMessages({ initial: false }));

    // Composer
    el.messageForm.addEventListener("submit", handleSendMessage);
    el.messageInput.addEventListener("input", handleComposerInput);
    el.messageInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        if (typeof el.messageForm.requestSubmit === "function") el.messageForm.requestSubmit();
        else el.messageForm.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
      }
    });

    window.addEventListener("online", () => {
      if (state.user && state.activeRoom && state.activeRoom.is_member && !socketIsLive() && !state.reconnectTimer) {
        ensureSocketForActiveRoom();
      }
    });
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && state.view === "chat" && state.activeRoom) resetUnread();
    });
    window.addEventListener("pagehide", () => {
      closeSocket();
    });
  }

  async function boot() {
    bindEvents();
    if (!state.token) {
      showAuthView();
      return;
    }
    try {
      const user = await api("/auth/me");
      await enterWorkspace(user);
    } catch (error) {
      if (error instanceof ApiError && error.status === 0) {
        showAuthView();
        showAuthError(errorMessage(error));
        return;
      }
      if (state.token) {
        state.token = null;
        localStorage.removeItem(TOKEN_KEY);
        resetSessionState();
      }
      showAuthView();
      setAuthMode("login");
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
