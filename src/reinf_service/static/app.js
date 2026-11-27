const state = { events: [], allEvents: [], batches: [], pipeline: null, eventDetail: null, editingEvent: null, monitor: null, importEventIds: [], importBatches: [], listView: null, listRows: [], health: null, pendingPayload: null, pendingEventType: null, auth: null, csrf: null };
const eventTypeByView = {r4010:"R-4010",r4020:"R-4020"};
const roleNames = {admin:"Administrador",operator:"Operador",viewer:"Visualizador"};
const subtitles = {dashboard:"Mensageria da EFD-Reinf da PGE-RJ: importe, envie e acompanhe os eventos.",pipeline:"O que falta fazer, etapa por etapa, até o recibo da Receita.","list-r1000":"Pesquise os eventos ou crie um novo.","list-r2010":"Pesquise os eventos ou crie um novo.","list-r2020":"Pesquise os eventos ou crie um novo.","list-r4010":"Pesquise os eventos ou crie um novo.","list-r4020":"Pesquise os eventos ou crie um novo.","list-r4099":"Pesquise os eventos ou crie um novo.","list-r9000":"Pesquise as exclusões enviadas.",r2010:"Notas fiscais de serviços contratados, com a retenção de 11%.",r2020:"Notas fiscais de serviços prestados, com a retenção sofrida.",monitor:"Rejeições, lotes com erro e falhas de comunicação com a Receita.",r1000:"Cadastro do contribuinte, pré-requisito dos demais eventos.",r4010:"Pagamentos e créditos a pessoas físicas.",r4020:"Pagamentos e créditos a pessoas jurídicas.",r4099:"Fechamento ou reabertura da série R-4000 por competência.",import:"Importe, valide e envie os eventos numa tela só.",events:"Eventos gerados, assinatura e criação de lotes.",batches:"Protocolos, recibos e retornos da Receita.",settings:"Empresa, certificado A1, usuários e auditoria."};
const titles = {dashboard:"Bem-vindo ao Reinf Flow",pipeline:"Pendências","list-r1000":"R-1000 · Contribuinte","list-r2010":"R-2010 · Serviços tomados","list-r2020":"R-2020 · Serviços prestados","list-r4010":"R-4010 · Pessoa física","list-r4020":"R-4020 · Pessoa jurídica","list-r4099":"R-4099 · Fechamento","list-r9000":"R-9000 · Exclusões",r2010:"R-2010 · Novo evento de serviços tomados",r2020:"R-2020 · Novo evento de serviços prestados",monitor:"Monitor de falhas",r1000:"R-1000 · Informações do contribuinte",r4010:"R-4010 · Beneficiário pessoa física",r4020:"R-4020 · Beneficiário pessoa jurídica",r4099:"R-4099 · Fechamento e reabertura",import:"Importar e enviar",events:"Eventos e XMLs",batches:"Lotes e recibos",settings:"Administração"};
const statusNames = {draft:"Rascunho",generated:"Aguardando assinatura",signed:"Assinado",queued:"Na fila",batched:"Em lote",submitted:"Transmitido",processing:"Processando",accepted:"Aceito",rejected:"Rejeitado",technical_error:"Erro técnico",created:"Criado",processed:"Processado",partial:"ERRO",active:"Ativo"};

const $ = (selector, root=document) => root.querySelector(selector);
const $$ = (selector, root=document) => [...root.querySelectorAll(selector)];
const clean = value => value === "" || value == null ? undefined : value;

const fieldNames = {period:"competência", gross_amount:"valor bruto", base_amount:"base da retenção", retention_amount:"valor retido", service_type:"tipo de serviço", issue_date:"data de emissão", series:"série", number:"número", provider_cnpj:"CNPJ do prestador", registration_number:"número de inscrição", nature_code:"natureza do rendimento", payment_date:"data do pagamento", beneficiary_cpf:"CPF do beneficiário", beneficiary_cnpj:"CNPJ do beneficiário", taker:"tomador", establishment:"estabelecimento", invoices:"notas fiscais", payments:"pagamentos"};

function describeError(body) {
  // FastAPI devolve erros de validação como lista de objetos; transforma em texto legível.
  if (!body || typeof body !== "object") return body;
  const detail = body.detail ?? body;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map(item => {
      const message = String(item.msg || "").replace(/^Value error, /, "");
      const field = (item.loc || []).filter(part => typeof part === "string" && !["body"].includes(part)).at(-1);
      const where = (item.loc || []).filter(part => typeof part === "number").map(index => index + 1);
      return field && !["_check", "_contributor_is_company"].includes(field) && item.type !== "value_error"
        ? `${fieldNames[field] || field}${where.length ? ` (item ${where.join(".")})` : ""}: ${message}`
        : message;
    }).join("; ");
  }
  return JSON.stringify(detail);
}

async function api(path, options={}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers || {});
  if (state.csrf && ["POST", "PUT", "PATCH", "DELETE"].includes(method)) headers.set("X-CSRF-Token", state.csrf);
  const response = await fetch(path, {...options, headers});
  if (response.status === 401 && !path.includes("/auth/")) {
    location.href = "/login";
    throw new Error("Sessão expirada");
  }
  const contentType = response.headers.get("content-type") || "";
  // 204 (logout) arrives with a JSON content type but no body; parsing it would throw.
  const text = response.status === 204 ? "" : await response.text();
  const body = contentType.includes("json") && text ? JSON.parse(text) : text;
  if (!response.ok) {
    throw new Error(describeError(body) || `HTTP ${response.status}`);
  }
  return body;
}


async function loadAuth() {
  const status = await api("/api/v1/auth/status");
  if (!status.enabled) return;
  state.auth = await api("/api/v1/auth/me");
  state.csrf = state.auth.csrf_token;
  const companySelect = $("#company-switch");
  companySelect.innerHTML = state.auth.companies.map(item => `<option value="${item.id}" ${item.id === state.auth.company.id ? "selected" : ""}>${escapeHtml(item.name)}</option>`).join("");
  companySelect.classList.remove("hidden");
  $("#user-role").textContent = roleNames[state.auth.company.role] || state.auth.company.role;
  $("#user-label").textContent = state.auth.user.full_name;
  $("#user-badge").classList.remove("hidden");
  $("#logout").classList.remove("hidden");
  companySelect.addEventListener("change", async event => {
    await api(`/api/v1/auth/company/${event.target.value}`, {method:"POST"});
    location.reload();
  });
  $("#logout").addEventListener("click", async () => {
    await api("/api/v1/auth/logout", {method:"POST"});
    location.href = "/login";
  });
}

function toast(message, error=false) {
  const element = $("#toast");
  element.textContent = message;
  element.className = `toast show${error ? " error" : ""}`;
  element.setAttribute("role", error ? "alert" : "status");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => element.className = "toast", 4200);
}

function setRequired(control, required) {
  if (!control) return;
  control.required = Boolean(required);
  if (required) control.setAttribute("aria-required", "true");
  else control.removeAttribute("aria-required");
  const label = control.closest("label");
  const caption = label ? $(".field-caption", label) : null;
  if (caption) {
    let marker = $(".required-marker", caption);
    if (required && !marker) {
      marker = document.createElement("em");
      marker.className = "required-marker";
      marker.setAttribute("aria-hidden", "true");
      marker.textContent = "*";
      caption.append(" ", marker);
    }
    if (marker) marker.classList.toggle("hidden", !required);
  }
  const condition = label ? $(".field-condition", label) : null;
  if (condition) condition.classList.toggle("active", Boolean(required));
}

function validateForm(form) {
  form.classList.add("was-validated");
  const valid = form.reportValidity();
  $$("input, select, textarea", form).forEach(control => {
    if (control.willValidate && !control.validity.valid) control.setAttribute("aria-invalid", "true");
    else control.removeAttribute("aria-invalid");
  });
  return valid;
}

function showView(name, options={}) {
  if (!titles[name]) name = "dashboard";
  if (options.push !== false && location.hash !== `#${name}`) {
    history.pushState({view: name}, "", `#${name}`);
    navigationDepth += 1;
  }
  if (state.editingEvent && state.editingEvent.view !== name) cancelEdit(false);
  const eventType = eventTypeByView[name];
  const serviceType = SERVICE_FORM_TYPES[name];
  const targetView = eventType ? "r4000-event" : EVENT_LISTS[name] ? "event-list" : serviceType ? "r2000-event" : name;
  if (EVENT_LISTS[name] && state.listView !== name) openEventList(name);
  if (serviceType && !options.keepForm && (serviceFormType() !== serviceType || !state.editingEvent)) resetServiceForm(serviceType);
  if (eventType) {
    const form = $("#event-form");
    if (form.dataset.eventType !== eventType) {
      form.dataset.eventType = eventType;
      state.pendingPayload = null;
      state.pendingEventType = null;
      switchEventType();
    }
  }
  $$(".view").forEach(item => item.classList.toggle("active", item.id === "view-" + targetView));
  const menuName = EVENT_LISTS[`list-${name}`] ? `list-${name}` : name;
  $$(".nav-item").forEach(item => item.classList.toggle("active", item.dataset.view === menuName));
  $("#page-title").textContent = titles[name];
  $("#page-subtitle").textContent = subtitles[name] || "";
  updateBackButton(name);
  toggleMenu(false);
  if (name === "pipeline") loadPipeline();
  if (name === "monitor") loadMonitor();
  if (name === "events") loadEvents();
  if (name === "batches") loadBatches();
  if (name === "settings") loadSettings();
  window.scrollTo({top:0, behavior:"smooth"});
}

function toggleMenu(open) {
  const button = $("#menu-toggle");
  const menu = $("#nav");
  const show = open ?? menu.classList.contains("hidden");
  menu.classList.toggle("hidden", !show);
  button.setAttribute("aria-expanded", String(show));
}

function statusLabel(status) {
  return `<span class="status-label ${status}">${statusNames[status] || status}</span>`;
}

function parseServerDate(value) {
  // O banco SQLite devolve datas em UTC sem indicar o fuso; sem o "Z" o navegador as leria como hora local.
  const text = String(value);
  const hasZone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(text);
  return new Date(/^\d{4}-\d{2}-\d{2}T/.test(text) && !hasZone ? `${text}Z` : text);
}

function formatDate(value) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("pt-BR", {dateStyle:"short", timeStyle:"short", timeZone:"America/Sao_Paulo"}).format(parseServerDate(value));
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"}[char]));
}

async function loadHealth() {
  try {
    const health = await api("/health");
    state.health = health;
    $("#env-name").textContent = health.environment === "restricted" ? "Produção restrita" : "Produção";
    $("#restricted-notice").classList.toggle("hidden", health.environment !== "restricted");
    $("#env-dot").className = `status-dot ${health.schema?.integrity === "ok" ? "ok" : "warn"}`;
    const pill = $("#schema-pill");
    pill.textContent = health.schema?.integrity === "ok" ? `XSD ${health.schema.layout_version} íntegro` : "Verificar XSD";
    pill.className = `pill ${health.schema?.integrity === "ok" ? "ok" : "warn"}`;
    setReady("schema", health.schema?.integrity === "ok");
    // With login enabled the A1 belongs to the company (Administração), not to a file in .env.
    const companyCertificate = state.auth?.certificate;
    setReady("certificate", companyCertificate ? companyCertificate.configured : health.certificate_loaded);
    const certificateDetail = $("#certificate-detail");
    if (certificateDetail) {
      if (companyCertificate) certificateDetail.textContent = companyCertificate.configured ? `Cadastrado para a empresa; válido até ${formatDate(companyCertificate.expires_at)}.` : "Cadastre o arquivo PFX e a senha em Administração.";
      else if (health.certificate_loaded) certificateDetail.textContent = "Arquivo e senha validados; pronto para assinar.";
      else if (!health.certificate_file_exists) certificateDetail.textContent = "O arquivo certificado.pfx não foi encontrado.";
      else if (!health.certificate_password_configured) certificateDetail.textContent = "Arquivo encontrado; falta preencher REINF_PFX_PASSWORD no .env.";
      else certificateDetail.textContent = `Não foi possível abrir o PFX: ${health.certificate_error || "verifique a senha"}`;
    }
    const environmentSelect = $('#event-form select[name="environment"]');
    if (environmentSelect) {
      const currentValue = health.environment === "production" ? "1" : "2";
      environmentSelect.value = currentValue;
      [...environmentSelect.options].forEach(option => option.hidden = option.value !== currentValue);
    }
  } catch (error) { toast(`Falha ao consultar a API: ${error.message}`, true); }
}

function setReady(key, ready) {
  const item = $(`[data-ready="${key}"]`);
  if (!item) return;
  item.classList.toggle("ready", Boolean(ready));
  $("span", item).textContent = ready ? "✓" : "•";
}

async function loadEvents() {
  const params = new URLSearchParams();
  const type = $("#event-filter-type")?.value;
  const status = $("#event-filter-status")?.value;
  const period = $("#event-filter-period")?.value;
  if (type) params.set("event_type", type);
  if (status) params.set("status", status);
  if (period) params.set("period", period);
  try {
    state.events = await api(`/api/v1/events?${params}`);
    renderEvents();
  } catch (error) { toast(`Não foi possível carregar eventos: ${error.message}`, true); }
}

async function loadAllEvents() {
  try {
    state.allEvents = await api("/api/v1/events?limit=500");
    renderDashboard();
  } catch (error) { toast(`Não foi possível atualizar o resumo: ${error.message}`, true); }
}

function renderDashboard() {
  const events = state.allEvents;
  $("#stat-events").textContent = events.length;
  $("#stat-signed").textContent = events.filter(item => item.status === "signed").length;
  $("#stat-accepted").textContent = events.filter(item => item.status === "accepted").length;
  $("#stat-processing").textContent = state.batches.filter(item => ["submitted","processing","queued"].includes(item.status)).length;
  setReady("event", events.some(item => item.status === "signed"));
  setReady("r1000", events.some(item => item.event_type === "R-1000" && item.status === "accepted"));
  const body = $("#recent-events");
  const recent = events.slice(0, 6);
  body.innerHTML = recent.length ? recent.map(item => `<tr><td><strong>${item.event_type}</strong><br><code>${escapeHtml(item.event_xml_id)}</code></td><td>${item.period}</td><td>${escapeHtml(item.external_id || item.taxpayer_number)}</td><td>${statusLabel(item.status)}</td><td>${formatDate(item.created_at)}</td></tr>`).join("") : `<tr><td colspan="5" class="empty">Nenhum evento cadastrado.</td></tr>`;
}

function renderEvents() {
  const body = $("#events-table");
  if (!body) return;
  const onlyNew = $("#event-filter-status")?.value === "generated";
  $("#event-filter-summary").textContent = `${state.events.length} evento(s) encontrado(s)`;
  $("#select-all-events").checked = false;
  body.innerHTML = state.events.length ? state.events.map(item => {
    const selectable = ["generated", "signed"].includes(item.status) || canExclude(item);
    return `<tr><td><input type="checkbox" class="event-check" value="${item.id}" ${selectable ? "" : "disabled"}></td><td><strong>${item.event_type}</strong><br><small>${escapeHtml(item.external_id || item.event_xml_id)}</small></td><td>${item.period}</td><td>${escapeHtml(item.taxpayer_number)}</td><td>${statusLabel(item.status)}${item.error_message ? `<br><small class="error-text">${escapeHtml(item.error_message)}</small>` : ""}</td>${markCell(item.excluded, "Excluído na Receita", "ex")}${markCell(item.has_receipt, item.receipt_number ? `Recibo ${escapeHtml(item.receipt_number)}` : "Tem recibo")}${markCell(item.validated, "Assinado e validado no leiaute oficial")}${eventActions(item)}</tr>`;
  }).join("") : `<tr><td colspan="9" class="empty">${onlyNew ? "Nenhum evento novo aguardando assinatura." : "Nenhum evento encontrado com esses filtros."}</td></tr>`;
  $$(".event-view", body).forEach(button => button.addEventListener("click", () => openEventDetails(button.dataset.eventId)));
  $$(".event-edit", body).forEach(button => button.addEventListener("click", () => startEdit(button.dataset.eventId)));
}

function filteredBatches() {
  const type = $("#batch-filter-type")?.value;
  const status = $("#batch-filter-status")?.value;
  const period = $("#batch-filter-period")?.value;
  const receipt = $("#batch-filter-receipt")?.value;
  return state.batches.filter(item => {
    const events = item.events || [];
    const hasReceipt = events.some(event => event.receipt_number);
    return (!type || events.some(event => event.event_type === type))
      && (!status || item.status === status)
      && (!period || events.some(event => event.period === period))
      && (!receipt || (receipt === "with" ? hasReceipt : !hasReceipt));
  });
}

function renderBatches() {
  const body = $("#batches-table");
  if (!body) return;
  const batches = filteredBatches();
  $("#batch-filter-summary").textContent = `${batches.length} lote(s) encontrado(s)`;
  body.innerHTML = batches.length ? batches.map(item => {
    const actionable = ["queued", "submitted", "processing"].includes(item.status);
    const label = item.status === "queued" ? "Transmitir lote" : "Consultar retorno";
    const transmit = actionable ? `<button class="btn primary batch-transmit" data-batch-id="${item.id}" data-environment="${item.environment}">${label}</button>` : "";
    const details = `<button class="btn secondary batch-details" data-batch-id="${item.id}">Ver detalhes</button>`;
    const action = `<div class="inline-actions batch-actions">${details}${transmit}</div>`;
    const events = item.events || [];
    const types = [...new Set(events.map(event => event.event_type))];
    const periods = [...new Set(events.map(event => event.period))];
    const receipts = events.filter(event => event.receipt_number);
    const eventTypes = types.length ? `<div class="event-type-list">${types.map(type => `<span class="event-type-chip">${escapeHtml(type)}</span>`).join("")}</div>` : "—";
    const receiptSummary = receipts.length ? (events.length === 1 ? `<div class="receipt-summary"><span><code>${escapeHtml(receipts[0].receipt_number)}</code>${statusLabel(receipts[0].receipt_status || "active")}</span></div>` : `<div class="receipt-compact"><strong>${receipts.length} de ${events.length} recibos emitidos</strong><button type="button" class="link-button batch-details" data-batch-id="${item.id}">Ver recibos</button></div>`) : `<span class="muted">Ainda não emitido</span>`;
    return `<tr><td><code>${item.id.slice(0,8)}</code><br><small>${item.environment === 2 ? "Restrita" : "Produção"} · ${formatDate(item.created_at)}</small></td><td>${eventTypes}</td><td class="batch-periods">${periods.map(escapeHtml).join("<br>") || "—"}</td><td>${statusLabel(item.status)}</td><td>${receiptSummary}</td><td>${escapeHtml(item.protocol || "—")}</td><td>${action}</td></tr>`;
  }).join("") : `<tr><td colspan="7" class="empty">Nenhum lote encontrado com esses filtros.</td></tr>`;
  $$(".batch-transmit", body).forEach(button => button.addEventListener("click", () => transmitBatch(button)));
  $$(".batch-details", body).forEach(button => button.addEventListener("click", () => openBatchDetails(button.dataset.batchId)));
}

async function loadBatches() {
  try {
    state.batches = await api("/api/v1/batches");
    renderBatches();
    renderDashboard();
  } catch (error) { toast(`Não foi possível carregar lotes: ${error.message}`, true); }
}


async function exportBatches() {
  const button = $("#export-batches");
  const params = new URLSearchParams();
  const type = $("#batch-filter-type").value;
  const status = $("#batch-filter-status").value;
  const period = $("#batch-filter-period").value;
  const receipt = $("#batch-filter-receipt").value;
  if (type) params.set("event_type", type);
  if (status) params.set("status", status);
  if (period) params.set("period", period);
  if (receipt) params.set("receipt", receipt);
  const original = button.textContent;
  button.disabled = true;
  button.textContent = "Gerando Excel…";
  try {
    const response = await fetch(`/api/v1/exports/batches.xlsx?${params}`, {headers: state.csrf ? {"X-CSRF-Token": state.csrf} : {}});
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail || `HTTP ${response.status}`);
    }
    const blob = await response.blob();
    const href = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = href;
    link.download = `efd-reinf-lotes-recibos-${new Date().toISOString().slice(0,10)}.xlsx`;
    document.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(href);
    toast("Planilha Excel exportada com os filtros atuais.");
  } catch (error) {
    toast(`Exportação: ${error.message}`, true);
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}


async function openBatchDetails(batchId) {
  const dialog = $("#batch-detail-dialog");
  const summary = $("#batch-detail-summary");
  const events = $("#batch-detail-events");
  const actions = $("#batch-xml-actions");
  summary.innerHTML = `<div class="detail-loading">Carregando retorno…</div>`;
  events.innerHTML = "";
  actions.innerHTML = "";
  $("#batch-xml-panel").classList.add("hidden");
  dialog.showModal();
  try {
    const detail = await api(`/api/v1/batches/${batchId}/details`);
    $("#batch-detail-title").textContent = `Lote ${detail.id.slice(0,8)}`;
    summary.innerHTML = `
      <div><small>Ambiente</small><strong>${detail.environment === 2 ? "Produção restrita" : "Produção"}</strong></div>
      <div><small>Status do lote</small>${statusLabel(detail.status)}</div>
      <div><small>Protocolo</small><strong class="copy-value">${escapeHtml(detail.protocol || "Ainda não emitido")}</strong></div>
      <div><small>Atualizado em</small><strong>${formatDate(detail.updated_at)}</strong></div>`;
    events.innerHTML = detail.events.length ? detail.events.map(event => {
      const receipts = event.receipts.length
        ? event.receipts.map(receipt => `<div class="receipt-row"><span><small>Recibo</small><strong class="copy-value">${escapeHtml(receipt.receipt_number)}</strong></span><span><small>Situação</small>${statusLabel(receipt.status)}</span><span><small>Recebido em</small><strong>${formatDate(receipt.received_at)}</strong></span></div>`).join("")
        : `<p class="muted">Nenhum recibo emitido para este evento.</p>`;
      const occurrence = event.error_message
        ? `<div class="occurrence error"><strong>Ocorrência ${escapeHtml(event.error_code || "")}</strong><p>${escapeHtml(event.error_message)}</p></div>`
        : `<div class="occurrence success"><strong>Nenhuma ocorrência de erro</strong><p>O evento foi processado sem rejeições.</p></div>`;
      return `<article class="batch-event-detail"><div class="batch-event-head"><div><strong>${escapeHtml(event.event_type)} · ${escapeHtml(event.period)}</strong><code>${escapeHtml(event.event_xml_id)}</code></div>${statusLabel(event.status)}</div>${receipts}${occurrence}</article>`;
    }).join("") : `<p class="muted">Nenhum evento associado ao lote.</p>`;
    const buttons = [];
    if (detail.request_xml_available) buttons.push(xmlActionButton(batchId, "request", "XML enviado"));
    if (detail.response_xml_available) buttons.push(xmlActionButton(batchId, "response", "XML de retorno"));
    actions.innerHTML = buttons.join("");
    $$(".batch-xml-view", actions).forEach(button => button.addEventListener("click", () => showBatchXml(batchId, button.dataset.kind)));
  } catch (error) {
    summary.innerHTML = `<div class="result-box error">${escapeHtml(error.message)}</div>`;
  }
}

function xmlActionButton(batchId, kind, label) {
  const href = `/api/v1/batches/${batchId}/xml?kind=${kind}`;
  return `<div class="xml-action"><button type="button" class="btn secondary batch-xml-view" data-kind="${kind}">Visualizar ${label}</button><a class="link-button" href="${href}&download=true">Baixar</a></div>`;
}

async function showBatchXml(batchId, kind) {
  const panel = $("#batch-xml-panel");
  const preview = $("#batch-xml-preview");
  panel.classList.remove("hidden");
  $("#batch-xml-title").textContent = kind === "request" ? "XML enviado à Receita" : "XML de retorno da Receita";
  preview.textContent = "Carregando XML…";
  try {
    preview.textContent = await api(`/api/v1/batches/${batchId}/xml?kind=${kind}`);
  } catch (error) {
    preview.textContent = `Não foi possível carregar o XML: ${error.message}`;
  }
}

async function transmitBatch(button) {
  const environment = button.dataset.environment === "2" ? "restricted" : "production";
  const environmentLabel = environment === "restricted" ? "PRODUÇÃO RESTRITA" : "PRODUÇÃO";
  const message = `Confirma a transmissão deste lote para ${environmentLabel}?`;
  if (!window.confirm(message)) return;
  const original = button.textContent;
  button.disabled = true;
  button.textContent = "Processando…";
  try {
    const result = await api(`/api/v1/batches/${button.dataset.batchId}/transmit`, {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({confirmation:environment})
    });
    toast(result.status === "processed" ? "Lote processado pela Receita." : `Lote: ${statusNames[result.status] || result.status}.`);
    await Promise.all([loadBatches(), loadEvents(), loadAllEvents(), loadPipeline()]);
  } catch (error) {
    toast(`Transmissão: ${error.message}`, true);
    await Promise.all([loadBatches(), loadEvents(), loadAllEvents(), loadPipeline()]);
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}

/* Marcas Exc./Rec./Val., Visualizar, Histórico e Editar (lista de eventos) */
const EDITABLE_FORM_TYPES = {"R-4010": "r4010", "R-4020": "r4020", "R-2010": "r2010", "R-2020": "r2020"};
const historyIcons = {generated:"•", signed:"✓", edited:"✎", batched:"▣", submitted:"↑", accepted:"✓", rejected:"!", technical_error:"!"};

function markCell(on, title, kind="yes") {
  return on
    ? `<td class="mark"><span class="mark-${kind}" title="${title}" aria-label="${title}">✓</span></td>`
    : `<td class="mark"><span class="mark-no" title="Não" aria-label="Não">–</span></td>`;
}

function editButton(item, extraClass="") {
  if (!item.editable) return "";
  if (!EDITABLE_FORM_TYPES[item.event_type]) return `<button type="button" class="btn secondary ${extraClass}" disabled title="A edição do ${escapeHtml(item.event_type)} ainda não está disponível. Gere um novo evento.">Editar</button>`;
  const disabled = canOperate() ? "" : ' disabled title="Seu perfil é somente de consulta"';
  return `<button type="button" class="btn secondary event-edit ${extraClass}" data-event-id="${item.id}"${disabled}>Editar</button>`;
}

function eventActions(item) {
  return `<td class="row-actions"><button type="button" class="btn secondary event-view" data-event-id="${item.id}">Visualizar</button>${editButton(item)}</td>`;
}

function isEmptyValue(value) {
  if (value === null || value === undefined || value === "") return true;
  if (Array.isArray(value)) return value.length === 0;
  if (typeof value === "object") return Object.values(value).every(isEmptyValue);
  return false;
}

function compact(object, skip=[]) {
  return Object.fromEntries(Object.entries(object || {}).filter(([key, value]) => !skip.includes(key) && !isEmptyValue(value)));
}

function money(value) {
  const number = Number(value || 0);
  return number.toLocaleString("pt-BR", {style:"currency", currency:"BRL"});
}

function eventDataSummary(detail) {
  const p = detail.payload || {};
  const rows = [];
  if (detail.event_type === "R-4010" || detail.event_type === "R-4020") {
    const document = p.beneficiary_cpf || p.beneficiary_cnpj;
    rows.push(["Beneficiário", document ? `${detail.event_type === "R-4010" ? "CPF" : "CNPJ"} ${document}` : (p.beneficiary_name || "—")]);
    if (p.beneficiary_name && document) rows.push(["Nome", p.beneficiary_name]);
    rows.push(["Estabelecimento", p.establishment?.registration_number || "—"]);
    rows.push(["Tipo de envio", p.identity?.rectification === 2 ? `Retificação do recibo ${p.identity?.previous_receipt || ""}` : "Original"]);
    const payments = p.payments || [];
    const gross = payments.reduce((sum, item) => sum + Number(item.gross_amount || 0), 0);
    const tax = payments.reduce((sum, item) => sum + Number(item.income_tax_amount || 0), 0);
    rows.push(["Pagamentos", `${payments.length} · naturezas ${[...new Set(payments.map(item => item.nature_code))].join(", ") || "—"}`]);
    rows.push(["Valor bruto", money(gross)]);
    rows.push(["IR retido", money(tax)]);
  } else if (detail.event_type === "R-1000") {
    rows.push(["Operação", {inclusion:"Inclusão", update:"Alteração", exclusion:"Exclusão"}[p.operation] || p.operation || "—"]);
    rows.push(["Validade", `${p.validity?.start || "—"}${p.validity?.end ? ` até ${p.validity.end}` : ""}`]);
    rows.push(["Classificação tributária", p.registration?.tax_classification || "—"]);
    rows.push(["Contato", p.registration?.contact?.name || "—"]);
  } else if (detail.event_type === "R-2010" || detail.event_type === "R-2020") {
    const invoices = p.invoices || [];
    const services = invoices.flatMap(invoice => invoice.services || []);
    rows.push([detail.event_type === "R-2010" ? "Prestador (CNPJ)" : "Tomador", detail.event_type === "R-2010" ? (p.provider_cnpj || "—") : (p.taker?.registration_number || "—")]);
    rows.push(["Estabelecimento", detail.event_type === "R-2010" ? (p.establishment?.registration_number || "—") : (p.establishment_cnpj || "—")]);
    rows.push(["Notas fiscais", String(invoices.length)]);
    rows.push(["Valor bruto", money(invoices.reduce((sum, item) => sum + Number(item.gross_amount || 0), 0))]);
    const retention = services.reduce((sum, item) => sum + Number(item.retention_amount || 0), 0);
    const notWithheld = (p.main_processes || []).reduce((sum, item) => sum + Number(item.amount || 0), 0);
    rows.push(["Retenção", money(retention)]);
    if (detail.event_type === "R-2010") rows.push(["Saldo para a DCTFWeb (NT 05/2026)", money(Math.max(retention - notWithheld, 0))]);
  } else if (detail.event_type === "R-9000") {
    rows.push(["Evento excluído", p.exclusion?.event_type || "—"]);
    rows.push(["Recibo excluído", p.exclusion?.receipt_number || "—"]);
    rows.push(["Competência", detail.period]);
  } else if (detail.event_type === "R-4099") {
    rows.push(["Operação", p.closing ? "Fechamento" : "Reabertura"]);
  }
  if (detail.external_id) rows.push(["Identificador interno", detail.external_id]);
  return rows.map(([key, value]) => `<div><small>${escapeHtml(key)}</small><strong>${escapeHtml(value)}</strong></div>`).join("");
}

async function openEventDetails(eventId) {
  const dialog = $("#event-detail-dialog");
  $("#event-detail-summary").innerHTML = '<div class="detail-loading">Carregando evento…</div>';
  ["#event-detail-marks", "#event-detail-occurrence", "#event-detail-data", "#event-detail-history", "#event-xml-actions", "#event-detail-json"].forEach(selector => { $(selector).innerHTML = ""; });
  $("#event-xml-panel").classList.add("hidden");
  ["#event-detail-edit", "#event-detail-exclude", "#event-detail-correct"].forEach(selector => $(selector).classList.add("hidden"));
  dialog.showModal();
  try {
    const detail = await api(`/api/v1/events/${eventId}/details`);
    state.eventDetail = detail;
    $("#event-detail-title").textContent = `${detail.event_type} · ${detail.period}`;
    $("#event-detail-summary").innerHTML = `
      <div><small>Situação</small>${statusLabel(detail.status)}</div>
      <div><small>Id do evento</small><strong class="copy-value">${escapeHtml(detail.event_xml_id)}</strong></div>
      <div><small>Contribuinte · ambiente</small><strong>${escapeHtml(detail.taxpayer_number)} · ${environmentNames[detail.environment] || detail.environment}</strong></div>
      <div><small>Recibo</small><strong class="copy-value">${escapeHtml(detail.receipt_number || "Ainda não emitido")}</strong></div>`;
    $("#event-detail-marks").innerHTML = [
      ["Exc.", "Excluído na Receita", detail.excluded],
      ["Rec.", "Tem recibo", detail.has_receipt],
      ["Val.", "Assinado e validado no leiaute oficial", detail.validated],
    ].map(([code, label, on]) => `<span class="mark-pill ${on ? "on" : ""}"><b>${code}</b>${on ? "✓" : "–"} ${label}</span>`).join("");
    $("#event-detail-occurrence").innerHTML = detail.error_message
      ? `<div class="occurrence error"><strong>Ocorrência ${escapeHtml(detail.error_code || "")}</strong><p>${escapeHtml(detail.error_message)}</p></div>` : "";
    $("#event-detail-data").innerHTML = eventDataSummary(detail);
    $("#event-detail-history").innerHTML = detail.history.map(item => `<li class="${escapeHtml(item.action)}"><span class="timeline-dot">${historyIcons[item.action] || "•"}</span><div><strong>${escapeHtml(item.label)}</strong>${item.detail ? `<p>${escapeHtml(item.detail)}</p>` : ""}<small>${formatDate(item.at)}${item.user ? ` · ${escapeHtml(item.user)}` : ""}</small></div></li>`).join("");
    const buttons = [];
    if (detail.has_unsigned_xml) buttons.push(`<div class="xml-action"><button type="button" class="btn secondary event-xml-view" data-signed="false">Ver XML gerado</button><a class="link-button" target="_blank" href="/api/v1/events/${detail.id}/xml?signed=false">Abrir em nova aba</a></div>`);
    if (detail.has_signed_xml) buttons.push(`<div class="xml-action"><button type="button" class="btn secondary event-xml-view" data-signed="true">Ver XML assinado</button><a class="link-button" target="_blank" href="/api/v1/events/${detail.id}/xml?signed=true">Abrir em nova aba</a></div>`);
    $("#event-xml-actions").innerHTML = buttons.join("");
    $$(".event-xml-view").forEach(button => button.addEventListener("click", () => showEventXml(detail.id, button.dataset.signed === "true")));
    $("#event-detail-json").textContent = JSON.stringify(compact(detail.payload), null, 2);
    const editable = detail.editable && EDITABLE_FORM_TYPES[detail.event_type] && canOperate();
    $("#event-detail-edit").classList.toggle("hidden", !editable);
    $("#event-detail-exclude").classList.toggle("hidden", !(canExclude(detail) && canOperate()));
    $("#event-detail-correct").classList.toggle("hidden", !(canCorrect(detail) && canOperate()));
  } catch (error) {
    $("#event-detail-summary").innerHTML = `<div class="result-box error">${escapeHtml(error.message)}</div>`;
  }
}

async function showEventXml(eventId, signed) {
  const panel = $("#event-xml-panel");
  $("#event-xml-title").textContent = signed ? "XML assinado" : "XML gerado (sem assinatura)";
  $("#event-xml-preview").textContent = "Carregando…";
  panel.classList.remove("hidden");
  try { $("#event-xml-preview").textContent = await api(`/api/v1/events/${eventId}/xml?signed=${signed}`); }
  catch (error) { $("#event-xml-preview").textContent = error.message; }
}

function setFormValue(form, name, value) {
  const element = form.elements[name];
  if (element) element.value = value === null || value === undefined ? "" : value;
}

function fillEventForm(payload) {
  const form = $("#event-form");
  const identity = payload.identity || {};
  setFormValue(form, "period", identity.period);
  setFormValue(form, "environment", identity.environment);
  setFormValue(form, "rectification", identity.rectification || 1);
  setFormValue(form, "previous_receipt", identity.previous_receipt);
  setFormValue(form, "contributor_type", payload.contributor?.registration_type);
  setFormValue(form, "contributor_number", payload.contributor?.registration_number);
  setFormValue(form, "legal_nature", payload.contributor?.legal_nature);
  setFormValue(form, "external_id", payload.external_id);
  setFormValue(form, "establishment_type", payload.establishment?.registration_type);
  setFormValue(form, "establishment_number", payload.establishment?.registration_number);
  setFormValue(form, "beneficiary_document", payload.beneficiary_cpf || payload.beneficiary_cnpj);
  setFormValue(form, "beneficiary_name", payload.beneficiary_name);
  setFormValue(form, "additional_event_id", payload.additional_event_id);
  setFormValue(form, "exempt_or_immune", payload.exempt_or_immune);
  $("#payments").innerHTML = "";
  for (const payment of payload.payments || []) {
    addPayment(payment);
    const card = $$(".payment-card", $("#payments")).at(-1);
    const known = $$("[data-field]", card).map(element => element.dataset.field);
    const extra = compact(payment, known);
    $(".payment-advanced-json", card).value = Object.keys(extra).length ? JSON.stringify(extra, null, 2) : "";
  }
  if (!(payload.payments || []).length) addPayment();
  const knownTop = ["external_id", "identity", "contributor", "establishment", "beneficiary_name", "beneficiary_cpf", "beneficiary_cnpj", "exempt_or_immune", "additional_event_id", "payments"];
  const extraTop = compact(payload, knownTop);
  form.elements.event_advanced_json.value = Object.keys(extraTop).length ? JSON.stringify(extraTop, null, 2) : "";
  if (Object.keys(extraTop).length) form.querySelector("details").open = true;
  syncEventRequirements();
}

async function startEdit(eventId, mode="edit") {
  try {
    const detail = state.eventDetail?.id === eventId ? state.eventDetail : await api(`/api/v1/events/${eventId}/details`);
    const view = EDITABLE_FORM_TYPES[detail.event_type];
    const allowed = mode === "correct" ? canCorrect(detail) : detail.editable;
    if (!view || !allowed) return toast(mode === "correct" ? "Este evento não pode ser corrigido por aqui." : "Este evento não pode mais ser editado.", true);
    if ($("#event-detail-dialog").open) $("#event-detail-dialog").close();
    state.editingEvent = null;
    const serviceType = SERVICE_FORM_TYPES[view];
    if (serviceType) {
      showView(view, {keepForm: true});
      fillServiceForm(serviceType, detail.payload);
    } else {
      showView(view);
      fillEventForm(detail.payload);
    }
    const form = serviceType ? $("#r2000-form") : $("#event-form");
    if (mode === "correct" && form.elements.external_id.value) form.elements.external_id.value = `${form.elements.external_id.value}-corr`.slice(0, 100);
    state.editingEvent = {id: detail.id, xmlId: detail.event_xml_id, view, mode};
    const xmlId = escapeHtml(detail.event_xml_id);
    $("#edit-banner-text").innerHTML = mode === "correct"
      ? `Corrigindo o evento rejeitado <code>${xmlId}</code>${detail.error_code ? ` (ocorrência ${escapeHtml(detail.error_code)})` : ""}. Ao gerar o XML, nasce um <strong>novo evento</strong>; o rejeitado fica no histórico.`
      : `Editando o evento <code>${xmlId}</code>. Ao gerar o XML, a nova versão substitui a anterior e precisa ser <strong>assinada de novo</strong>.`;
    $("#edit-banner").classList.remove("hidden");
  } catch (error) { toast(`Não foi possível abrir a edição: ${error.message}`, true); }
}

function cancelEdit(resetForm=true) {
  const wasEditing = Boolean(state.editingEvent);
  state.editingEvent = null;
  $("#edit-banner").classList.add("hidden");
  if (wasEditing && resetForm) {
    if (document.querySelector(".view.active")?.id === "view-r2000-event") resetServiceForm(serviceFormType());
    else switchEventType();
  }
}

/* Monitor de falhas, exclusão (R-9000) e correção de eventos rejeitados */
const EXCLUDABLE_TYPES = ["R-2010", "R-2020", "R-4010", "R-4020"];
const FAILED_STATUSES = ["rejected", "technical_error"];
const jobKinds = {submit_batch: "Envio do lote", query_batch: "Consulta do retorno"};

function canExclude(item) { return EXCLUDABLE_TYPES.includes(item.event_type) && item.status === "accepted" && item.has_receipt; }
function canCorrect(item) { return Boolean(EDITABLE_FORM_TYPES[item.event_type]) && FAILED_STATUSES.includes(item.status); }

async function requestExclusion(ids) {
  if (!ids.length) return toast("Selecione eventos aceitos, com recibo, para excluir.", true);
  const question = `Gerar ${ids.length} evento(s) R-9000 de exclusão?\n\nNada é enviado agora: depois, assine, monte o lote e transmita pelo painel de Pendências. Quando a Receita aceitar, o recibo original fica marcado como excluído (Exc.).`;
  if (!window.confirm(question)) return;
  try {
    const result = await api("/api/v1/exclusions", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({event_ids: ids})});
    const skipped = result.skipped.length ? ` ${result.skipped.length} não puderam ser excluído(s): ${result.skipped.map(item => item.reason).filter((v, i, a) => a.indexOf(v) === i).join("; ")}.` : "";
    toast(`${result.created.length} R-9000 gerado(s), aguardando assinatura.${skipped}`, result.created.length === 0);
    $("#event-detail-dialog").open && $("#event-detail-dialog").close();
    await Promise.all([loadEvents(), loadAllEvents(), loadPipeline()]);
  } catch (error) { toast(`Exclusão: ${error.message}`, true); }
}

function excludeSelected() {
  const ids = selectedEventIds();
  const chosen = state.events.filter(item => ids.includes(item.id));
  const valid = chosen.filter(canExclude);
  if (!valid.length) return toast("Selecione eventos R-4010 ou R-4020 aceitos, com recibo ativo.", true);
  if (valid.length !== chosen.length) return toast("Para excluir, selecione somente eventos aceitos com recibo (as outras ações usam eventos novos ou assinados).", true);
  requestExclusion(valid.map(item => item.id));
}

function monitorEventRow(item) {
  const correct = canCorrect(item) && canOperate() ? `<button type="button" class="btn primary monitor-correct" data-event-id="${item.id}">Corrigir</button>` : "";
  return `<tr><td><span class="event-type-chip">${escapeHtml(item.event_type)}</span><br><small>${escapeHtml(item.external_id || item.event_xml_id)}</small></td><td>${escapeHtml(item.period)}</td><td>${statusLabel(item.status)}</td><td class="error-sample">${item.error_code ? `<strong>${escapeHtml(item.error_code)}</strong> ` : ""}${escapeHtml(item.error_message || "Sem descrição")}</td><td>${formatDate(item.updated_at)}</td><td class="row-actions"><button type="button" class="btn secondary monitor-view" data-event-id="${item.id}">Visualizar</button>${correct}</td></tr>`;
}

function renderMonitor() {
  const data = state.monitor;
  if (!data) return;
  const { totals } = data;
  $$("[data-monitor]").forEach(item => {
    const value = totals[item.dataset.monitor] || 0;
    item.textContent = value;
    item.classList.toggle("has-failures", value > 0);
  });
  $("#monitor-retrying").textContent = totals.retrying ? `${totals.retrying} ainda em nova tentativa automática` : "Envios ou consultas que esgotaram as tentativas";
  $("#monitor-occurrences").innerHTML = data.occurrences.length ? data.occurrences.map(item =>
    `<tr><td><strong>${escapeHtml(item.error_code)}</strong></td><td>${escapeHtml(item.error_message)}</td><td>${item.event_types.map(type => `<span class="event-type-chip">${escapeHtml(type)}</span>`).join(" ")}</td><td class="num"><strong>${item.count}</strong></td><td>${formatDate(item.last_at)}</td></tr>`).join("")
    : emptyRow(5, "Nenhuma ocorrência de erro. Tudo certo por aqui.");
  $("#monitor-events").innerHTML = data.events.length ? data.events.map(monitorEventRow).join("") : emptyRow(6, "Nenhum evento com falha.");
  $("#monitor-batches").innerHTML = data.batches.length ? data.batches.map(batch =>
    `<tr><td><code>${escapeHtml(batch.id.slice(0, 8))}</code></td><td>${batch.event_types.map(type => `<span class="event-type-chip">${escapeHtml(type)}</span>`).join(" ")} · ${batch.count}</td><td>${batch.protocol ? `<code>${escapeHtml(batch.protocol)}</code>` : "—"}</td><td>${statusLabel(batch.status)}</td><td class="error-sample">${escapeHtml(batch.last_error || "Veja as ocorrências nos detalhes")}</td><td><button type="button" class="btn secondary monitor-batch" data-batch-id="${batch.id}">Detalhes</button></td></tr>`).join("")
    : emptyRow(6, "Nenhum lote com falha.");
  $("#monitor-jobs").innerHTML = data.jobs.length ? data.jobs.map(job =>
    `<tr><td>${jobKinds[job.kind] || escapeHtml(job.kind)}</td><td><code>${escapeHtml(job.batch_id.slice(0, 8))}</code></td><td class="num">${job.attempts}</td><td>${job.status === "failed" ? '<span class="badge error">Tentativas esgotadas</span>' : `<span class="badge warn">Nova tentativa ${formatDate(job.next_try_at)}</span>`}</td><td class="error-sample">${escapeHtml(job.last_error || "")}</td></tr>`).join("")
    : emptyRow(5, "Nenhuma falha de comunicação registrada.");
  $$(".monitor-view").forEach(button => button.addEventListener("click", () => openEventDetails(button.dataset.eventId)));
  $$(".monitor-correct").forEach(button => button.addEventListener("click", () => startEdit(button.dataset.eventId, "correct")));
  $$(".monitor-batch").forEach(button => button.addEventListener("click", () => openBatchDetails(button.dataset.batchId)));
  const failures = totals.rejected + totals.technical + totals.batches + totals.jobs;
  const badge = $("#nav-failure-count");
  badge.textContent = failures;
  badge.classList.toggle("hidden", failures === 0);
}

async function loadMonitor() {
  try {
    state.monitor = await api("/api/v1/monitor");
    renderMonitor();
  } catch (error) { toast(`Não foi possível carregar o monitor: ${error.message}`, true); }
}

/* Importar e enviar numa tela só: importar e validar → preparar lotes → transmitir */
function setImportStep(step) {
  [1, 2, 3].forEach(number => {
    const item = $(`#import-step-${number}`);
    item.classList.toggle("done", number < step);
    item.classList.toggle("current", number === step);
  });
}

async function importWorkbook(event) {
  event.preventDefault();
  const file = $("#import-file").files[0];
  if (!file) return;
  const button = $("#import-form button[type=submit]");
  const form = new FormData();
  form.append("file", file);
  button.disabled = true;
  button.textContent = "Importando…";
  state.importBatches = [];
  renderImportBatches();
  try {
    const result = await api("/api/v1/import/events", {method:"POST", body:form});
    state.importEventIds = result.event_ids;
    state.importResult = result;
    const existing = result.existing || [];
    const rowKey = item => `${item.sheet || ""}:${item.row}`;
    const rejectedRows = new Set(result.errors.map(rowKey)).size;
    const existingRows = new Set(existing.map(rowKey)).size;
    $("#import-summary").classList.remove("hidden");
    $("#import-summary").innerHTML = `
      <div class="ok"><strong>${result.imported}</strong><span>evento(s) validado(s) e prontos para envio</span></div>
      <div class="${rejectedRows ? "bad" : ""}"><strong>${rejectedRows}</strong><span>linha(s) recusada(s) — ficaram de fora</span></div>
      <div><strong>${existingRows}</strong><span>linha(s) já importada(s) antes (ignorada(s))</span></div>`;
    const notIn = [
      ...result.errors.map(item => ({...item, situation: "Recusada", reason: item.message})),
      ...existing.map(item => ({...item, situation: "Já importada", reason: `já foi importada antes (evento ${statusNames[item.status] || item.status}); não foi duplicada`})),
    ].sort((a, b) => String(a.sheet || "").localeCompare(String(b.sheet || "")) || (a.row ?? 0) - (b.row ?? 0));
    $("#import-errors").classList.toggle("hidden", !notIn.length);
    $("#import-errors-body").innerHTML = notIn.map(item => {
      const brief = item.brief || {};
      return `<tr><td><span class="event-type-chip">${escapeHtml(item.sheet || "—")}</span></td><td>${escapeHtml(item.row ?? "?")}</td><td>${escapeHtml(brief.document || "—")}</td><td>${escapeHtml(brief.period || "—")}</td><td class="num">${escapeHtml(brief.amount || "—")}</td><td>${item.situation === "Recusada" ? '<span class="badge error">Recusada</span>' : '<span class="badge">Já importada</span>'}</td><td class="error-sample">${escapeHtml(item.reason)}</td></tr>`;
    }).join("");
    const ready = result.event_ids.length;
    $("#import-prepare").disabled = !ready || !canOperate();
    $("#import-prepare-info").textContent = ready
      ? `${ready} evento(s) desta importação aguardando assinatura.`
      : "Nenhum evento novo para preparar. Corrija as linhas com problema e importe de novo.";
    setImportStep(ready ? 2 : 1);
    const leftOut = rejectedRows ? ` ${rejectedRows} linha(s) ficaram de fora; baixe o relatório.` : "";
    toast(result.imported ? `${result.imported} evento(s) importado(s) e validado(s).${leftOut}` : existingRows ? `Nenhum evento novo: ${existingRows} linha(s) já tinham sido importadas.${leftOut}` : `Nenhum evento importado.${leftOut}`, !result.imported);
    await Promise.all([loadEvents(), loadAllEvents(), loadPipeline()]);
  } catch (error) {
    $("#import-summary").classList.remove("hidden");
    $("#import-summary").innerHTML = `<div class="bad wide"><strong>Planilha não importada</strong><span>${escapeHtml(error.message)}</span></div>`;
    $("#import-errors").classList.add("hidden");
    setImportStep(1);
  } finally {
    button.disabled = false;
    button.textContent = "Importar e validar";
  }
}

async function downloadImportReport() {
  const result = state.importResult;
  if (!result) return;
  const button = $("#import-report");
  button.disabled = true;
  try {
    const headers = {"Content-Type": "application/json"};
    if (state.csrf) headers["X-CSRF-Token"] = state.csrf;
    const response = await fetch("/api/v1/import/report", {method: "POST", headers, body: JSON.stringify(result)});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const href = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    const now = new Date();
    const pad = value => String(value).padStart(2, "0");
    const stamp = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`;
    link.href = href;
    link.download = `relatorio-importacao-${stamp}.xlsx`;
    document.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(href);
  } catch (error) { toast(`Relatório: ${error.message}`, true); }
  finally { button.disabled = false; }
}

async function prepareImport() {
  const ids = state.importEventIds || [];
  if (!ids.length) return;
  if (!window.confirm(`Assinar ${ids.length} evento(s) com o certificado A1 e montar os lotes? Nada será transmitido agora.`)) return;
  const button = $("#import-prepare");
  button.disabled = true;
  button.textContent = "Preparando…";
  try {
    const result = await api("/api/v1/import/prepare", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({event_ids: ids})});
    state.importBatches = result.batches;
    state.importEventIds = [];
    $("#import-prepare-info").textContent = `${result.signed} evento(s) assinado(s) e ${result.batches.length} lote(s) montado(s).`;
    setImportStep(3);
    renderImportBatches();
    toast(`${result.batches.length} lote(s) pronto(s) para transmitir.`);
  } catch (error) {
    toast(`Preparação: ${error.message}`, true);
    $("#import-prepare-info").textContent = `Não foi possível preparar: ${error.message}`;
    button.disabled = false;
  } finally {
    button.textContent = "Assinar e montar lotes";
    await Promise.all([loadEvents(), loadAllEvents(), loadPipeline(), loadBatches()]);
  }
}

function renderImportBatches() {
  const body = $("#import-batches");
  const batches = state.importBatches || [];
  const pending = batches.filter(batch => ["created", "queued", "submitted", "processing"].includes(batch.status));
  $("#import-transmit-all").disabled = !pending.length || !canOperate();
  body.innerHTML = batches.length ? batches.map(batch => {
    const done = !["created", "queued", "submitted", "processing"].includes(batch.status);
    const label = ["submitted", "processing"].includes(batch.status) ? "Consultar retorno" : "Transmitir";
    const action = done || !canOperate() ? "" : `<button type="button" class="btn primary import-transmit" data-batch-id="${batch.id}" data-environment="${batch.environment}">${label}</button>`;
    return `<tr><td><code>${escapeHtml(batch.id.slice(0, 8))}</code></td><td>${batch.event_types.map(type => `<span class="event-type-chip">${escapeHtml(type)}</span>`).join(" ")}</td><td>${escapeHtml(batch.periods.join(", "))}</td><td class="num">${batch.count}</td><td>${statusLabel(batch.status)}</td><td class="row-actions">${action}<button type="button" class="btn secondary import-details" data-batch-id="${batch.id}">Detalhes</button></td></tr>`;
  }).join("") : '<tr><td colspan="6" class="empty">Os lotes preparados aparecem aqui.</td></tr>';
  $$(".import-transmit", body).forEach(button => button.addEventListener("click", async () => { await transmitBatch(button); syncImportBatches(); }));
  $$(".import-details", body).forEach(button => button.addEventListener("click", () => openBatchDetails(button.dataset.batchId)));
}

function syncImportBatches() {
  const byId = Object.fromEntries((state.batches || []).map(batch => [batch.id, batch]));
  state.importBatches = (state.importBatches || []).map(batch => byId[batch.id] ? {...batch, status: byId[batch.id].status} : batch);
  renderImportBatches();
}

async function transmitAllImported() {
  const pending = (state.importBatches || []).filter(batch => ["created", "queued", "submitted", "processing"].includes(batch.status));
  if (!pending.length) return;
  const environment = pending[0].environment === 2 ? "restricted" : "production";
  const label = environment === "restricted" ? "PRODUÇÃO RESTRITA" : "PRODUÇÃO";
  if (pending.some(batch => batch.environment !== pending[0].environment)) return toast("Há lotes de ambientes diferentes; transmita um por vez.", true);
  if (!window.confirm(`Confirma a transmissão de ${pending.length} lote(s) para ${label}?`)) return;
  const button = $("#import-transmit-all");
  button.disabled = true;
  button.textContent = "Transmitindo…";
  let ok = 0;
  for (const batch of pending) {
    try {
      await api(`/api/v1/batches/${batch.id}/transmit`, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({confirmation: environment})});
      ok += 1;
    } catch (error) {
      toast(`Lote ${batch.id.slice(0, 8)}: ${error.message}`, true);
      break;
    }
  }
  button.textContent = "Transmitir todos";
  await Promise.all([loadBatches(), loadEvents(), loadAllEvents(), loadPipeline()]);
  syncImportBatches();
  if (ok) toast(`${ok} lote(s) transmitido(s). Acompanhe os recibos na tabela.`);
}

/* Botão Voltar e navegação pelo histórico do navegador */
let navigationDepth = 0;
function updateBackButton(name) {
  $("#back-button").classList.toggle("hidden", name === "dashboard");
}
function goBack() {
  if (navigationDepth > 0) history.back();
  else showView("dashboard");
}

/* Telas de consulta por evento (como na mensageria do eSocial) e formulário R-2010/R-2020 */
const EVENT_LISTS = {
  "list-r1000": {type:"R-1000", title:"Informações do contribuinte", description:"Cadastro do contribuinte na EFD-Reinf. É enviado uma vez e alterado quando algo muda.", documentLabel:"CNPJ raiz / CPF do contribuinte", newView:"r1000"},
  "list-r2010": {type:"R-2010", title:"Serviços tomados", description:"Retenção de contribuição previdenciária sobre serviços contratados com cessão de mão de obra ou empreitada.", documentLabel:"CNPJ do prestador", newView:"r2010"},
  "list-r2020": {type:"R-2020", title:"Serviços prestados", description:"Retenção sofrida sobre serviços prestados com cessão de mão de obra ou empreitada.", documentLabel:"CNPJ / CNO do tomador", newView:"r2020"},
  "list-r4010": {type:"R-4010", title:"Pagamentos a pessoa física", description:"Rendimentos pagos ou creditados a beneficiários pessoas físicas, com o IR retido.", documentLabel:"CPF do beneficiário", newView:"r4010"},
  "list-r4020": {type:"R-4020", title:"Pagamentos a pessoa jurídica", description:"Rendimentos pagos a pessoas jurídicas, com IR, CSLL, Cofins e PIS/Pasep.", documentLabel:"CNPJ do beneficiário", newView:"r4020"},
  "list-r4099": {type:"R-4099", title:"Fechamento e reabertura", description:"Fechamento ou reabertura da série R-4000 por competência.", documentLabel:"CNPJ raiz / CPF do contribuinte", newView:"r4099"},
  "list-r9000": {type:"R-9000", title:"Exclusões", description:"Exclusões de eventos aceitos. São geradas pelo botão \"Solicitar exclusão\" do evento original.", documentLabel:"Nº do recibo excluído", newView:null},
};
const SERVICE_FORM_TYPES = {r2010:"R-2010", r2020:"R-2020"};

function openEventList(name) {
  const config = EVENT_LISTS[name];
  state.listView = name;
  $("#list-code").textContent = config.type;
  $("#list-title").textContent = config.title;
  $("#list-description").textContent = config.description;
  $("#list-document-label").textContent = config.documentLabel;
  $("#list-document-column").textContent = config.documentLabel;
  $("#list-new").classList.toggle("hidden", !config.newView || !canOperate());
  $("#list-filters").reset();
  $("#list-summary").textContent = "";
  $("#list-results").innerHTML = `<tr><td colspan="8" class="empty">Informe um ou mais filtros e clique em <strong>Pesquisar</strong>. Sem filtros, a pesquisa traz os 100 mais recentes.</td></tr>`;
}

async function searchEventList(event) {
  event?.preventDefault();
  const config = EVENT_LISTS[state.listView];
  if (!config) return;
  const data = new FormData($("#list-filters"));
  const params = new URLSearchParams({event_type: config.type, limit: "200"});
  for (const key of ["document", "period", "status", "receipt"]) {
    const value = String(data.get(key) || "").trim();
    if (value) params.set(key, value);
  }
  const body = $("#list-results");
  body.innerHTML = '<tr><td colspan="8" class="empty">Pesquisando…</td></tr>';
  try {
    const rows = await api(`/api/v1/events?${params}`);
    state.listRows = rows;
    $("#list-summary").textContent = `${rows.length} evento(s) encontrado(s)${rows.length === 200 ? " (mostrando os 200 primeiros; refine os filtros)" : ""}`;
    body.innerHTML = rows.length ? rows.map(item => `<tr><td><strong>${escapeHtml(item.document || "—")}</strong></td><td>${escapeHtml(item.period)}</td><td><small>${escapeHtml(item.external_id || item.event_xml_id)}</small></td><td>${statusLabel(item.status)}${item.error_message ? `<br><small class="error-text">${escapeHtml(item.error_message)}</small>` : ""}</td>${markCell(item.excluded, "Excluído na Receita", "ex")}${markCell(item.has_receipt, item.receipt_number ? `Recibo ${escapeHtml(item.receipt_number)}` : "Tem recibo")}${markCell(item.validated, "Assinado e validado no leiaute oficial")}${eventActions(item)}</tr>`).join("")
      : '<tr><td colspan="8" class="empty">Nenhum evento encontrado com esses filtros.</td></tr>';
    $$(".event-view", body).forEach(button => button.addEventListener("click", () => openEventDetails(button.dataset.eventId)));
    $$(".event-edit", body).forEach(button => button.addEventListener("click", () => startEdit(button.dataset.eventId)));
  } catch (error) {
    body.innerHTML = `<tr><td colspan="8" class="empty error-text">${escapeHtml(error.message)}</td></tr>`;
  }
}

/* ---------- formulário R-2010 / R-2020 ---------- */
function serviceFormType() { return $("#r2000-form").dataset.eventType; }

function addService(container, values={}) {
  if ($$(".service-row", container).length >= 9) return toast("Cada nota aceita no máximo 9 tipos de serviço.", true);
  const row = $("#service-template").content.firstElementChild.cloneNode(true);
  Object.entries(values).forEach(([key, value]) => { const input = $(`[data-service="${key}"]`, row); if (input && value != null) input.value = value; });
  $$("input", row).forEach(input => input.addEventListener("input", renderServiceTotals));
  container.append(row);
}

function addInvoice(values={}) {
  const card = $("#invoice-template").content.firstElementChild.cloneNode(true);
  Object.entries(values).forEach(([key, value]) => { const input = $(`[data-invoice="${key}"]`, card); if (input && value != null) input.value = value; });
  const services = $(".services", card);
  (values.services?.length ? values.services : [{}]).forEach(service => addService(services, service));
  $(".add-service", card).addEventListener("click", () => addService(services));
  $(".remove-invoice", card).addEventListener("click", () => { card.remove(); renumberInvoices(); renderServiceTotals(); });
  $$("input", card).forEach(input => input.addEventListener("input", renderServiceTotals));
  $("#invoices").append(card);
  renumberInvoices();
  renderServiceTotals();
}

function renumberInvoices() { $$(".invoice-card").forEach((card, index) => { $(".invoice-number", card).textContent = index + 1; }); }

function renderServiceTotals() {
  const sum = selector => $$(selector).reduce((total, input) => total + Number(input.value || 0), 0);
  const retention = sum('[data-service="retention_amount"]');
  let notWithheld = 0;
  try { notWithheld = (JSON.parse($("#r2000-form").elements.advanced_json.value || "{}").main_processes || []).reduce((total, item) => total + Number(item.amount || 0), 0); } catch { notWithheld = 0; }
  const balance = serviceFormType() === "R-2010" ? `<span title="NT EFD-Reinf 05/2026: a partir de 09/2026 só o saldo vai para a DCTFWeb">Saldo para a DCTFWeb <strong>${money(Math.max(retention - notWithheld, 0))}</strong></span>` : "";
  $("#r2000-totals").innerHTML = `<span>Total bruto <strong>${money(sum('[data-invoice="gross_amount"]'))}</strong></span><span>Base da retenção <strong>${money(sum('[data-service="base_amount"]'))}</strong></span><span>Retenção <strong>${money(retention)}</strong></span>${notWithheld ? `<span>Não retido (processos) <strong>${money(notWithheld)}</strong></span>` : ""}${balance}`;
}

function switchServiceForm(type) {
  const form = $("#r2000-form");
  form.dataset.eventType = type;
  const taker = type === "R-2010";
  $("#r2000-code").textContent = type;
  $("#r2000-title").textContent = taker ? "Serviços tomados" : "Serviços prestados";
  $("#r2000-description").textContent = taker
    ? "Quem contratou informa a retenção feita sobre as notas do prestador."
    : "Quem prestou o serviço informa a retenção sofrida nas notas emitidas ao tomador.";
  $("#r2000-parties-title").textContent = taker ? "Estabelecimento e prestador" : "Estabelecimento prestador e tomador";
  $$(".r2010-only", form).forEach(item => item.classList.toggle("hidden", !taker));
  $$(".r2020-only", form).forEach(item => item.classList.toggle("hidden", taker));
  form.elements.contributor_type.value = "1";
  form.elements.contributor_type.disabled = !taker;
}

function resetServiceForm(type) {
  const form = $("#r2000-form");
  form.reset();
  switchServiceForm(type);
  const now = new Date();
  form.elements.period.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  $("#invoices").innerHTML = "";
  addInvoice();
}

function buildServicePayload() {
  const form = $("#r2000-form");
  const type = serviceFormType();
  const required = [...form.querySelectorAll("input,select")].filter(input => !input.closest(".hidden") && input.required);
  form.classList.add("was-validated");
  if (required.some(input => !input.checkValidity())) throw new Error("Preencha os campos obrigatórios destacados.");
  const data = new FormData(form);
  const digits = name => String(data.get(name) || "").replace(/\W/g, "").toUpperCase();
  const payload = {
    external_id: clean(data.get("external_id")),
    identity: {environment: Number(data.get("environment")), period: data.get("period"), rectification: Number(data.get("rectification")), previous_receipt: clean(data.get("previous_receipt"))},
    contributor: {registration_type: type === "R-2020" ? 1 : Number(form.elements.contributor_type.value), registration_number: digits("contributor_number")},
    works_indicator: Number(data.get("works_indicator")),
    invoices: $$(".invoice-card").map(card => {
      const invoice = {};
      $$("[data-invoice]", card).forEach(input => { const value = clean(input.value); if (value !== undefined) invoice[input.dataset.invoice] = value; });
      invoice.services = $$(".service-row", card).map(row => {
        const service = {};
        $$("[data-service]", row).forEach(input => { const value = clean(input.value); if (value !== undefined) service[input.dataset.service] = value; });
        return service;
      });
      return invoice;
    }),
  };
  if (type === "R-2010") {
    payload.establishment = {registration_type: Number(data.get("establishment_type")), registration_number: digits("establishment_number")};
    payload.provider_cnpj = digits("provider_cnpj");
    payload.cprb = Number(data.get("cprb"));
  } else {
    payload.establishment_cnpj = digits("establishment_cnpj");
    payload.taker = {registration_type: Number(data.get("taker_type")), registration_number: digits("taker_number")};
  }
  Object.assign(payload, parseJson(data.get("advanced_json") || "", "JSON avançado"));
  return JSON.parse(JSON.stringify(payload));
}

function fillServiceForm(type, payload) {
  resetServiceForm(type);
  const form = $("#r2000-form");
  const identity = payload.identity || {};
  setFormValue(form, "period", identity.period);
  setFormValue(form, "environment", identity.environment);
  setFormValue(form, "rectification", identity.rectification || 1);
  setFormValue(form, "previous_receipt", identity.previous_receipt);
  setFormValue(form, "contributor_type", payload.contributor?.registration_type || 1);
  setFormValue(form, "contributor_number", payload.contributor?.registration_number);
  setFormValue(form, "external_id", payload.external_id);
  setFormValue(form, "works_indicator", payload.works_indicator ?? 0);
  setFormValue(form, "establishment_type", payload.establishment?.registration_type || 1);
  setFormValue(form, "establishment_number", payload.establishment?.registration_number);
  setFormValue(form, "provider_cnpj", payload.provider_cnpj);
  setFormValue(form, "cprb", payload.cprb ?? 0);
  setFormValue(form, "establishment_cnpj", payload.establishment_cnpj);
  setFormValue(form, "taker_type", payload.taker?.registration_type || 1);
  setFormValue(form, "taker_number", payload.taker?.registration_number);
  $("#invoices").innerHTML = "";
  (payload.invoices || []).forEach(invoice => addInvoice(invoice));
  if (!(payload.invoices || []).length) addInvoice();
  const extra = compact({main_processes: payload.main_processes, additional_processes: payload.additional_processes});
  form.elements.advanced_json.value = Object.keys(extra).length ? JSON.stringify(extra, null, 2) : "";
  if (Object.keys(extra).length) form.querySelector("details").open = true;
}

async function submitServiceEvent(event) {
  event.preventDefault();
  let payload;
  try { payload = buildServicePayload(); } catch (error) { return toast(error.message, true); }
  const type = serviceFormType();
  const editing = state.editingEvent;
  const body = {headers:{"Content-Type":"application/json"}, body: JSON.stringify(payload)};
  const button = $("#r2000-submit");
  button.disabled = true;
  try {
    const result = !editing
      ? await api(`/api/v1/events/${type.toLowerCase().replace("-", "")}`, {method:"POST", ...body})
      : editing.mode === "correct"
        ? await api(`/api/v1/events/${editing.id}/correction`, {method:"POST", ...body})
        : await api(`/api/v1/events/${editing.id}`, {method:"PUT", ...body});
    if (editing) cancelEdit(false);
    toast(`${result.event_type} validado e XML gerado. Ele aparece em Pendências para assinar e enviar.`);
    await Promise.all([loadEvents(), loadAllEvents(), loadPipeline()]);
    showView(`list-${type.toLowerCase().replace("-", "")}`);
    if (state.listRows?.length) searchEventList();
  } catch (error) {
    toast(`Não foi possível gerar o evento: ${error.message}`, true);
  } finally { button.disabled = false; }
}

/* Painel de pendentes: esteira Assinar → Montar lote → Transmitir → Retorno */
const environmentNames = {1:"Produção", 2:"Produção restrita"};

function canOperate() { return state.auth?.company?.role !== "viewer"; }

function shortDate(value) {
  if (!value) return "—";
  const [year, month, day] = value.slice(0, 10).split("-");
  return `${day}/${month}/${year}`;
}

function deadlineBadge(group) {
  if (!group.due_date) return '<span class="muted">Sem prazo mensal</span>';
  const when = shortDate(group.due_date);
  if (group.days_left < 0) return `<span class="badge error">Vencido em ${when}</span>`;
  if (group.days_left === 0) return '<span class="badge error">Vence hoje</span>';
  if (group.days_left <= 5) return `<span class="badge warn">Vence em ${group.days_left} dia(s) · ${when}</span>`;
  return `<span class="badge">${when}</span>`;
}

function groupAttributes(group) {
  return `data-event-type="${escapeHtml(group.event_type)}" data-taxpayer="${escapeHtml(group.taxpayer_number)}" data-period="${escapeHtml(group.period)}" data-environment="${group.environment}"`;
}

function emptyRow(columns, text) { return `<tr><td colspan="${columns}" class="empty">${text}</td></tr>`; }

function groupRow(group, action) {
  return `<tr><td><span class="event-type-chip">${escapeHtml(group.event_type)}</span></td><td>${escapeHtml(group.taxpayer_number)}</td><td>${escapeHtml(group.period)}</td><td>${environmentNames[group.environment] || group.environment}</td><td class="num"><strong>${group.count}</strong></td><td>${deadlineBadge(group)}</td><td>${action}</td></tr>`;
}

function batchCells(batch) {
  const types = batch.event_types.map(type => `<span class="event-type-chip">${escapeHtml(type)}</span>`).join(" ");
  return { types, periods: escapeHtml(batch.periods.join(", ")), short: escapeHtml(batch.id.slice(0, 8)) };
}

function renderPipeline() {
  const data = state.pipeline;
  if (!data) return;
  const { totals, stages } = data;
  $$("#pipeline-steps [data-total]").forEach(item => {
    const value = totals[item.dataset.total] || 0;
    item.textContent = value;
    item.closest("li").classList.toggle("has-items", value > 0);
  });
  $("#pipeline-accepted").textContent = `${totals.accepted} evento(s) aceito(s) com recibo.`;
  const disabled = canOperate() ? "" : ' disabled title="Seu perfil é somente de consulta"';

  $("#pipeline-sign").innerHTML = stages.sign.length ? stages.sign.map(group => groupRow(group,
    `<button class="btn primary pipeline-sign" ${groupAttributes(group)}${disabled}>Assinar ${group.count}</button>`)).join("")
    : emptyRow(7, "Nenhum evento aguardando assinatura.");

  $("#pipeline-batch").innerHTML = stages.batch.length ? stages.batch.map(group => {
    const lots = Math.ceil(group.count / 50);
    return groupRow(group, `<button class="btn primary pipeline-batch" ${groupAttributes(group)}${disabled}>Montar ${lots} lote${lots > 1 ? "s" : ""}</button>`);
  }).join("") : emptyRow(7, "Nenhum evento assinado esperando lote.");

  $("#pipeline-transmit").innerHTML = stages.transmit.length ? stages.transmit.map(batch => {
    const cells = batchCells(batch);
    return `<tr><td><code>${cells.short}</code></td><td>${cells.types}</td><td>${cells.periods}</td><td>${environmentNames[batch.environment] || batch.environment}</td><td class="num"><strong>${batch.count}</strong></td><td>${formatDate(batch.created_at)}</td><td class="batch-actions"><button class="btn primary pipeline-transmit" data-batch-id="${batch.id}" data-environment="${batch.environment}"${disabled}>Transmitir</button><button class="btn secondary pipeline-details" data-batch-id="${batch.id}">Detalhes</button></td></tr>`;
  }).join("") : emptyRow(7, "Nenhum lote esperando transmissão.");

  $("#pipeline-waiting").innerHTML = stages.waiting.length ? stages.waiting.map(batch => {
    const cells = batchCells(batch);
    const protocol = batch.protocol ? `<code>${escapeHtml(batch.protocol)}</code>` : "—";
    return `<tr><td><code>${cells.short}</code></td><td>${protocol}</td><td>${cells.types}</td><td>${cells.periods}</td><td class="num"><strong>${batch.count}</strong></td><td>${statusLabel(batch.status)}</td><td class="batch-actions"><button class="btn primary pipeline-transmit" data-batch-id="${batch.id}" data-environment="${batch.environment}"${disabled}>Consultar retorno</button><button class="btn secondary pipeline-details" data-batch-id="${batch.id}">Detalhes</button></td></tr>`;
  }).join("") : emptyRow(7, "Nenhum lote aguardando retorno.");

  $("#pipeline-errors").innerHTML = stages.errors.length ? stages.errors.map(group =>
    `<tr><td><span class="event-type-chip">${escapeHtml(group.event_type)}</span></td><td>${escapeHtml(group.taxpayer_number)}</td><td>${escapeHtml(group.period)}</td><td class="num"><strong>${group.count}</strong></td><td class="error-sample">${escapeHtml(group.sample_error || "Abra os eventos para ver a ocorrência.")}</td><td><button class="btn secondary pipeline-errors" ${groupAttributes(group)}>Ver eventos</button></td></tr>`).join("")
    : emptyRow(6, "Nenhum evento com erro.");

  $$(".pipeline-sign").forEach(button => button.addEventListener("click", () => pipelineGroupAction(button, "sign")));
  $$(".pipeline-batch").forEach(button => button.addEventListener("click", () => pipelineGroupAction(button, "batch")));
  $$(".pipeline-transmit").forEach(button => button.addEventListener("click", () => transmitBatch(button)));
  $$(".pipeline-details").forEach(button => button.addEventListener("click", () => openBatchDetails(button.dataset.batchId)));
  $$(".pipeline-errors").forEach(button => button.addEventListener("click", () => {
    $("#event-filter-type").value = button.dataset.eventType;
    $("#event-filter-status").value = "";
    $("#event-filter-period").value = button.dataset.period;
    showView("events");
  }));

  const pending = totals.sign + totals.batch + totals.transmit + totals.waiting + totals.errors;
  const count = $("#nav-pending-count");
  count.textContent = pending;
  count.classList.toggle("hidden", pending === 0);
  $("#pending-banner").classList.toggle("hidden", pending === 0);
  const parts = [];
  if (totals.sign) parts.push(`${totals.sign} para assinar`);
  if (totals.batch) parts.push(`${totals.batch} para montar lote`);
  if (totals.transmit) parts.push(`${totals.transmit} lote(s) para transmitir`);
  if (totals.waiting) parts.push(`${totals.waiting} lote(s) aguardando retorno`);
  if (totals.errors) parts.push(`${totals.errors} com erro`);
  $("#pending-banner-text").textContent = `Pendências: ${parts.join(" · ")}`;
}

async function loadPipeline() {
  try {
    state.pipeline = await api("/api/v1/pipeline");
    renderPipeline();
  } catch (error) {
    toast(`Não foi possível carregar as pendências: ${error.message}`, true);
  }
}

async function pipelineGroupAction(button, action) {
  const group = { event_type: button.dataset.eventType, taxpayer_number: button.dataset.taxpayer, period: button.dataset.period, environment: Number(button.dataset.environment) };
  const label = `${group.event_type} · ${group.period} · ${environmentNames[group.environment]}`;
  const question = action === "sign"
    ? `Assinar com o certificado A1 todos os eventos aguardando assinatura de ${label}?`
    : `Montar lote(s) com os eventos assinados de ${label}? Nada será transmitido agora.`;
  if (!window.confirm(question)) return;
  const original = button.textContent;
  button.disabled = true;
  button.textContent = "Processando…";
  try {
    const result = await api(`/api/v1/pipeline/${action}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(group) });
    toast(action === "sign" ? `${result.signed} evento(s) assinado(s).` : `${result.batches.length} lote(s) montado(s). Transmita na etapa 3.`);
  } catch (error) {
    toast(`${action === "sign" ? "Assinatura" : "Montagem do lote"}: ${error.message}`, true);
  } finally {
    button.disabled = false;
    button.textContent = original;
    await Promise.all([loadPipeline(), loadEvents(), loadAllEvents(), loadBatches()]);
  }
}

function input(label, field, type="text", extra="", condition="") {
  const required = /\brequired\b/.test(extra);
  const marker = required ? ' <em class="required-marker" aria-hidden="true">*</em>' : "";
  const hint = condition ? '<small class="field-condition">' + condition + '</small>' : "";
  return '<label><span class="field-caption">' + label + marker + '</span>' + hint + '<input data-field="' + field + '" type="' + type + '" ' + extra + '></label>';
}

function paymentFields(type) {
  const common = input("Identificador do pagamento", "payment_id", "text", 'placeholder="PGTO-001"') + input("Natureza do rendimento", "nature_code", "text", 'required minlength="5" maxlength="5" pattern="[0-9]{5}" inputmode="numeric" placeholder="10002"') + input("Data do pagamento", "payment_date", "date", "required") + input("Valor bruto", "gross_amount", "number", 'step="0.01" min="0"');
  if (type === "R-4010") return common + input("Rendimento tributável", "taxable_amount", "number", 'step="0.01" min="0"', "Obrigatório quando houver IR retido") + input("IR retido", "income_tax_amount", "number", 'step="0.01" min="0"') + input("Competência folha", "payroll_competence", "month") + '<label><span class="field-caption">13º salário</span><select data-field="thirteenth_salary"><option value="">Não</option><option value="S">Sim</option></select></label>' + input("Data escrituração", "accounting_date", "date") + input("Observação", "observation");
  return common + input("Base IR", "income_tax_base", "number", 'step="0.01" min="0"') + input("IR retido", "income_tax_amount", "number", 'step="0.01" min="0"') + input("Base CSLL", "csll_base", "number", 'step="0.01" min="0"') + input("CSLL", "csll_amount", "number", 'step="0.01" min="0"') + input("Base Cofins", "cofins_base", "number", 'step="0.01" min="0"') + input("Cofins", "cofins_amount", "number", 'step="0.01" min="0"') + input("Base PIS/Pasep", "pis_pasep_base", "number", 'step="0.01" min="0"') + input("PIS/Pasep", "pis_pasep_amount", "number", 'step="0.01" min="0"') + input("Data escrituração", "accounting_date", "date") + input("Observação", "observation");
}

function syncPaymentRequirements(card) {
  const taxable = $('[data-field="taxable_amount"]', card);
  const incomeTax = $('[data-field="income_tax_amount"]', card);
  if (taxable && incomeTax) setRequired(taxable, Boolean(incomeTax.value.trim()));
}

function addPayment(values={}) {
  const fragment = $("#payment-template").content.cloneNode(true);
  const card = $(".payment-card", fragment);
  $(".payment-fields", card).innerHTML = paymentFields(currentEventType());
  card.setAttribute("role", "group");
  $("#payments").append(card);
  Object.entries(values).forEach(([key,value]) => { const element = $('[data-field="' + key + '"]', card); if (element) element.value = value; });
  const incomeTax = $('[data-field="income_tax_amount"]', card);
  if (incomeTax && $('[data-field="taxable_amount"]', card)) incomeTax.addEventListener("input", () => syncPaymentRequirements(card));
  syncPaymentRequirements(card);
  $(".remove-payment", card).addEventListener("click", () => { card.remove(); renumberPayments(); });
  renumberPayments();
}

function renumberPayments() {
  $$(".payment-card", $("#payments")).forEach((card,index) => {
    $(".payment-number", card).textContent = index + 1;
    card.setAttribute("aria-label", "Pagamento " + (index + 1));
    $(".remove-payment", card).setAttribute("aria-label", "Remover pagamento " + (index + 1));
  });
}
function currentEventType() { return $("#event-form").dataset.eventType; }

function parseJson(text, label) {
  if (!text.trim()) return {};
  try { return JSON.parse(text); } catch { throw new Error(`${label}: JSON inválido.`); }
}

function syncEventRequirements() {
  const form = $("#event-form");
  setRequired(form.elements.previous_receipt, form.elements.rectification.value === "2");
  setRequired(form.elements.beneficiary_document, !form.elements.beneficiary_name.value.trim());
}

function buildEventPayload() {
  const form = $("#event-form");
  syncEventRequirements();
  $$(".payment-card", $("#payments")).forEach(syncPaymentRequirements);
  if (!validateForm(form)) throw new Error("Preencha os campos obrigatórios destacados.");
  const data = new FormData(form);
  const type = currentEventType();
  const payload = {
    external_id: clean(data.get("external_id")),
    identity: {environment:Number(data.get("environment")),period:data.get("period"),rectification:Number(data.get("rectification")),previous_receipt:clean(data.get("previous_receipt"))},
    contributor: {registration_type:Number(data.get("contributor_type")),registration_number:data.get("contributor_number").replace(/\W/g,"").toUpperCase(),legal_nature:clean(data.get("legal_nature"))},
    establishment: {registration_type:Number(data.get("establishment_type")),registration_number:data.get("establishment_number").replace(/\W/g,"").toUpperCase()},
    beneficiary_name: clean(data.get("beneficiary_name")),additional_event_id:clean(data.get("additional_event_id")),payments:[]
  };
  const document = data.get("beneficiary_document").replace(/\W/g,"").toUpperCase();
  if (type === "R-4010") payload.beneficiary_cpf = clean(document);
  else { payload.beneficiary_cnpj = clean(document); payload.exempt_or_immune = clean(data.get("exempt_or_immune")) ? Number(data.get("exempt_or_immune")) : undefined; }
  $$(".payment-card", $("#payments")).forEach((card,index) => {
    const payment = {};
    $$('[data-field]', card).forEach(element => { const value = clean(element.value); if (value !== undefined) payment[element.dataset.field] = value; });
    Object.assign(payment, parseJson($(".payment-advanced-json", card).value, `Pagamento ${index+1}`));
    payload.payments.push(payment);
  });
  Object.assign(payload, parseJson(data.get("event_advanced_json") || "", "Dados avançados do evento"));
  return JSON.parse(JSON.stringify(payload, (_, value) => value === undefined ? undefined : value));
}

function reviewPayload() {
  try {
    state.pendingPayload = buildEventPayload();
    state.pendingEventType = currentEventType();
    $("#payload-preview").textContent = JSON.stringify(state.pendingPayload, null, 2);
    $("#review-dialog").showModal();
  } catch (error) { toast(error.message, true); }
}

async function createPendingEvent() {
  if (!state.pendingPayload) return;
  const type = (state.pendingEventType || currentEventType()).toLowerCase().replace("-","");
  const editing = state.editingEvent;
  try {
    const body = {headers:{"Content-Type":"application/json"},body:JSON.stringify(state.pendingPayload)};
    const result = !editing
      ? await api(`/api/v1/events/${type}`, {method:"POST", ...body})
      : editing.mode === "correct"
        ? await api(`/api/v1/events/${editing.id}/correction`, {method:"POST", ...body})
        : await api(`/api/v1/events/${editing.id}`, {method:"PUT", ...body});
    $("#review-dialog").close();
    if (editing) cancelEdit(false);
    toast(!editing ? `${result.event_type} validado e XML gerado.` : editing.mode === "correct" ? `${result.event_type} corrigido em um novo evento, aguardando assinatura.` : `${result.event_type} atualizado. A nova versão precisa ser assinada.`);
    await Promise.all([loadEvents(), loadAllEvents()]);
    showView("events");
  } catch (error) { toast(`Não foi possível gerar o evento: ${error.message}`, true); }
}

async function runPreflight(event) {
  event.preventDefault();
  const data = new FormData(event.currentTarget);
  const number = data.get("registration_number").replace(/\W/g,"").toUpperCase();
  const payload = {registration_type:number.length === 11 ? 2 : 1,registration_number:number,period:data.get("period")};
  try {
    const result = await api("/api/v1/preflight/r1000", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    const box = $("#preflight-result"); box.classList.remove("hidden","error"); box.classList.add(result.active ? "success" : "error");
    box.textContent = result.active ? `R-1000 ativo. Vigência: ${result.valid_from || "início não informado"} até ${result.valid_to || "sem término"}. Recibo: ${result.receipt_number || "não retornado"}.` : `R-1000 não está ativo para ${result.period}. Retorno: ${result.response_description || result.status}.`;
    const badge=$("#preflight-badge"); badge.textContent=result.active?"Ativo":"Verificar"; badge.className=`badge ${result.active?"ok":"error"}`; setReady("r1000",result.active);
  } catch (error) { const box=$("#preflight-result");box.className="result-box error";box.textContent=error.message;toast(`Consulta R-1000: ${error.message}`,true); }
}

function selectedEventIds() { return $$(".event-check:checked").map(item => item.value); }
async function signSelected() { const ids=selectedEventIds(); const signable=state.events.filter(item=>ids.includes(item.id)&&item.status==="generated"); if(!signable.length)return toast("Selecione eventos novos, aguardando assinatura.",true); if(signable.length!==ids.length)return toast("Para assinar, selecione somente eventos com status Aguardando assinatura.",true); for(const item of signable){try{await api(`/api/v1/events/${item.id}/sign`,{method:"POST"});}catch(error){toast(`Assinatura interrompida: ${error.message}`,true);return;}} toast(`${ids.length} evento(s) assinado(s).`);await Promise.all([loadEvents(),loadAllEvents()]); }
async function batchSelected() { const ids=selectedEventIds(); const batchable=state.events.filter(item=>ids.includes(item.id)&&item.status==="signed"); if(!batchable.length)return toast("Selecione eventos assinados.",true); if(batchable.length!==ids.length)return toast("Para criar o lote, selecione somente eventos assinados.",true); try{await api("/api/v1/batches",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({event_ids:ids})});toast("Lote criado. Use Transmitir lote para enviar à Receita.");await Promise.all([loadEvents(),loadAllEvents(),loadBatches()]);showView("batches");}catch(error){toast(`Não foi possível criar o lote: ${error.message}`,true);} }



const r1000EfrLegalNatures = new Set(["1015","1023","1031","1040","1058","1066","1074","1082","1163","1171","1180","1317","1325","1333"]);

function switchR1000Operation() {
  const form = $("#r1000-form");
  const operation = form.elements.operation.value;
  const deletion = operation === "deletion";
  $("#r1000-registration-fields").classList.toggle("hidden", deletion);
  $("#r1000-new-validity").classList.toggle("hidden", operation !== "alteration");
  syncR1000Requirements();
}

function switchR1000EFR() {
  const form = $("#r1000-form");
  const linked = form.elements.operation.value !== "deletion" && form.elements.efr_indicator.value === "N";
  $("#r1000-efr-cnpj").classList.toggle("hidden", !linked);
  form.elements.efr_cnpj.disabled = !linked;
  setRequired(form.elements.efr_cnpj, linked);
}

function syncR1000Requirements() {
  const form = $("#r1000-form");
  const operation = form.elements.operation.value;
  const registrationRequired = operation !== "deletion";
  const isCpf = form.elements.contributor_type.value === "2";
  $$("[data-r1000-required]", form).forEach(element => setRequired(element, registrationRequired));
  $("#r1000-legal-situation-label").classList.toggle("hidden", isCpf);
  $("#r1000-legal-nature-label").classList.toggle("hidden", isCpf);
  $("#r1000-efr-indicator-label").classList.toggle("hidden", isCpf);
  form.elements.legal_entity_situation.disabled = !registrationRequired || isCpf;
  form.elements.legal_nature.disabled = !registrationRequired || isCpf;
  form.elements.efr_indicator.disabled = !registrationRequired || isCpf;
  setRequired(form.elements.legal_entity_situation, registrationRequired && !isCpf);
  setRequired(form.elements.legal_nature, registrationRequired && !isCpf && form.elements.tax_classification.value === "85");
  const needsEfr = registrationRequired && !isCpf && r1000EfrLegalNatures.has(form.elements.legal_nature.value.trim());
  if (!needsEfr && form.elements.efr_indicator.value) form.elements.efr_indicator.value = "";
  setRequired(form.elements.efr_indicator, needsEfr);
  const hasPhone = Boolean(form.elements.contact_mobile.value.trim() || form.elements.contact_landline.value.trim());
  setRequired(form.elements.contact_mobile, registrationRequired && !hasPhone);
  setRequired(form.elements.contact_landline, registrationRequired && !hasPhone);
  setRequired(form.elements.new_validity_start, operation === "alteration" && Boolean(form.elements.new_validity_end.value));
  switchR1000EFR();
}

function switchR1000Contributor() {
  const form = $("#r1000-form");
  const isCpf = form.elements.contributor_type.value === "2";
  const classification = form.elements.tax_classification;
  if (isCpf && !["21", "22"].includes(classification.value)) classification.value = "21";
  if (!isCpf && ["21", "22"].includes(classification.value)) classification.value = "99";
  form.elements.contributor_number.placeholder = isCpf ? "00000000000" : "00000000";
  syncR1000Requirements();
}

function buildR1000Payload() {
  const form = $("#r1000-form");
  syncR1000Requirements();
  if (!validateForm(form)) throw new Error("Preencha os campos obrigatórios destacados do R-1000.");
  const data = new FormData(form);
  const number = data.get("contributor_number").replace(/\W/g, "").toUpperCase();
  const operation = data.get("operation");
  const environment = state.health?.environment === "production" ? 1 : 2;
  const payload = {
    external_id: clean(data.get("external_id")),
    identity: {environment, period:data.get("validity_start")},
    contributor: {registration_type:Number(data.get("contributor_type")), registration_number:number, legal_nature:clean(data.get("legal_nature"))},
    operation,
    validity: {start:data.get("validity_start"), end:clean(data.get("validity_end"))}
  };
  if (operation !== "deletion") {
    const mobile = clean(data.get("contact_mobile")?.replace(/\D/g, ""));
    const landline = clean(data.get("contact_landline")?.replace(/\D/g, ""));
    if (!mobile && !landline) throw new Error("Informe o celular ou o telefone fixo do contato.");
    const registration = {
      tax_classification:data.get("tax_classification"),
      accounting_required:Number(data.get("accounting_required")),
      payroll_tax_exemption:Number(data.get("payroll_tax_exemption")),
      international_fine_exemption:Number(data.get("international_fine_exemption")),
      contact:{name:data.get("contact_name"),cpf:data.get("contact_cpf").replace(/\D/g, ""),mobile,landline,email:clean(data.get("contact_email"))}
    };
    if (Number(data.get("contributor_type")) === 1) registration.legal_entity_situation = Number(data.get("legal_entity_situation"));
    const efrIndicator = clean(data.get("efr_indicator"));
    if (efrIndicator) registration.efr = {is_efr:efrIndicator, efr_cnpj:efrIndicator === "N" ? clean(data.get("efr_cnpj")?.replace(/\W/g, "").toUpperCase()) : undefined};
    Object.assign(registration, parseJson(data.get("registration_advanced_json") || "", "Campos especiais do R-1000"));
    payload.registration = registration;
    if (operation === "alteration" && clean(data.get("new_validity_start"))) {
      payload.new_validity = {start:data.get("new_validity_start"),end:clean(data.get("new_validity_end"))};
    }
  }
  return JSON.parse(JSON.stringify(payload, (_, value) => value === undefined ? undefined : value));
}

async function createR1000(event) {
  event.preventDefault();
  try {
    const payload = buildR1000Payload();
    const result = await api("/api/v1/events/r1000", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    toast("R-1000 validado e criado. Assine-o na tela Eventos e XMLs.");
    await Promise.all([loadEvents(), loadAllEvents()]);
    showView("events");
  } catch (error) { toast(`R-1000: ${error.message}`, true); }
}

function syncClosingRequirements() {
  const form = $("#closing-form");
  const responsibleFields = ["responsible_name","responsible_cpf","responsible_phone","responsible_email"].map(name => form.elements[name]);
  const hasResponsibleData = responsibleFields.some(control => control.value.trim());
  setRequired(form.elements.responsible_name, hasResponsibleData);
  setRequired(form.elements.responsible_cpf, hasResponsibleData);
}

async function createClosing(event) {
  event.preventDefault();
  const form = event.currentTarget;
  syncClosingRequirements();
  if (!validateForm(form)) {
    toast("Preencha os campos obrigatórios destacados do R-4099.", true);
    return;
  }
  const data = new FormData(form);
  const responsibleName = clean(data.get("responsible_name"));
  const contributorNumber = data.get("contributor_number").replace(/\W/g,"").toUpperCase();
  const environment = state.health?.environment === "production" ? 1 : 2;
  const payload = {external_id:clean(data.get("external_id")),identity:{environment,period:data.get("period")},contributor:{registration_type:contributorNumber.length===11?2:1,registration_number:contributorNumber},closing:data.get("closing")==="true"};
  if (responsibleName) payload.responsible = {name:responsibleName,cpf:data.get("responsible_cpf").replace(/\W/g,""),phone:clean(data.get("responsible_phone")),email:clean(data.get("responsible_email"))};
  try {
    await api("/api/v1/events/r4099",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    toast("R-4099 validado e XML gerado.");
    await Promise.all([loadEvents(),loadAllEvents()]);
    showView("events");
  } catch (error) { toast("R-4099: " + error.message, true); }
}

async function loadSettings() {
  if (!state.auth) {
    $("#settings-local").classList.remove("hidden");
    $("#settings-auth").classList.add("hidden");
    return;
  }
  $("#settings-local").classList.add("hidden");
  $("#settings-auth").classList.remove("hidden");
  $("#settings-company-name").textContent = state.auth.company.name;
  $("#settings-company-registration").textContent = `Inscrição: ${state.auth.company.registration_number || "não informada"}`;
  $("#settings-company-role").textContent = `Sua permissão: ${roleNames[state.auth.company.role] || state.auth.company.role}`;
  const certificate = state.auth.certificate || {};
  $("#settings-certificate-status").textContent = certificate.configured ? "Configurado" : "Não configurado";
  $("#settings-certificate-detail").textContent = certificate.configured ? `${certificate.subject} · validade ${formatDate(certificate.expires_at)}` : "Envie o PFX; o arquivo e a senha serão cifrados no servidor.";
  const isAdmin = state.auth.company.role === "admin";
  $("#settings-admin").classList.toggle("hidden", !isAdmin);
  if (!isAdmin) return;
  try {
    const [users, audit] = await Promise.all([api("/api/v1/admin/users"), api("/api/v1/admin/audit?limit=100")]);
    $("#settings-users").innerHTML = users.map(item => `<tr><td><strong>${escapeHtml(item.full_name)}</strong><br><small>${escapeHtml(item.email)}</small></td><td>${escapeHtml(item.role)}</td><td>${item.active ? "Ativo" : "Bloqueado"}</td><td>${formatDate(item.last_login_at)}</td></tr>`).join("") || `<tr><td colspan="4" class="empty">Nenhum usuário.</td></tr>`;
    $("#settings-audit").innerHTML = audit.map(item => `<tr><td>${formatDate(item.created_at)}</td><td>${escapeHtml(item.action)}</td><td>${escapeHtml(item.result)}</td><td><code>${escapeHtml(item.user_id ? item.user_id.slice(0,8) : "sistema")}</code></td><td>${escapeHtml(item.ip_address || "—")}</td></tr>`).join("") || `<tr><td colspan="5" class="empty">Nenhum registro.</td></tr>`;
  } catch (error) { toast(`Administração: ${error.message}`, true); }
}

async function addCompany(event) {
  event.preventDefault();
  const payload = Object.fromEntries(new FormData(event.currentTarget));
  try { await api("/api/v1/admin/companies", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload)}); location.reload(); }
  catch (error) { toast(`Empresa: ${error.message}`, true); }
}

async function addUser(event) {
  event.preventDefault();
  const payload = Object.fromEntries(new FormData(event.currentTarget));
  try { await api("/api/v1/admin/users", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload)}); event.currentTarget.reset(); toast("Usuário adicionado à empresa."); await loadSettings(); }
  catch (error) { toast(`Usuário: ${error.message}`, true); }
}

async function uploadCertificate(event) {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  try { await api("/api/v1/admin/certificate", {method:"POST", body:form}); event.currentTarget.reset(); state.auth = await api("/api/v1/auth/me"); state.csrf = state.auth.csrf_token; toast("Certificado validado e guardado com criptografia."); await loadSettings(); }
  catch (error) { toast(`Certificado: ${error.message}`, true); }
}

function switchEventType() {
  const form = $("#event-form");
  const type = currentEventType();
  const physical = type === "R-4010";
  $("#event-screen-code").textContent = type;
  $("#event-screen-title").textContent = physical ? "Pagamento ou crédito a beneficiário pessoa física" : "Pagamento ou crédito a beneficiário pessoa jurídica";
  $("#event-screen-description").textContent = physical ? "Informe os rendimentos pagos ou creditados à pessoa física." : "Informe os rendimentos pagos ou creditados à pessoa jurídica.";
  $("#beneficiary-info").textContent = physical ? "Para residentes no Brasil, informe o CPF do beneficiário. Para residente no exterior, informe o nome." : "Para residentes no Brasil, informe o CNPJ do beneficiário. Para residente no exterior, informe o nome.";
  $("#payments-requirement").textContent = physical ? "Natureza e data são obrigatórias em cada pagamento. Informe ao menos um pagamento ou plano de saúde." : "É obrigatório informar ao menos um pagamento; natureza e data também são obrigatórias.";
  const beneficiaryInput = form.elements.beneficiary_document;
  $("#beneficiary-document-text").textContent = physical ? "CPF do beneficiário" : "CNPJ do beneficiário";
  beneficiaryInput.value = "";
  form.elements.beneficiary_name.value = "";
  beneficiaryInput.placeholder = physical ? "00000000000" : "00000000000000";
  beneficiaryInput.removeAttribute("minlength");
  beneficiaryInput.removeAttribute("maxlength");
  beneficiaryInput.minLength = physical ? 11 : 14;
  beneficiaryInput.maxLength = physical ? 11 : 14;
  beneficiaryInput.pattern = physical ? "[0-9]{11}" : "[0-9A-Za-z]{14}";
  beneficiaryInput.inputMode = physical ? "numeric" : "text";
  $("#exempt-field").classList.toggle("hidden", physical);
  $("#payments").innerHTML = "";
  form.classList.remove("was-validated");
  addPayment();
  syncEventRequirements();
}

document.addEventListener("DOMContentLoaded", async () => {
  await loadAuth();
  $$("[data-view]").forEach(item=>item.addEventListener("click",()=>showView(item.dataset.view)));
  $$("[data-go]").forEach(item=>item.addEventListener("click",()=>showView(item.dataset.go)));
  $("#menu-toggle").addEventListener("click",event=>{event.stopPropagation();toggleMenu();});
  document.addEventListener("click",event=>{if(!event.target.closest("#nav"))toggleMenu(false);});
  document.addEventListener("keydown",event=>{if(event.key==="Escape")toggleMenu(false);});
  $("#footer-year").textContent = new Date().getFullYear();


  $("#add-payment").addEventListener("click",()=>addPayment());
  const eventForm = $("#event-form");
  eventForm.elements.rectification.addEventListener("change", syncEventRequirements);
  eventForm.elements.beneficiary_document.addEventListener("input", syncEventRequirements);
  eventForm.elements.beneficiary_name.addEventListener("input", syncEventRequirements);
  switchEventType();
  $("#event-form").addEventListener("submit",event=>{event.preventDefault();reviewPayload();});
  $("#preview-payload").addEventListener("click",reviewPayload); $("#confirm-create").addEventListener("click",createPendingEvent);
  $$('[data-close-dialog]').forEach(item=>item.addEventListener("click",()=>$("#review-dialog").close()));
  $$('[data-close-batch-dialog]').forEach(item=>item.addEventListener("click",()=>$("#batch-detail-dialog").close()));
  $$('[data-close-event-dialog]').forEach(item=>item.addEventListener("click",()=>$("#event-detail-dialog").close()));
  $("#event-detail-edit").addEventListener("click",()=>state.eventDetail && startEdit(state.eventDetail.id));
  $("#close-event-xml").addEventListener("click",()=>$("#event-xml-panel").classList.add("hidden"));
  $("#cancel-edit").addEventListener("click",()=>cancelEdit(true));
  $("#import-prepare").addEventListener("click",prepareImport);
  $("#import-report").addEventListener("click",downloadImportReport);
  $("#import-transmit-all").addEventListener("click",transmitAllImported);
  $("#back-button").addEventListener("click",goBack);
  $("#list-filters").addEventListener("submit",searchEventList);
  $("#list-clear").addEventListener("click",()=>{$("#list-filters").reset();$("#list-summary").textContent="";});
  $("#list-new").addEventListener("click",()=>{const config=EVENT_LISTS[state.listView];if(config?.newView)showView(config.newView);});
  $("#r2000-form").addEventListener("submit",submitServiceEvent);
  $("#add-invoice").addEventListener("click",()=>addInvoice());
  $("#r2000-form").elements.advanced_json.addEventListener("input",renderServiceTotals);
  window.addEventListener("popstate",event=>{navigationDepth=Math.max(0,navigationDepth-1);showView(event.state?.view||location.hash.slice(1)||"dashboard",{push:false});});
  $("#exclude-selected").addEventListener("click",excludeSelected);
  $("#event-detail-exclude").addEventListener("click",()=>state.eventDetail && requestExclusion([state.eventDetail.id]));
  $("#event-detail-correct").addEventListener("click",()=>state.eventDetail && startEdit(state.eventDetail.id,"correct"));
  $("#close-xml-preview").addEventListener("click",()=>$("#batch-xml-panel").classList.add("hidden"));
  $("#preflight-form").addEventListener("submit",runPreflight); $("#company-form").addEventListener("submit",addCompany); $("#user-form").addEventListener("submit",addUser); $("#certificate-form").addEventListener("submit",uploadCertificate); $("#import-form").addEventListener("submit",importWorkbook); $("#closing-form").addEventListener("submit",createClosing);
  ["responsible_name","responsible_cpf","responsible_phone","responsible_email"].forEach(name => $("#closing-form").elements[name].addEventListener("input", syncClosingRequirements));
  syncClosingRequirements();
  const r1000Form = $("#r1000-form");
  r1000Form.addEventListener("submit", createR1000);
  r1000Form.elements.operation.addEventListener("change", switchR1000Operation);
  r1000Form.elements.contributor_type.addEventListener("change", switchR1000Contributor);
  r1000Form.elements.efr_indicator.addEventListener("change", switchR1000EFR);
  r1000Form.elements.tax_classification.addEventListener("change", syncR1000Requirements);
  r1000Form.elements.legal_nature.addEventListener("input", syncR1000Requirements);
  ["contact_mobile","contact_landline"].forEach(name => r1000Form.elements[name].addEventListener("input", syncR1000Requirements));
  r1000Form.elements.new_validity_end.addEventListener("change", syncR1000Requirements);
  $("#sign-selected").addEventListener("click",signSelected); $("#batch-selected").addEventListener("click",batchSelected); $("#select-all-events").addEventListener("change",event=>$$('.event-check:not(:disabled)').forEach(item=>item.checked=event.target.checked));
  ["#event-filter-type","#event-filter-status","#event-filter-period"].forEach(selector=>$(selector).addEventListener("change",loadEvents));
  $("#event-filter-new").addEventListener("click",()=>{$("#event-filter-type").value="";$("#event-filter-status").value="generated";$("#event-filter-period").value="";loadEvents();});
  ["#batch-filter-type","#batch-filter-status","#batch-filter-period","#batch-filter-receipt"].forEach(selector=>$(selector).addEventListener("change",renderBatches));
  $("#batch-filter-reset").addEventListener("click",()=>{$("#batch-filter-type").value="";$("#batch-filter-status").value="";$("#batch-filter-period").value="";$("#batch-filter-receipt").value="";renderBatches();});
  $("#refresh-all").addEventListener("click",async()=>{await Promise.all([loadHealth(),loadEvents(),loadAllEvents(),loadBatches(),loadPipeline(),loadMonitor()]);toast("Dados atualizados.");}); $("#refresh-batches").addEventListener("click",loadBatches); $("#export-batches").addEventListener("click",exportBatches);
  const now=new Date();const month=`${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,"0")}`;$('input[name="period"]',$("#event-form")).value=month;$('input[name="period"]',$("#preflight-form")).value=month;$('input[name="period"]',$("#closing-form")).value=month;$('#r1000-form input[name="validity_start"]').value=month;switchR1000Operation();switchR1000Contributor();switchR1000EFR();
  $$("#pipeline-steps a").forEach(link=>link.addEventListener("click",event=>{event.preventDefault();$(link.getAttribute("href")).scrollIntoView({behavior:"smooth",block:"start"});}));
  history.replaceState({view: location.hash.slice(1) || "dashboard"}, "", location.hash || "#dashboard");
  if (location.hash.length > 1) showView(location.hash.slice(1), {push:false});
  await Promise.all([loadHealth(),loadEvents(),loadAllEvents(),loadBatches(),loadPipeline(),loadMonitor()]);
});
