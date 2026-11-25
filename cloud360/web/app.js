"use strict";

const $ = (id) => document.getElementById(id);
const providers = { aws: "AWS", azure: "Azure", gcp: "GCP", oci: "OCI" };
const canonicalStates = {
  READY: "Carga canônica v2 verificada",
  MISSING_SOURCE: "Carga canônica v2 bloqueada. O arquivo fonte ainda está ausente.",
  AWAITING_IMPORT: "Fonte v2 disponível. Aguardando importação.",
  INVALID_SOURCE: "Fonte v2 rejeitada pela validação.",
  INVALID_IMPORT: "Artefato canônico v2 rejeitado pela validação."
};
const evidenceStates = {
  NO_EVIDENCE: "Nenhuma execução registrada.",
  EVIDENCE_MISSING: "Artefato de evidência ausente neste workspace.",
  EVIDENCE_INVALID: "Artefato de evidência rejeitado pela validação."
};
const dateFormat = new Intl.DateTimeFormat("pt-BR", {dateStyle: "short", timeStyle: "short",
  timeZone: "America/Sao_Paulo"});

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function api(path, params = new URLSearchParams()) {
  const response = await fetch("/api/v1/" + path + (params.size ? "?" + params : ""));
  if (!response.ok) throw new Error("Falha ao consultar " + path);
  return response.json();
}

function showProvenance(catalog) {
  const source = {CANONICAL: "Catálogo canônico v2", HISTORICAL_PREVIEW: "Prévia histórica v1",
    UNAVAILABLE: "Catálogo indisponível"}[catalog.state];
  const notice = $("provenance");
  notice.replaceChildren(element("strong", source));
  if (catalog.source_sha256) {
    const hash = element("code", "SHA-256 " + catalog.source_sha256.substring(0, 12));
    hash.title = catalog.source_sha256;
    notice.append(" · ", hash);
  }
  notice.append(element("div", canonicalStates[catalog.v2_state]));
  notice.classList.toggle("ready", catalog.state === "CANONICAL");
}

async function overview() {
  try {
    const data = await api("overview");
    showProvenance(data.catalog);
    $("service-count").textContent = data.catalog.services ?? "—";
    $("capability-count").textContent = data.catalog.capabilities ?? "—";
    $("verified-count").textContent = data.verified_services ?? "—";
    const types = data.providers.flatMap((run) => run.observations.filter((o) => o.status === "OBSERVED"));
    $("type-count").textContent = types.length || "—";
  } catch {
    $("provenance").textContent = "Não foi possível consultar a origem do catálogo.";
  }
}

function serviceRow(service) {
  const row = element("tr");
  const name = element("td");
  name.append(element("strong", service.service_name), element("small", service.id));
  const status = element("td");
  const evidence = service.evidence;
  if (evidence) {
    const details = element("details");
    details.append(element("summary", "Prova local · " + evidence.verified_operations.length + " operações", "pill pass"));
    const ops = element("ul");
    for (const op of evidence.verified_operations) ops.append(element("li", op));
    details.append(element("p", evidence.image), element("code", evidence.run_id),
      element("small", "SHA-256 " + evidence.artifact_sha256), ops);
    status.append(details);
  } else {
    status.append(element("span", "Sem prova local", "pill"));
  }
  row.append(name, element("td", providers[service.provider]), element("td", service.category), status);
  row.setAttribute("role", "row");
  for (const cell of row.cells) cell.setAttribute("role", "cell");
  return row;
}

let page = 1;
let catalogRequest = 0;

async function services() {
  const sequence = ++catalogRequest;
  const params = new URLSearchParams({q: $("query").value.trim(), page,
    verified: $("verified").checked ? "1" : "0"});
  if ($("catalog-provider").value) params.set("provider", $("catalog-provider").value);
  $("catalog-results").textContent = "Carregando serviços…";
  $("prev").disabled = $("next").disabled = true;
  const empty = $("catalog-empty");
  try {
    const data = await api("catalog/services", params);
    if (sequence !== catalogRequest) return;
    $("services").replaceChildren(...data.items.map(serviceRow));
    const pages = Math.ceil(data.total / data.limit);
    const label = data.total === 1 ? "serviço" : "serviços";
    $("catalog-results").textContent = pages ? `${data.total} ${label} · Página ${data.page} de ${pages}` : "0 serviços";
    empty.hidden = data.items.length > 0;
    empty.textContent = data.catalog.state === "UNAVAILABLE" ? "Catálogo indisponível neste workspace." :
      "Nenhum serviço corresponde aos filtros.";
    $("prev").disabled = data.page <= 1;
    $("next").disabled = data.page >= pages;
  } catch {
    if (sequence !== catalogRequest) return;
    $("services").replaceChildren();
    empty.hidden = false;
    empty.textContent = "Não foi possível carregar os serviços.";
    $("catalog-results").textContent = "Falha na consulta.";
  }
}

function runCard(run) {
  const card = element("article", undefined, "run");
  card.append(element("h3", providers[run.provider]));
  if (run.state !== "HISTORICAL") {
    card.append(element("p", evidenceStates[run.state], "run-meta"));
    return card;
  }
  card.append(element("p", run.connection_state === "CLOSED" ? "Conexão encerrada · teardown verificado" :
    "Execução histórica · encerramento sem confirmação", "run-meta"));
  card.append(element("p", dateFormat.format(new Date(run.finished_utc)) + " (Brasília)", "run-meta"),
    element("code", run.run_id));
  if (run.observations.length === 0) card.append(element("p", "Este momento não foi observado.", "observation"));
  for (const obs of run.observations) {
    const block = element("div", undefined, "observation");
    block.append(element("strong", obs.kind));
    if (obs.status === "STALE") {
      block.append(element("p", "Observação desatualizada. Consulte o último snapshot disponível."));
    } else if (obs.resources.length === 0) {
      block.append(element("p", `0 recursos observados · ${obs.removed} ${obs.removed === 1 ? "removido" : "removidos"}`));
    } else {
      const items = element("ul");
      for (const resource of obs.resources) items.append(element("li", resource.name));
      block.append(items);
    }
    card.append(block);
  }
  return card;
}

let inventoryRequest = 0;
async function inventory() {
  const sequence = ++inventoryRequest;
  const params = new URLSearchParams({stage: $("stage").value});
  if ($("inventory-provider").value) params.set("provider", $("inventory-provider").value);
  try {
    const data = await api("inventory", params);
    if (sequence !== inventoryRequest) return;
    $("inventory-runs").replaceChildren(...data.runs.map(runCard));
    $("inventory-status").textContent = "";
  } catch {
    if (sequence !== inventoryRequest) return;
    $("inventory-runs").replaceChildren();
    $("inventory-status").textContent = "Não foi possível carregar o inventário.";
  }
}

$("filters").addEventListener("submit", (event) => {
  event.preventDefault();
  page = 1;
  services();
});
for (const filter of ["catalog-provider", "verified"]) $(filter).addEventListener("change", () => {
  page = 1;
  services();
});
$("prev").addEventListener("click", () => { page--; services(); });
$("next").addEventListener("click", () => { page++; services(); });
$("stage").addEventListener("change", inventory);
$("inventory-provider").addEventListener("change", inventory);
overview();
services();
inventory();

const goldStates = {
  NO_EVIDENCE: "Nenhuma execução Gold registrada.",
  EVIDENCE_MISSING: "O Parquet ou o relatório Gold está ausente neste workspace.",
  EVIDENCE_INVALID: "A evidência Gold foi rejeitada pela validação.",
  DEPENDENCY_UNAVAILABLE: "PyArrow está indisponível. Consulte o runbook para habilitar a leitura Gold."
};
const goldLabels = ["Tenant", "Dia UTC", "Compras", "Clientes únicos", "Valor de origem"];
const integerFormat = new Intl.NumberFormat("pt-BR");

function minorUnits(value) {
  const cents = BigInt(value);
  const absolute = cents < 0n ? -cents : cents;
  return (cents < 0n ? "-" : "") + integerFormat.format(absolute / 100n) + ","
    + (absolute % 100n).toString().padStart(2, "0");
}

function goldRow(row) {
  const tr = element("tr");
  tr.setAttribute("role", "row");
  const cells = [row.tenant_id, row.activity_date.split("-").reverse().join("/"),
    row.purchases, row.unique_customers, minorUnits(row.amount_minor)];
  for (const [index, value] of cells.entries()) {
    const cell = element("td", value);
    cell.setAttribute("role", "cell");
    cell.dataset.label = goldLabels[index];
    tr.append(cell);
  }
  return tr;
}

async function gold() {
  const status = $("gold-status");
  try {
    const data = await api("data/activity/gold");
    if (data.state !== "HISTORICAL") {
      status.textContent = goldStates[data.state] ?? "Estado da evidência Gold desconhecido.";
      return;
    }
    status.textContent = "Evidência histórica verificada · Valores na unidade do evento de origem";
    $("gold-purchases").textContent = data.totals.purchases;
    $("gold-total").textContent = minorUnits(data.totals.amount_minor);
    $("gold-groups").textContent = data.totals.groups;
    $("gold-rows").replaceChildren(...data.items.map(goldRow));
    const source = data.provenance;
    for (const [label, value] of [
      ["Execução Gold", source.run_id],
      ["Origem Bronze", source.bronze_run_id],
      ["Concluído", dateFormat.format(new Date(source.utc)) + " (Brasília)"],
      ["Commit", source.source_commit],
      ["SHA-256 do Parquet", source.sha256]
    ]) {
      const dd = element("dd");
      dd.append(element("code", value));
      $("gold-provenance").append(element("dt", label), dd);
    }
    $("gold-content").hidden = false;
  } catch {
    status.textContent = "Não foi possível consultar os agregados Gold.";
  }
}

gold();
