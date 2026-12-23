"use strict";
const byId = id => document.getElementById(id);
const write = (id, value) => { byId(id).textContent = value; };
const dateTime = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23"
});
const stamp = value => dateTime.format(new Date(value));
const minute = row => stamp(row.epochMinute * 60000).slice(11, 16);
const mib = bytes => Math.round(bytes / 1048576) + " MiB";
const count = row => row.success + row.rejected + row.failed;

function traffic(rows) {
  const sum = field => rows.reduce((total, row) => total + row[field], 0);
  const total = sum("success") + sum("rejected") + sum("failed");
  write("requests", total);
  write("errors", sum("failed"));
  write("rate", total ? (100 * sum("success") / total).toFixed(1) + "%" : "—");
  write("latency", total ? (sum("elapsedMicros") / total / 1000).toFixed(1) + " ms" : "—");
  const peak = Math.max(1, ...rows.map(count));
  const bars = document.createDocumentFragment();
  if (total) for (const row of rows) {
    const stack = document.createElement("div");
    stack.className = "stack";
    stack.dataset.label = minute(row) + " · " + count(row) + " 次\n成功 " + row.success
      + "\n请求被拒 " + row.rejected + "\n服务异常 " + row.failed;
    stack.setAttribute("role", "img");
    stack.setAttribute("aria-label", stack.dataset.label);
    if (count(row)) stack.tabIndex = 0;
    for (const [kind, value] of [["ok",row.success],["reject",row.rejected],["error",row.failed]]) {
      if (!value) continue;
      const part = document.createElement("i");
      part.className = kind;
      part.style.height = value * 100 / peak + "%";
      stack.append(part);
    }
    bars.append(stack);
  }
  byId("bars").replaceChildren(bars);
  byId("empty").hidden = total !== 0;
  write("first", minute(rows[0]));
  write("middle", minute(rows[15]));
  write("last", minute(rows.at(-1)));
}

function render(info) {
  const healthy = info.live && info.ready;
  write("overall", healthy ? "运行正常" : "需要检查");
  byId("overall").classList.toggle("bad", !healthy);
  for (const key of ["live","ready"]) {
    write(key, info[key] ? "UP" : "DOWN");
    byId(key).classList.toggle("bad", !info[key]);
  }
  write("version", info.version ? "v" + info.version : "开发版");
  write("buildType", info.buildNumber && info.buildNumber !== "local" ? "流水线构建" : "本地构建");
  write("number", info.buildNumber && info.buildNumber !== "local" ? "#" + info.buildNumber : "—");
  write("revision", info.revision && info.revision !== "local" ? info.revision.slice(0,12) : "未标记");
  write("built", info.builtAt ? stamp(info.builtAt) : "—");
  const s = info.uptimeSeconds;
  write("uptime", Math.floor(s/3600) + " 时 " + Math.floor(s%3600/60) + " 分 " + s%60 + " 秒");
  write("jdk", "Java " + info.javaVersion);
  const ratio = info.heapMax > 0 ? 100 * info.heapUsed / info.heapMax : null;
  byId("ring").style.setProperty("--used", (ratio || 0) + "%");
  write("percent", ratio == null ? "—" : ratio.toFixed(1) + "%");
  write("memory", mib(info.heapUsed));
  write("cap", info.heapMax > 0 ? "上限 " + mib(info.heapMax) : "上限未设置");
  write("threads", info.threads);
  traffic(info.minutes);
  write("updated", stamp(info.sampledAt).slice(11) + " 已更新");
}

let timer, reading;
function schedule() {
  clearTimeout(timer);
  const seconds = Number(byId("interval").value);
  if (seconds && !document.hidden && !byId("overview").hidden) timer = setTimeout(refresh, seconds * 1000);
}

async function refresh() {
  if (reading) return;
  reading = new AbortController();
  const timeout = setTimeout(() => reading.abort(), 8000);
  byId("refresh").disabled = true;
  try {
    const response = await fetch("/api/v1/overview", {cache:"no-store", signal:reading.signal});
    if (!response.ok) throw Error();
    render(await response.json());
    byId("panels").hidden = false;
    byId("failure").hidden = true;
  } catch {
    write("updated", "刷新失败");
    byId("failure").hidden = false;
    byId("panels").hidden = true;
  } finally {
    clearTimeout(timeout);
    reading = null;
    byId("refresh").disabled = false;
    schedule();
  }
}

function navigate() {
  const quote = location.hash === "#quote";
  byId("overview").hidden = quote;
  byId("quote").hidden = !quote;
  for (const link of ["overviewLink", "quoteLink"]) {
    if ((link === "quoteLink") === quote) byId(link).setAttribute("aria-current","page");
    else byId(link).removeAttribute("aria-current");
  }
  document.title = (quote ? "报价工作台" : "服务概览") + " · CloudOps";
  if (quote || document.hidden) clearTimeout(timer);
  else refresh();
}

const items = byId("items");
let quoting;
function changed() {
  if (quoting) quoting.abort();
  quoting = null;
  byId("submit").disabled = false;
  write("amount", "—");
  write("pieces", "请填写商品明细");
  byId("problem").hidden = true;
  for (const input of items.querySelectorAll("[aria-invalid]")) input.removeAttribute("aria-invalid");
  write("count", items.childElementCount + " / 100 行");
  byId("add").disabled = items.childElementCount >= 100;
  byId("sample").disabled = items.childElementCount !== 1 ||
    [...items.querySelectorAll("input")].some(input => input.value !== input.defaultValue);
}

function add(sku="", price="", quantity="1") {
  const row = byId("item").content.firstElementChild.cloneNode(true);
  const inputs = row.querySelectorAll("input");
  [sku,price,quantity].forEach((v,i) => { inputs[i].value = v; });
  row.querySelector("button").onclick = () => {
    row.remove();
    if (!items.childElementCount) add();
    changed();
  };
  items.append(row);
  changed();
}
function problem(message) {
  write("problem", message);
  byId("problem").hidden = false;
}

function readItems() {
  const lines = [], skus = new Set();
  let total = 0n;
  for (const row of items.children) {
    const [sku,price,qty] = row.querySelectorAll("input");
    function invalid(input, reason) {
      problem("第 " + (lines.length + 1) + " 行，" + reason);
      input.setAttribute("aria-invalid","true");
      input.focus();
      return null;
    }
    if (!sku.value || sku.value.trim() !== sku.value) return invalid(sku,"请填写商品编码，首尾不能有空格。");
    if (skus.has(sku.value)) return invalid(sku,"商品编码重复，请合并数量或更换编码。");
    if (!/^\d{1,14}(\.\d{1,2})?$/.test(price.value)) return invalid(price,"请输入非负单价，最多两位小数。");
    if (!/^\d{1,10}$/.test(qty.value) || +qty.value < 1 || +qty.value > 2147483647)
      return invalid(qty,"数量应为 1 至 2147483647 的整数。");
    const [whole, fraction=""] = price.value.split(".");
    const fen = BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0"));
    total += fen * BigInt(qty.value);
    if (total > BigInt(Number.MAX_SAFE_INTEGER)) return invalid(price,"金额超出网页精确计算范围，请调低单价或数量。");
    skus.add(sku.value);
    lines.push({sku:sku.value, unitPriceFen:Number(fen), quantity:Number(qty.value)});
  }
  return lines;
}

byId("form").onsubmit = async event => {
  event.preventDefault();
  if (quoting) return;
  changed();
  const lines = readItems();
  if (!lines) return;
  const controller = new AbortController();
  quoting = controller;
  const timeout = setTimeout(() => controller.abort(), 8000);
  byId("submit").disabled = true;
  write("pieces","正在计算…");
  try {
    const response = await fetch("/api/v1/orders/quote", {method:"POST",
      headers:{"Content-Type":"application/json"},body:JSON.stringify({items:lines}),signal:controller.signal});
    if (!response.ok) throw Error(response.status === 400 ? "invalid" : "unavailable");
    const result = await response.json();
    if (controller !== quoting) return;
    if (!Number.isSafeInteger(result.totalFen) || !Number.isSafeInteger(result.totalQuantity)) throw Error();
    const cents = BigInt(result.totalFen);
    write("amount","¥ " + (cents/100n).toLocaleString("zh-CN") + "." + String(cents%100n).padStart(2,"0"));
    write("pieces",lines.length + " 种商品，共 " + result.totalQuantity + " 件");
  } catch (err) {
    if (controller !== quoting) return;
    write("pieces","未取得报价");
    problem(err.message === "invalid" ? "服务拒绝了输入，请核对明细。" : "无法取得报价，请检查服务后重试。");
  } finally {
    clearTimeout(timeout);
    if (controller === quoting) {
      quoting = null;
      byId("submit").disabled = false;
    }
  }
};
byId("sample").onclick = () => { items.replaceChildren(); add("A","12.99","2"); add("B","0.01","3"); };
byId("add").onclick = () => { add(); items.lastElementChild.querySelector("input").focus(); };
items.oninput = changed;
byId("interval").onchange = schedule;
byId("refresh").onclick = refresh;
window.onhashchange = navigate;
document.onvisibilitychange = navigate;
add();
navigate();
