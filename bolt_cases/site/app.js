"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const app = $("#app");

const state = { token: null, me: null, cases: [], clientId: "", view: "cases", caseKey: null, busy: false };

// ---------- Утилиты ----------
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (n) => (n < 0 ? "-$" : "$") + Math.abs(Math.round(n)).toLocaleString("ru-RU").replace(/[  ]/g, " ");
const pct = (n) => (n >= 10 ? n.toFixed(1) : n >= 1 ? n.toFixed(2) : n.toFixed(2)) + "%";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function tier(value, price) {
  const r = value / price;
  if (r < 1) return "var(--gray)";
  if (r < 2) return "var(--green)";
  if (r < 5) return "var(--blue)";
  if (r < 10) return "var(--purple)";
  return "var(--gold)";
}

function toast(text, isErr = false) {
  const box = $("#toasts");
  const t = document.createElement("div");
  t.className = "toast" + (isErr ? " err" : "");
  t.textContent = text;
  box.appendChild(t);
  setTimeout(() => t.remove(), 3500);
}

async function api(path, body) {
  const headers = {};
  if (state.token) headers["Authorization"] = "Bearer " + state.token;
  const opts = body === undefined ? { headers } : {
    method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  let res;
  try {
    res = await fetch(path, opts);
  } catch (e) {
    throw new Error("Нет связи с ботом");
  }
  const data = await res.json().catch(() => ({}));
  if (res.status === 401) {
    logout(false);
    throw new Error(data.error || "Нужен вход");
  }
  if (!res.ok) throw new Error(data.error || "Ошибка " + res.status);
  return data;
}

// ---------- Вход через Discord (implicit grant) ----------
function loadToken() {
  const hash = new URLSearchParams(location.hash.replace(/^#/, ""));
  if (hash.get("access_token")) {
    const exp = Date.now() + (parseInt(hash.get("expires_in") || "3600", 10) - 60) * 1000;
    localStorage.setItem("token", hash.get("access_token"));
    localStorage.setItem("token_exp", String(exp));
    history.replaceState(null, "", location.pathname);
  }
  const token = localStorage.getItem("token");
  const exp = parseInt(localStorage.getItem("token_exp") || "0", 10);
  if (token && exp > Date.now()) state.token = token;
  else { localStorage.removeItem("token"); localStorage.removeItem("token_exp"); }
}

function loginUrl() {
  const p = new URLSearchParams({
    client_id: state.clientId, response_type: "token", scope: "identify",
    redirect_uri: location.origin + "/",
  });
  return "https://discord.com/oauth2/authorize?" + p.toString();
}

function logout(reload = true) {
  state.token = null; state.me = null;
  localStorage.removeItem("token"); localStorage.removeItem("token_exp");
  if (reload) location.reload(); else renderLogin();
}

// ---------- Отрисовка ----------
function setBalance(n, bump = true) {
  const b = $("#balance");
  b.textContent = money(n);
  if (bump) { b.classList.remove("bump"); void b.offsetWidth; b.classList.add("bump"); }
}

function applyMe(me, bump = true) {
  state.me = me;
  setBalance(me.balance, bump);
}

function renderLogin() {
  $("#top").hidden = true;
  app.innerHTML = `
    <section class="login">
      <h1>Кейсы</h1>
      <p>Открывай кейсы и выигрывай деньги, Nitro, TG Premium и TG Stars. Всё виртуально. Баланс общий с Discord-ботом.</p>
      ${state.clientId
        ? `<a href="${esc(loginUrl())}"><button class="primary">Войти через Discord</button></a>`
        : `<p>Не удалось получить настройки входа.</p>`}
    </section>`;
}

function renderCases() {
  app.innerHTML = `
    <h1>Кейсы</h1>
    <p class="sub">Шанс каждого приза показан на странице кейса. Возврат игроку в среднем 93–95%.</p>
    <div class="grid">
      ${state.cases.map((c) => {
        const top = c.prizes[c.prizes.length - 1];
        return `
        <div class="case" data-key="${esc(c.key)}" style="--c:${tier(top.value, c.price)}">
          <div class="name">${esc(c.name)}</div>
          <div class="price">${money(c.price)}</div>
          <div class="meta">Возврат ${c.rtp}%</div>
          <div class="best">Максимум: <b>${esc(top.title)}</b></div>
        </div>`;
      }).join("")}
    </div>`;
  app.querySelectorAll(".case").forEach((el) => {
    el.onclick = () => { state.view = "case"; state.caseKey = el.dataset.key; render(); };
  });
}

function tileHtml(p, price, win = false) {
  return `<div class="tile${win ? " win" : ""}" style="--c:${tier(p.value, price)}">
    <div class="t">${esc(p.title)}</div>
    <div class="v">${p.kind === "cash" ? "Деньги" : money(p.value)}</div>
  </div>`;
}

function pickRandom(c) {
  let r = Math.random() * 100;
  for (const p of c.prizes) { r -= p.chance; if (r <= 0) return p; }
  return c.prizes[0];
}

function renderCase() {
  const c = state.cases.find((x) => x.key === state.caseKey);
  if (!c) { state.view = "cases"; return render(); }
  const preview = Array.from({ length: 40 }, () => tileHtml(pickRandom(c), c.price)).join("");
  app.innerHTML = `
    <button class="back" id="back">← Все кейсы</button>
    <div class="casehead">
      <div><h1>${esc(c.name)}</h1><div class="badge">Цена ${money(c.price)} · возврат ${c.rtp}%</div></div>
    </div>
    <div class="roulette"><div class="marker"></div><div class="track" id="track">${preview}</div></div>
    <div class="actions">
      <button class="primary" id="open">Открыть за ${money(c.price)}</button>
      <span class="note" id="note"></span>
    </div>
    <h2>Что внутри</h2>
    <div class="prizes">
      ${c.prizes.map((p) => `
        <div class="prize" style="--c:${tier(p.value, c.price)}">
          <div class="t">${esc(p.title)}</div>
          <div class="row"><span>${p.kind === "cash" ? "Деньги" : money(p.value)}</span><span>${pct(p.chance)}</span></div>
        </div>`).join("")}
    </div>`;
  $("#back").onclick = () => { state.view = "cases"; render(); };
  $("#open").onclick = () => openCase(c);
  updateOpenButton(c);
}

function updateOpenButton(c) {
  const btn = $("#open"), note = $("#note");
  if (!btn) return;
  const enough = state.me.balance >= c.price;
  btn.disabled = state.busy || !enough;
  note.textContent = enough ? "" : "Не хватает денег. Баланс пополняет владелец, ещё можно зарабатывать командой /work в Discord.";
}

async function openCase(c) {
  if (state.busy) return;
  state.busy = true; updateOpenButton(c);
  let res;
  try {
    res = await api("/api/open", { case: c.key });
  } catch (e) {
    toast(e.message, true);
    state.busy = false; updateOpenButton(c);
    return;
  }

  // Рулетка: призы из кейса по шансам, победитель на фиксированной позиции
  const N = 64, WIN = 52, STEP = 160;
  const win = c.prizes.find((p) => p.name === res.prize.name && p.value === res.prize.value) || res.prize;
  const tiles = Array.from({ length: N }, (_, i) => (i === WIN ? win : pickRandom(c)));
  const track = $("#track");
  track.style.transition = "none";
  track.style.transform = "translateX(0)";
  track.innerHTML = tiles.map((p, i) => tileHtml(p, c.price, i === WIN)).join("");
  void track.offsetWidth;

  const box = track.parentElement.getBoundingClientRect().width;
  const jitter = (Math.random() - 0.5) * 100;
  const target = -(WIN * STEP + 75) + box / 2 + jitter;
  track.style.transition = "transform 6.2s cubic-bezier(.08,.55,.05,1)";
  track.style.transform = `translateX(${target}px)`;
  await sleep(6400);

  applyMe(res.me);
  state.busy = false;
  if (state.view === "case") updateOpenButton(c);
  showResult(c, res);
}

function showResult(c, res) {
  const p = res.prize, net = p.value - c.price;
  const color = tier(p.value, c.price);
  const ov = $("#overlay");
  ov.hidden = false;
  ov.innerHTML = `
    <div class="modal" style="--c:${color}">
      <div class="label">Выпало</div>
      <div class="big">${esc(p.title)}</div>
      <div class="info">${p.kind === "cash" ? "Деньги зачислены на баланс" : "Предмет в инвентаре · " + money(p.value)}</div>
      <div class="info">Шанс выпадения ${pct(res.chance)}</div>
      <div class="net ${net >= 0 ? "up" : "down"}">Итог кейса: ${net > 0 ? "+" : ""}${money(net)}</div>
      <div class="btns">
        ${p.kind === "item" ? `<button class="secondary" id="sell">Продать за ${money(p.value)}</button>` : ""}
        <button class="primary" id="again">Открыть ещё</button>
        <button class="ghost" id="close">Закрыть</button>
      </div>
    </div>`;
  const close = () => { ov.hidden = true; ov.innerHTML = ""; };
  $("#close").onclick = close;
  $("#again").onclick = () => { close(); if (state.view === "case") openCase(c); };
  const sell = $("#sell");
  if (sell) sell.onclick = async () => {
    sell.disabled = true;
    try {
      const r = await api("/api/sell", { name: p.name });
      applyMe(r.me); toast("Продано за " + money(r.sold));
      sell.remove();
    } catch (e) { toast(e.message, true); sell.disabled = false; }
  };
  ov.onclick = (e) => { if (e.target === ov) close(); };
}

function renderInv() {
  const me = state.me;
  app.innerHTML = `
    <div class="invhead">
      <div><h1>Инвентарь</h1><p class="sub" style="margin:0">Предметы можно продать за их стоимость.</p></div>
      ${me.inventory.length ? `<button class="primary" id="sellall">Продать всё за ${money(me.inv_value)}</button>` : ""}
    </div>
    <div class="stats">
      <div class="stat"><div class="k">Баланс</div><div class="n">${money(me.balance)}</div></div>
      <div class="stat"><div class="k">Стоимость инвентаря</div><div class="n">${money(me.inv_value)}</div></div>
      <div class="stat"><div class="k">Кейсов открыто</div><div class="n">${me.stats.opened}</div></div>
      <div class="stat"><div class="k">Итог по кейсам</div><div class="n">${(me.stats.won - me.stats.spent > 0 ? "+" : "") + money(me.stats.won - me.stats.spent)}</div></div>
    </div>
    ${me.inventory.length ? `<div class="items">
      ${me.inventory.map((it) => `
        <div class="item" style="--c:${tier(it.value, 10)}">
          <div><div class="t">${esc(it.name)}</div><div class="m">x${it.count} · ${money(it.value)} за штуку</div></div>
          <div class="sp">
            <button class="secondary" data-sell="${esc(it.name)}">Продать 1</button>
            ${it.count > 1 ? `<button class="ghost" data-sellall="${esc(it.name)}">Продать все</button>` : ""}
          </div>
        </div>`).join("")}
    </div>` : `<div class="empty">Пусто. Предметы выпадают из кейсов.</div>`}`;

  const sellAll = $("#sellall");
  if (sellAll) sellAll.onclick = async () => {
    try { const r = await api("/api/sell_all", {}); applyMe(r.me); toast("Продано за " + money(r.sold)); render(); }
    catch (e) { toast(e.message, true); }
  };
  app.querySelectorAll("[data-sell]").forEach((b) => b.onclick = async () => {
    try { const r = await api("/api/sell", { name: b.dataset.sell }); applyMe(r.me); toast("Продано за " + money(r.sold)); render(); }
    catch (e) { toast(e.message, true); }
  });
  app.querySelectorAll("[data-sellall]").forEach((b) => b.onclick = async () => {
    try { const r = await api("/api/sell", { name: b.dataset.sellall, all: true }); applyMe(r.me); toast("Продано за " + money(r.sold)); render(); }
    catch (e) { toast(e.message, true); }
  });
}

function render() {
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.view === (state.view === "inv" ? "inv" : "cases")));
  if (state.view === "inv") renderInv();
  else if (state.view === "case") renderCase();
  else renderCases();
}

// ---------- Запуск ----------
async function init() {
  loadToken();
  try {
    const cfg = await api("/api/config");
    state.cases = cfg.cases; state.clientId = cfg.client_id;
  } catch (e) {
    app.innerHTML = `<div class="empty">${esc(e.message)}</div>`;
    return;
  }
  if (!state.token) return renderLogin();
  try {
    applyMe(await api("/api/me"), false);
  } catch (e) {
    if (!state.token) return;   // уже показан экран входа
    app.innerHTML = `<div class="empty">${esc(e.message)}</div>`;
    return;
  }
  $("#top").hidden = false;
  $("#avatar").src = state.me.avatar;
  $("#uname").textContent = state.me.name;
  $("#logout").onclick = () => logout();
  document.querySelectorAll(".tab").forEach((t) => t.onclick = () => {
    if (state.busy) return;
    state.view = t.dataset.view; render();
  });
  render();
}

init();
