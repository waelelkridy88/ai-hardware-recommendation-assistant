// Mock store page and chat widget (Phase 6, step B). Plain JavaScript, no build step.
//
// Safety rule: every text from the server (model text included) is set with textContent,
// never innerHTML, so a message can never inject HTML or scripts into the page.

"use strict";

const UI = {
  en: {
    welcome: "Hello! Tell me what you will use the computer for and your budget, and I'll suggest suitable laptops or desktops from our store.",
    reading: "Reading your message…",
    pending: "Writing why it fits…",
    best: "Best match",
    over: (aed) => `${aed} AED over your budget`,
    view: "View in store",
    currency: "AED",
    busy: "I'm still answering your previous message.",
    failed: "The assistant is not reachable. Please check that the server is running and try again.",
    seconds: (s) => `${s} s`,
    askMe: "You can ask me about these computers, for example: why the first one and not the second?",
    meets: (n) => `Meets ${n} of 4 recommended specs`,
  },
  ar: {
    reading: "جاري قراءة رسالتك…",
    pending: "جاري كتابة سبب الاختيار…",
    best: "الأنسب لك",
    over: (aed) => `أعلى من ميزانيتك بـ ${aed} درهم`,
    view: "عرض في المتجر",
    currency: "درهم",
    busy: "ما زلت أجيب على رسالتك السابقة.",
    failed: "تعذر الوصول إلى المساعد. يرجى التأكد من تشغيل الخادم والمحاولة مرة أخرى.",
    seconds: (s) => `${s} ث`,
    askMe: "يمكنك أن تسألني عن هذه الأجهزة، مثلاً: لماذا الأول وليس الثاني؟",
    meets: (n) => `يحقق ${n} من 4 مواصفات موصى بها`,
  },
};
const WELCOME_AR = "أهلاً! أخبرني لماذا ستستخدم الجهاز وما هي ميزانيتك، وسأقترح عليك أجهزة لابتوب أو كمبيوتر مكتبي مناسبة من متجرنا.";
const ARABIC = /[\u0600-\u06FF]/;

const $ = (id) => document.getElementById(id);
// In an Arabic sentence the browser shows "16 GB RAM" as "GB RAM 16". Invisible isolate marks
// (U+2066, U+2069) keep a number and its unit in reading order. The words are unchanged.
const keepUnits = (text) => (ARABIC.test(text)
  ? String(text).replace(/\d[\d.,]*\s?(?:GB|TB|kg)\b(?:\s(?:SSD|RAM)\b)?/g, "\u2066$&\u2069") : text);
const el = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = keepUnits(text);
  return node;
};
const money = (value) => Number(value).toLocaleString("en-US", { maximumFractionDigits: 2 });
const storage = (gb) => (gb >= 1024 ? `${gb / 1024} TB` : `${gb} GB`) + " SSD";
const specLine = (p) => `${p.cpu} · ${p.ram_gb} GB RAM · ${storage(p.storage_gb)} · ${p.gpu}`;

// ---------- Store page ----------

let catalog = [];

async function loadCatalog() {
  try {
    const response = await fetch("/api/products");
    if (!response.ok) throw new Error(response.status);
    catalog = await response.json();
    $("catalog-status").hidden = true;
    renderGrid("all");
  } catch {
    $("catalog-status").textContent = "The product catalog could not be loaded. Is the database running?";
  }
}

function renderGrid(filter) {
  const grid = $("grid");
  grid.replaceChildren();
  for (const p of catalog) {
    if (filter !== "all" && p.type !== filter) continue;
    const card = el("article", "product");
    card.id = `product-${p.code}`;
    const img = el("img");
    img.src = p.image;
    img.alt = "";
    img.loading = "lazy";
    card.append(img, el("h2", null, p.name), el("p", "specs", specLine(p)));
    if (p.screen_inches) card.append(el("p", "specs", `${p.screen_inches}-inch` + (p.weight_kg ? ` · ${p.weight_kg} kg` : "")));
    card.append(el("span", p.in_stock ? "badge in" : "badge out", p.in_stock ? "In stock" : "Out of stock"));
    card.append(el("p", "price", `${money(p.price_aed)} AED`));
    grid.append(card);
  }
}

document.querySelectorAll(".filters button").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll(".filters button").forEach((b) => b.classList.toggle("active", b === button));
    renderGrid(button.dataset.filter);
  });
});

function showInStore(code) {
  let card = $(`product-${code}`);
  if (!card) {   // hidden by a filter: show all products first
    document.querySelector('.filters button[data-filter="all"]').click();
    card = $(`product-${code}`);
  }
  if (!card) return;
  card.scrollIntoView({ behavior: "smooth", block: "center" });
  card.classList.add("highlight");
  setTimeout(() => card.classList.remove("highlight"), 2500);
}

// ---------- Chat ----------

// The session id lives only in this page. After a reload the chat starts fresh: a stored id
// would continue a conversation whose messages the customer can no longer see.
let sessionId = null;
let language = "en";
let waiting = false;

function scrollDown() {
  const box = $("messages");
  box.scrollTop = box.scrollHeight;
}

function bubble(kind, text, lang) {
  const node = el("div", `bubble ${kind}`, text);
  if (lang) {
    node.lang = lang;
    node.dir = lang === "ar" ? "rtl" : "ltr";
  } else {
    node.dir = "auto";
  }
  $("messages").append(node);
  scrollDown();
  return node;
}

function welcome() {
  $("messages").replaceChildren();
  bubble("assistant", UI.en.welcome, "en");
  bubble("assistant", WELCOME_AR, "ar");
}

async function newSession() {
  const response = await fetch("/api/chat/new", { method: "POST" });
  if (!response.ok) throw new Error(`new chat: ${response.status}`);
  sessionId = (await response.json()).session_id;
  return sessionId;
}

function typingIndicator(lang) {
  const node = el("div", "typing");
  node.dir = lang === "ar" ? "rtl" : "ltr";
  const dots = el("span", "dots");
  dots.append(el("span"), el("span"), el("span"));
  const label = el("span", null, UI[lang].reading);
  const clock = el("span");
  node.append(dots, label, clock);
  $("messages").append(node);
  scrollDown();
  const start = Date.now();
  const timer = setInterval(() => { clock.textContent = UI[lang].seconds(Math.round((Date.now() - start) / 1000)); }, 1000);
  return { remove() { clearInterval(timer); node.remove(); } };
}

function recommendations(event) {
  const t = UI[event.language];
  const wrap = el("div", "recs");
  wrap.dir = event.language === "ar" ? "rtl" : "ltr";
  wrap.lang = event.language;
  const intro = el("div", "bubble assistant", event.summary);
  intro.dir = wrap.dir;
  for (const note of event.notes) intro.append(el("div", "note", note));
  wrap.append(intro);

  event.items.forEach((item, index) => {
    const card = el("article", index === 0 && !event.more ? "rec top" : "rec");
    const head = el("div", "rec-head");
    const name = el("strong", null, item.name);
    name.dir = "ltr";          // product names are Latin, even in an Arabic reply
    head.append(name, el("span", "price", `${money(item.price_aed)} ${t.currency}`));
    const specs = el("p", "specs", specLine(item));
    specs.dir = "ltr";
    const labels = el("div", "labels");
    if (index === 0 && !event.more) labels.append(el("span", "label", t.best));
    labels.append(el("span", "label", t.meets(item.fit_score)));
    if (item.over_budget_by_aed) labels.append(el("span", "label over", t.over(money(item.over_budget_by_aed))));
    const why = el("p", item.why ? "why" : "why pending", item.why || t.pending);
    why.dataset.code = item.code;
    const link = el("a", null, t.view);
    link.href = `#product-${item.code}`;
    link.addEventListener("click", (e) => { e.preventDefault(); showInStore(item.code); });
    card.append(head, specs, labels, why, link);
    wrap.append(card);
  });
  if (event.items.length > 1) wrap.append(el("p", "ask-me", t.askMe));
  $("messages").append(wrap);
  scrollDown();
}

function fillExplanation(event) {
  const why = $("messages").querySelector(`.why[data-code="${CSS.escape(event.code)}"]`);
  if (!why) return;
  why.textContent = keepUnits(event.why);
  why.className = "why";
  why.dataset.source = event.source;   // "llm" or "template", visible in the developer tools
}

function handle(event) {
  switch (event.type) {
    case "reply":
      language = event.language;
      if (event.restarted) welcome();
      if (event.text) bubble("assistant", event.text, event.language);
      break;
    case "products":
      recommendations(event);
      break;
    case "explanation":
      fillExplanation(event);
      break;
    case "error":
      bubble("error", event.text, event.language);
      break;
    case "done":
      console.info("timings", event.timings);
      break;
  }
}

// Reads the server-sent events of one response as they arrive.
async function readEvents(response, onEvent) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let end;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      const data = block.split("\n").find((line) => line.startsWith("data: "));
      if (data) onEvent(JSON.parse(data.slice(6)));
    }
  }
}

async function post(message) {
  return fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, message }),
  });
}

async function send(message) {
  const lang = ARABIC.test(message) ? "ar" : language;
  bubble("customer", message);
  const typing = typingIndicator(lang);
  setWaiting(true);
  try {
    if (!sessionId) await newSession();
    let response = await post(message);
    if (response.status === 404) {   // the server restarted and forgot the conversation
      await newSession();
      response = await post(message);
    }
    if (response.status === 409) {
      bubble("error", UI[lang].busy, lang);
    } else if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      bubble("error", typeof body.detail === "string" ? body.detail : UI[lang].failed, lang);
    } else {
      await readEvents(response, (event) => {
        if (event.type === "reply" || event.type === "error") typing.remove();
        handle(event);
      });
    }
  } catch (error) {
    console.error(error);
    bubble("error", UI[lang].failed, lang);
  } finally {
    typing.remove();
    setWaiting(false);
  }
}

function setWaiting(value) {
  waiting = value;
  $("chat-send").disabled = value;
  if (!value) $("chat-input").focus();
}

$("chat-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const input = $("chat-input");
  const message = input.value.trim();
  if (!message || waiting) return;
  input.value = "";
  send(message);
});

$("chat-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {   // Enter sends; Shift+Enter adds a line
    e.preventDefault();
    $("chat-form").requestSubmit();
  }
});

$("chat-new").addEventListener("click", async () => {
  if (waiting) return;
  try {
    await newSession();
    language = "en";
    welcome();
  } catch (error) {
    console.error(error);
    bubble("error", UI.en.failed, "en");
  }
});

$("chat-open").addEventListener("click", () => {
  $("chat").hidden = false;
  $("chat-open").hidden = true;
  if (!$("messages").childElementCount) welcome();
  $("chat-input").focus();
});

$("chat-close").addEventListener("click", () => {
  $("chat").hidden = true;
  $("chat-open").hidden = false;
});

loadCatalog();
