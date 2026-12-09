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
  const source = {CANONICAL: "Catálogo canônico v2", CURRENT_V1: "Catálogo v1 com as provas de hoje",
    HISTORICAL_PREVIEW: "Prévia histórica v1",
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
    proofLabels = data.proof_level_labels ?? {};
    if ($("proven-count")) $("proven-count").textContent = data.proven_services ?? "—";
    if ($("proof-levels") && data.proof_levels) {
      $("proof-levels").replaceChildren(...Object.entries(data.proof_levels).map(([level, n]) => {
        const box = element("div");
        box.append(element("dt", proofLabels[level] ?? level), element("dd", n));
        return box;
      }));
    }
    const types = data.providers.flatMap((run) => run.observations.filter((o) => o.status === "OBSERVED"));
    $("type-count").textContent = types.length || "—";
  } catch {
    $("provenance").textContent = "Não foi possível consultar a origem do catálogo.";
  }
}

let proofLabels = {};
const proofTones = {REAL_ACTIVE: "pass", REAL_VALIDATED: "pass", DATA_PLANE_VERIFIED_LOCAL: "pass",
  EMULATOR_CONTROL_PLANE: "warn", LOCAL_CONTRACT: "warn", PATTERN_OSS_LOCAL: "off", NOT_VERIFIED: ""};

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
  } else if (!(service.proofs ?? []).length) {
    status.append(element("span", "Sem prova", "pill"));
  }
  if ((service.proofs ?? []).length) {
    const details = element("details");
    details.append(element("summary", proofLabels[service.proof_level] ?? service.proof_level,
      "pill " + (proofTones[service.proof_level] ?? "")));
    const list = element("ul");
    for (const proof of service.proofs) {
      list.append(element("li", `${proofLabels[proof.level] ?? proof.level}: ${proof.proves}` +
        (proof.run_id ? ` (${proof.run_id})` : ` (${proof.evidence_key})`)));
    }
    details.append(list);
    status.append(details);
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
    verified: $("verified").checked ? "1" : "0", proven: $("proven")?.checked ? "1" : "0"});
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
for (const filter of ["catalog-provider", "verified", "proven"]) $(filter).addEventListener("change", () => {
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

const statusLabels = {
  LOCALLY_TESTED: "Testado localmente", EMULATOR_API: "API emulada", DOCUMENTED: "Documentado",
  REAL_CONNECTION_PENDING: "Conexão real pendente", AWS_REAL_HISTORICAL: "AWS real (histórico)",
  LOCAL_RUNTIME: "Runtime local", PLANNED: "Planejado", NOT_SUPPORTED: "Não suportado",
  E2E_VALIDATED: "Validado ponta a ponta", CONTRACT_TESTED: "Contrato testado", MOCKED: "Simulado (mock)",
  STUBBED: "Stub", BLOCKED: "Bloqueado", NOT_IMPLEMENTED: "Não implementado"
};
const moduleClassLabels = {ACTIVE_REAL: "Real ativo", OFF_AFTER_VALIDATION: "Real desligado após validação",
  HISTORICAL_EVIDENCE: "Evidência histórica", EMULATED: "Emulado", SIMULATED: "Simulado (dados sintéticos)",
  ON_DEMAND: "Sob demanda (local)"};
const moduleClassTones = {ACTIVE_REAL: "pass", OFF_AFTER_VALIDATION: "off", HISTORICAL_EVIDENCE: "off",
  EMULATED: "warn", SIMULATED: "warn", ON_DEMAND: "off"};
const decimal = new Intl.NumberFormat("pt-BR", {maximumFractionDigits: 3});

function labelledRow(labels, values, classes = []) {
  const tr = element("tr");
  tr.setAttribute("role", "row");
  values.forEach((value, index) => {
    const cell = element("td");
    cell.setAttribute("role", "cell");
    cell.dataset.label = labels[index];
    if (value instanceof Node) cell.append(value); else cell.textContent = value;
    if (classes[index]) cell.className = classes[index];
    tr.append(cell);
  });
  return tr;
}

function pill(text, kind) {
  return element("span", text, "pill" + (kind ? " " + kind : ""));
}

let platformModules = [];
let platformEnvLabels = {};
function renderModules() {
  const layer = $("platform-layer").value;
  const labels = ["Módulo", "Camada", "Estado", "Ambientes", "Evidência", "Depende de"];
  const rows = platformModules.filter((m) => !layer || m.layer === layer).map((m) => {
    const name = element("div");
    name.append(element("strong", m.id), element("small", m.name));
    const state = element("div");
    state.append(pill(statusLabels[m.status] ?? m.status, m.status === "REAL_CONNECTION_PENDING" ? "warn" : ""), " ",
      pill(moduleClassLabels[m.classification] ?? m.classification, moduleClassTones[m.classification] ?? ""));
    const envs = (m.environments || ["LOCAL"]).map((e) => platformEnvLabels[e] ?? e).join(", ");
    return labelledRow(labels, [name, m.layer, state, envs, (m.evidence || []).join(", ") || "—",
      (m.depends_on || []).join(", ") || "—"]);
  });
  $("platform-rows").replaceChildren(...rows);
}

async function platformSection() {
  try {
    const data = await api("platform/modules");
    platformModules = data.modules;
    platformEnvLabels = data.environment_labels ?? {};
    const envText = Object.entries(data.environment_counts ?? {}).map(([env, n]) => `${platformEnvLabels[env] ?? env} ${n}`).join(" · ");
    $("platform-status").textContent = `${data.modules.length} módulos em ${Object.keys(data.layers).length} camadas · ambientes: ${envText || data.environment}`;
    const classBoxes = Object.entries(data.class_counts ?? {}).map(([cls, count]) => {
      const box = element("div", undefined, "class-count");
      box.append(element("dt", moduleClassLabels[cls] ?? cls), element("dd", count));
      return box;
    });
    $("platform-counts").replaceChildren(...classBoxes, ...Object.entries(data.status_counts).map(([status, count]) => {
      const box = element("div");
      box.append(element("dt", statusLabels[status] ?? status), element("dd", count));
      return box;
    }));
    const select = $("platform-layer");
    for (const [layer, members] of Object.entries(data.layers)) {
      if (members.length) select.append(new Option(`${layer} (${members.length})`, layer));
    }
    select.addEventListener("change", renderModules);
    renderModules();
  } catch {
    $("platform-status").textContent = "Não foi possível consultar o registro de módulos.";
  }
}

async function observabilitySection() {
  const status = $("obs-status");
  try {
    const data = await api("observability");
    if (data.state !== "HISTORICAL_EVIDENCE") {
      status.textContent = evidenceStates[data.state] ?? "Estado da evidência desconhecido.";
      return;
    }
    const checks = Object.entries(data.checks);
    const passed = checks.filter(([, value]) => value === "PASS").length;
    status.textContent = "Evidência histórica verificada por SHA-256 · laboratório local, workload sintético";
    $("obs-result").textContent = `${passed}/${checks.length}`;
    $("obs-mttd").textContent = data.timing?.mttd_s != null ? decimal.format(data.timing.mttd_s) + " s" : "—";
    $("obs-mttr").textContent = data.timing?.mttr_s != null ? decimal.format(data.timing.mttr_s) + " s" : "—";
    $("obs-cause").textContent = data.aiops?.incident?.probable_cause ?? "—";
    $("obs-checks").replaceChildren(...checks.map(([name, value]) =>
      element("li", name.replaceAll("_", " "), value === "PASS" ? "" : "fail")));
    $("obs-meta").textContent = `Execução ${data.run_id} · modo ${data.mode} · commit ${data.source_commit.substring(0, 7)} · `
      + dateFormat.format(new Date(data.finished_utc)) + " (Brasília)";
    $("obs-content").hidden = false;
  } catch {
    status.textContent = "Não foi possível consultar a prova de observabilidade.";
  }
}

const oneDecimal = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });

function aiopsVps(vps) {
  if (!vps || vps.state !== "REAL_READ_ONLY") return;
  const pct = (value) => value == null ? "—" : `${oneDecimal.format(value * 100)}%`;
  const facts = [];
  const { watch, drill, replay } = vps;
  if (watch?.latest) {
    const l = watch.latest;
    facts.push(["Observação", `${watch.status} · ${watch.finished_utc ?? ""}`],
      ["CPU · memória · disco", `${pct(l.cpu_busy)} · ${pct(l.memory_used)} · ${pct(l.disk_used)}`],
      ["Latência p95 da vitrine", l.p95_latency_s == null ? "—" : `${oneDecimal.format(l.p95_latency_s * 1000)} ms`],
      ["Sinais anômalos", watch.anomalous?.length ? watch.anomalous.join(", ") : "Nenhum"],
      ["Ações automáticas", "Nenhuma: só recomenda, alvos na VPS bloqueados pela política"]);
  }
  const m = drill?.measured;
  if (m) {
    facts.push(["Simulado de queda da vitrine", drill.status],
      ["Detecção (Prometheus · AIOps)", `${decimal.format(m.mttd_prometheus_s)} s · ${decimal.format(m.mttd_aiops_s)} s`],
      ["Alerta da regra disparou em", m.alert_firing_s == null ? "—" : `${decimal.format(m.alert_firing_s)} s`],
      ["Tempo fora do ar no simulado", `${decimal.format(m.downtime_s)} s`]);
  }
  if (replay?.top_hypothesis) facts.push(["Causa raiz apontada no replay", `${replay.top_hypothesis} · ${replay.status}`]);
  if (!facts.length) return;
  $("aiops-vps-status").textContent = "Métricas reais do Prometheus da VPS, lidas por túnel SSH privado. Nenhuma ação é executada sem aprovação.";
  $("aiops-vps-facts").replaceChildren(...facts.flatMap(([label, value]) => [element("dt", label), element("dd", String(value))]));
  $("aiops-vps").hidden = false;
}

async function aiopsSection() {
  const status = $("aiops-status");
  try {
    const data = await api("aiops/evaluation");
    if (data.state !== "HISTORICAL_EVIDENCE") {
      status.textContent = evidenceStates[data.state] ?? "Estado da avaliação desconhecido.";
      return;
    }
    status.textContent = `${data.scenarios} cenários sintéticos · ${data.scope}`;
    const labels = ["Detector", "Família", "Precisão", "Recall", "F1", "MTTD (s)"];
    const rows = Object.entries(data.detection).sort((a, b) => b[1].f1 - a[1].f1).map(([name, row]) =>
      labelledRow(labels, [name === data.best_detector ? pill(name, "pass") : name, row.family,
        decimal.format(row.precision), decimal.format(row.recall), decimal.format(row.f1),
        row.mttd_s == null ? "—" : decimal.format(row.mttd_s)]));
    $("aiops-rows").replaceChildren(...rows);
    const facts = [
      ["RCA top-1 (grafo + tempo)", decimal.format(data.rca.graph_temporal.top1)],
      ["RCA top-1 (só temporal)", decimal.format(data.rca.temporal_only_baseline.top1)],
      ["Melhor forecast (MASE)", `${data.forecast.best} · ${decimal.format(data.forecast.mean_mase[data.forecast.best])}`],
      ["Aviso de saturação a tempo", Object.entries(data.forecast.saturation_warning_in_time_rate)
        .map(([name, rate]) => `${name} ${decimal.format(rate * 100)}%`).join(" · ")],
      ["Supera o limiar estático", data.improves_on_traditional ? "Sim" : "Não"]
    ];
    $("aiops-facts").replaceChildren(...facts.flatMap(([label, value]) => [element("dt", label), element("dd", value)]));
    $("aiops-content").hidden = false;
    aiopsVps(data.real_vps);
  } catch {
    status.textContent = "Não foi possível consultar a avaliação AIOps.";
  }
  aiopsStudy();
}

async function aiopsStudy() {
  const status = $("aiops-study-status");
  try {
    const data = await api("aiops/study");
    if (data.state !== "HISTORICAL_EVIDENCE") return;
    const pct = (value) => value == null ? "—" : `${oneDecimal.format(value * 100)}%`;
    const num = (value) => value == null ? "—" : decimal.format(value);
    status.textContent = `Execução ${data.run_id} · ${data.status} · ${data.floor.series} séries de saturação e `
      + `${data.incidents.runs} incidentes sintéticos (sementes de validação a partir de ${data.floor.seed_offset}); `
      + "não descrevem produção.";
    const labels = ["Política", "Família", "F1 acionável", "Recall", "Alarmes falsos / 1000 pontos", "MTTD (min)"];
    $("aiops-study-rows").replaceChildren(...data.floor.policies.map((row) => labelledRow(labels, [
      row.policy === data.floor.deployed ? pill(`${row.policy} (na VPS)`, "pass") : row.policy, row.family,
      num(row.f1), pct(row.recall), num(row.false_alarms_per_1000_points), num(row.mttd_steps_mean)])));
    const t = data.incidents.totals;
    const methods = ["watch", "watch_effect", "static_baseline"];
    const measures = [["Detecção", "detection_rate", pct], ["RCA top-1", "rca_top1", pct], ["RCA top-3", "rca_top3", pct],
      ["Execuções com declaração falsa", "false_incident_rate", pct], ["MTTD médio (s)", "mttd_s_mean", num]];
    const incidentLabels = ["Medida", "Regra da VPS", "Regra + piso de efeito", "Base estática"];
    $("aiops-study-incidents").replaceChildren(...measures.map(([label, key, format]) =>
      labelledRow(incidentLabels, [label, ...methods.map((method) => format(t[method]?.[key]))])));
    const facts = [["Regra adotada na VPS", `${data.floor.deployed} (antes ${data.floor.previous}; F1 +${num(data.floor.deployed_vs_previous_f1)})`]];
    if (data.drill) {
      facts.push(["Simulado real: Prometheus antes do AIOps", `${num(data.drill.prometheus_before_aiops_s)} s`],
        ["Simulado real: AIOps até o disparo do alerta", `${num(data.drill.gap_aiops_to_firing_s)} s, ${pct(data.drill.share_of_gap_explained_by_for)} explicados pelo for: ${data.drill.rule_for_s / 60} min da regra`]);
    }
    facts.push(...Object.entries(data.local_evidence).map(([name, group]) =>
      [`Provas locais · ${name}`, `${group.pass}/${group.total} verificações aprovadas`]));
    $("aiops-study-facts").replaceChildren(...facts.flatMap(([label, value]) => [element("dt", label), element("dd", String(value))]));
    $("aiops-study-findings").replaceChildren(...data.findings.map((text) => element("li", text)));
    $("aiops-study").hidden = false;
  } catch {
    status.textContent = "Não foi possível consultar o estudo do AIOps.";
  }
}

const eventNames = {registered: "Registrada", rejected: "Recusada", gate: "Gate avaliado", promoted: "Promovida",
  promotion_refused: "Promoção negada", rolled_back: "Rollback", drift_alert: "Alerta de drift"};

async function loadbalancerSection() {
  const status = $("lb-status");
  try {
    const data = await api("loadbalancer");
    if (data.state !== "HISTORICAL_EVIDENCE") {
      status.textContent = evidenceStates[data.state] ?? "Estado da prova desconhecido.";
      return;
    }
    const c = data.comparison;
    status.textContent = `${c.vus} usuários virtuais por ${c.duration_s} s · ${data.replicas} réplicas · ${data.algorithm}`;
    const labels = ["Alvo", "Requisições", "Req/s", "Atendidas", "Recusadas (503)", "Falhas", "p95 (ms)"];
    const rows = [["Uma réplica", c.single_replica], ["HAProxy + 3 réplicas", c.three_replicas_haproxy]].map(
      ([name, row]) => labelledRow(labels, [name, integerFormat.format(row.requests), decimal.format(row.rps),
        integerFormat.format(row.ok), integerFormat.format(row.shed_503),
        row.failed_rate ? pill(decimal.format(row.failed_rate * 100) + "%", "fail") : pill("0%", "pass"),
        decimal.format(row.p95_ms)]));
    $("lb-rows").replaceChildren(...rows);
    const f = data.failover;
    const facts = [
      ["Atendidas a mais com o balanceador", decimal.format(c.goodput_ratio) + "×"],
      ["Réplica caída detectada em", decimal.format(f.down_detection_s) + " s"],
      ["Retorno da réplica em", decimal.format(f.rejoin_s) + " s"],
      ["Falhas durante a queda", `${decimal.format((f.failed_rate ?? 0) * 100)}% de ${integerFormat.format(f.requests ?? 0)}`],
      ["Distribuição (r1 · r2 · r3)", Object.values(data.distribution ?? {}).map((v) => integerFormat.format(v)).join(" · ")],
      ["Imagem", data.image ?? "—"]
    ];
    $("lb-facts").replaceChildren(...facts.flatMap(([label, value]) => [element("dt", label), element("dd", value)]));
    $("lb-content").hidden = false;
  } catch {
    status.textContent = "Não foi possível consultar a prova do balanceador.";
  }
}

async function tenantsSection() {
  const status = $("tenants-status");
  try {
    const data = await api("tenants");
    if (data.state !== "HISTORICAL_EVIDENCE") {
      status.textContent = evidenceStates[data.state] ?? "Estado da prova desconhecido.";
      return;
    }
    status.textContent = `Prova ${data.status} · quotas aplicadas pelo HAProxy por X-Tenant-Id`;
    const labels = ["Tenant", "Quota (req/s)", "Admitidas (req/s)", "Atendidas", "Recusadas (429)"];
    $("tenants-rows").replaceChildren(...Object.entries(data.plans).map(([tenant, row]) =>
      labelledRow(labels, [tenant, integerFormat.format(row.quota_rps), decimal.format(row.admitted_rps),
        integerFormat.format(row.ok), integerFormat.format(row.quota_429)])));
    const n = data.noisy_neighbour;
    const facts = [
      ["Vítima (tenant-medium)", `${integerFormat.format(n.victim_rate_rps)} req/s fixas contra ${n.flood_vus} VUs do tenant-small`],
      ["p95 da vítima sozinha", decimal.format(n.victim_alone.p95_ms) + " ms"],
      ["p95 da vítima, inundação sem quota", decimal.format(n.without_quota.p95_ms) + " ms"],
      ["p95 da vítima, inundação com quota", decimal.format(n.with_quota.p95_ms) + " ms"],
      ["Falhas da vítima com quota", decimal.format((n.with_quota.failed_rate ?? 0) * 100) + "%"]
    ];
    $("tenants-facts").replaceChildren(...facts.flatMap(([label, value]) => [element("dt", label), element("dd", value)]));
    $("tenants-content").hidden = false;
  } catch {
    status.textContent = "Não foi possível consultar a prova multi-tenant.";
  }
}

async function mlopsSection() {
  const status = $("mlops-status");
  try {
    const data = await api("mlops/registry");
    if (data.state !== "HISTORICAL_EVIDENCE") {
      status.textContent = evidenceStates[data.state] ?? "Estado do registro desconhecido.";
      return;
    }
    status.textContent = `Campeão ${data.champion} · prova ${data.status} · modelo real fora do escopo (${data.real_model?.approval_status ?? "—"})`;
    const labels = ["Evento", "Quantidade"];
    $("mlops-rows").replaceChildren(...Object.entries(data.events).map(([name, count]) =>
      labelledRow(labels, [eventNames[name] ?? name, integerFormat.format(count)])));
    const facts = [
      ["Gate do candidato", `${data.gate.version} · AUC ${decimal.format(data.gate.candidate_auc)} contra ${decimal.format(data.gate.champion_auc)}`],
      ["Motivos de recusa exercitados", data.refusals.join(", ")],
      ...Object.entries(data.drift).map(([name, row]) =>
        [name === "stable_window" ? "Drift · janela estável" : "Drift · janela deslocada", `${row.status} · PSI ${decimal.format(row.max_psi)}`])
    ];
    $("mlops-facts").replaceChildren(...facts.flatMap(([label, value]) => [element("dt", label), element("dd", value)]));
    $("mlops-content").hidden = false;
  } catch {
    status.textContent = "Não foi possível consultar o registro de modelos.";
  }
}

const backendNames = {bm25: "BM25 (stdlib)", omnimind: "Denso · retriever OmniMind (Chroma)", hybrid: "Híbrido · RRF"};
const refusalNames = {
  prompt_injection: "injeção", action_requires_human_review: "ação → revisão humana",
  pii_in_question: "PII na pergunta", unknown_tenant_or_role: "tenant desconhecido"
};

async function ragSection() {
  const status = $("rag-status");
  try {
    const data = await api("rag");
    if (data.state !== "HISTORICAL_EVIDENCE") {
      status.textContent = evidenceStates[data.state] ?? "Estado da prova desconhecido.";
      return;
    }
    status.textContent = `Prova ${data.status} · ${integerFormat.format(data.corpus.chunks)} trechos de ${integerFormat.format(data.corpus.sources)} fontes · nenhum LLM`;
    const labels = ["Backend", "Perguntas", "Acerto no top 3", "Respostas corretas", "Respostas erradas", "Latência p50"];
    const percent = (value) => decimal.format(value * 100) + "%";
    $("rag-rows").replaceChildren(...Object.entries(data.backends).map(([name, row]) =>
      labelledRow(labels, [backendNames[name] ?? name, integerFormat.format(row.cases), percent(row.hit_at_3),
        percent(row.answer_accuracy), integerFormat.format(row.wrong_answers ?? 0), decimal.format(row.latency_ms_p50) + " ms"])));
    const facts = [
      ["Pergunta sobre dados de outro tenant", data.boundary_refusal === "no_supporting_source" ? "abstenção, sem fonte" : String(data.boundary_refusal)],
      ["Trechos com injeção em quarentena", integerFormat.format(data.poisoned_quarantined)],
      ["PII redigido na resposta", integerFormat.format(data.pii_redactions ?? 0)],
      ["Recusas exercitadas", Object.values(data.refusals ?? {}).map((r) => refusalNames[r] ?? r).join(", ")],
      ["Trilha de auditoria", `${integerFormat.format(data.audit?.entries ?? 0)} entradas encadeadas por hash`]
    ];
    const study = data.retrieval_study;
    if (study?.state === "HISTORICAL_EVIDENCE") {
      const chosen = study.decision.candidate;
      const hits = (row) => ["grounded", "independent", "known_items"].map((s) => percent(row[s])).join(" / ");
      facts.push(["Estudo de recuperação (só vetorial)", `${study.run_id} · ${study.corpus.over_model_window} de ${study.corpus.chunks} trechos passavam dos ${study.corpus.model_max_tokens} tokens do modelo`],
        ["Indexação adotada", chosen ? `${chosen}: acerto no top 3 ${hits(study.variants[chosen].vector)} (portão / independentes / itens conhecidos); antes ${hits(study.variants.baseline.vector)}` : "nenhuma variante passou na regra"],
        ["Variantes rejeitadas pela regra pré-registrada", Object.entries(study.decision.rejections).filter(([, why]) => why.length).map(([name]) => name).join(", ") || "nenhuma"]);
    }
    const failed = Object.entries(data.checks ?? {}).filter(([, result]) => result === "FAIL").map(([name]) => name);
    if (failed.length) facts.unshift(["Checagens que falharam", failed.join(", ")]);
    $("rag-facts").replaceChildren(...facts.flatMap(([label, value]) => [element("dt", label), element("dd", value)]));
    $("rag-content").hidden = false;
  } catch {
    status.textContent = "Não foi possível consultar a prova de RAG.";
  }
}

const experimentNames = {
  dependency_loss: "Banco pausado (perda de dependência)", memory_pressure: "Pressão de memória (OOM contido)",
  restore_drill_single: "Restore · um backup", restore_drill_periodic: "Restore · backup a cada 2 s"
};

function experimentMeasure(name, m) {
  const seconds = (value) => value == null ? "—" : decimal.format(value) + " s";
  if (name === "dependency_loss") return `recuperou em ${seconds(m.recovery_s)} · escritas confirmadas perdidas: ${integerFormat.format(m.lost_acknowledged_count ?? 0)} de ${integerFormat.format(m.acknowledged ?? 0)}`;
  if (name === "memory_pressure") return `banco vizinho saudável em ${integerFormat.format(m.neighbour_healthy ?? 0)} de ${integerFormat.format(m.neighbour_checks ?? 0)} checagens`;
  return `RTO ${seconds(m.rto_s)} · RPO ${seconds(m.rpo_s)} · ${integerFormat.format(m.lost_rows ?? 0)} linhas perdidas`;
}

async function chaosSection() {
  const status = $("chaos-status");
  try {
    const data = await api("chaos");
    if (data.state !== "HISTORICAL_EVIDENCE") {
      status.textContent = evidenceStates[data.state] ?? "Estado da prova desconhecido.";
      return;
    }
    status.textContent = `Prova ${data.status} · ${Object.keys(data.experiments).length} experimentos no perfil chaos, sem portas no host`;
    const labels = ["Experimento", "Resultado", "Prazo", "Rollback após", "Medida principal"];
    $("chaos-rows").replaceChildren(...Object.entries(data.experiments).map(([name, row]) =>
      labelledRow(labels, [experimentNames[name] ?? name, row.status, decimal.format(row.max_seconds) + " s",
        decimal.format(row.rolled_back_after_s) + " s", experimentMeasure(name, row.measured)])));
    const rpo = data.rpo_comparison ?? {};
    const facts = [
      ["RPO com um backup", decimal.format(rpo.single_backup_rpo_s) + " s"],
      ["RPO com backup a cada " + rpo.periodic_interval_s + " s", decimal.format(rpo.periodic_backup_rpo_s) + " s"],
      ["Backup truncado", data.checks.truncated_backup_detected === "PASS" ? "detectado e recusado" : "não verificado"]
    ];
    $("chaos-facts").replaceChildren(...facts.flatMap(([label, value]) => [element("dt", label), element("dd", value)]));
    $("chaos-content").hidden = false;
  } catch {
    status.textContent = "Não foi possível consultar a prova de chaos.";
  }
}

const architectureNames = {
  fargate_baseline: "Fargate · tamanho padrão", fargate_right_sized: "Fargate · right-sizing", lambda: "Lambda"
};
const usd = new Intl.NumberFormat("pt-BR", {style: "currency", currency: "USD", maximumFractionDigits: 2});
const usdSmall = new Intl.NumberFormat("pt-BR", {style: "currency", currency: "USD", maximumFractionDigits: 4});

async function finopsSection() {
  const status = $("finops-status");
  try {
    const data = await api("finops");
    if (data.state !== "HISTORICAL_EVIDENCE") {
      status.textContent = evidenceStates[data.state] ?? "Estado da prova desconhecido.";
      return;
    }
    const m = data.measured;
    status.textContent = `Prova ${data.status} · custo cobrado R$ 0 · ${decimal.format(m.rps)} req/s medidas, projetadas para 730 h`;
    const labels = ["Arquitetura", "Dimensionamento", "US$/mês (hipotético)", "US$ por milhão de inferências"];
    $("finops-rows").replaceChildren(...Object.entries(data.architectures).map(([name, row]) =>
      labelledRow(labels, [architectureNames[name] ?? name,
        row.tasks ? `${row.tasks} × ${decimal.format(row.vcpu)} vCPU / ${decimal.format(row.gb)} GB` : `${row.memory_mb} MB · ${row.billed_ms} ms por requisição`,
        usd.format(row.cost), usdSmall.format(row.cost_per_million_inferences)])));
    const w = data.waste;
    const facts = [
      ["CPU medida sob carga", `${decimal.format(m.cores_under_load)} núcleo · ociosa ${decimal.format(m.cores_idle)}`],
      ["Uso de CPU no tamanho padrão", decimal.format(w.baseline_cpu_utilisation * 100) + "%"],
      ["Capacidade paga e não usada (padrão)", usd.format(w.baseline_unused_capacity_cost) + "/mês"],
      ["Economia do right-sizing", usd.format(w.right_sizing_saving) + "/mês"],
      ["Lambda fica mais barato abaixo de", decimal.format(data.breakeven_rps_vs_right_sized) + " req/s"],
      ...Object.entries(data.tenants ?? {}).map(([tenant, row]) =>
        [`Rateio · ${tenant}`, `${decimal.format(row.share * 100)}% · ${usd.format(row.fargate_right_sized)}/mês no right-sizing`])
    ];
    $("finops-facts").replaceChildren(...facts.flatMap(([label, value]) => [element("dt", label), element("dd", value)]));
    $("finops-content").hidden = false;
  } catch {
    status.textContent = "Não foi possível consultar a prova de FinOps.";
  }
}

function showEvidenceState(status, data) {
  if (data.state === "HISTORICAL_EVIDENCE") return true;
  status.textContent = evidenceStates[data.state] ?? "Estado da prova desconhecido.";
  return false;
}

function fillFacts(id, facts) {
  $(id).replaceChildren(...facts.flatMap(([label, value]) => [element("dt", label), element("dd", value)]));
}

async function biSection() {
  const status = $("bi-status");
  try {
    const data = await api("bi");
    if (!showEvidenceState(status, data)) return;
    const panels = Object.entries(data.dashboard.panels ?? {});
    status.textContent = `Prova ${data.status} · ${panels.length} painéis consultados pela API do Grafana`;
    $("bi-rows").replaceChildren(...panels.map(([title, rows]) => labelledRow(["Painel", "Linhas"], [title, String(rows)])));
    const totals = data.reconciliation?.gold_parquet ?? {};
    fillFacts("bi-facts", [
      ["Gold (Parquet)", `${totals.groups ?? "?"} grupo(s) · ${totals.purchases ?? "?"} compra(s)`],
      ...(data.recommendations ?? []).map((text, index) => [`Recomendação ${index + 1}`, text])
    ]);
    $("bi-content").hidden = false;
  } catch {
    status.textContent = "Não foi possível consultar a prova de BI.";
  }
}

async function marketSection() {
  const status = $("mercado-status");
  try {
    const data = await api("market");
    if (!showEvidenceState(status, data)) return;
    const s = data.summary;
    status.textContent = `Prova ${data.status} · ${s.proven_coverage} capacidades com prova local · amostra de ${data.sample.sample_size} vagas`;
    const labels = ["Capacidade", "Demanda na amostra", "Nível", "Pontuação"];
    $("mercado-rows").replaceChildren(...data.next_up.map(row => labelledRow(labels,
      [`${row.id} · ${row.capability}`, `${row.demand}/${data.sample.sample_size}`, row.level, decimal.format(row.score)])));
    fillFacts("mercado-facts", [
      ["Cobertura documental", s.documented_coverage],
      ["Citadas na amostra / com prova", `${s.with_demand_in_sample} / ${s.with_demand_and_proof}`],
      ["Famílias na amostra", Object.keys(data.families_in_sample).join(", ")],
      ["Famílias fora da amostra", data.families_not_in_sample.join(", ")]
    ]);
    $("mercado-content").hidden = false;
  } catch {
    status.textContent = "Não foi possível consultar a matriz de mercado.";
  }
}

async function creditRiskSection() {
  const status = $("credito-status");
  try {
    const data = await api("credit-risk");
    if (!showEvidenceState(status, data)) return;
    const passed = data.scenarios.filter(row => row.status === "PASS").length;
    status.textContent = `Prova ${data.status} · ${passed}/${data.scenarios.length} cenários PASS, demais com achados declarados · ${data.data}`;
    $("credito-rows").replaceChildren(...data.scenarios.map(row =>
      labelledRow(["Cenário", "Status", "Conclusão"], [`${row.id} · ${row.title}`, row.status, row.conclusion])));
    $("credito-windows").replaceChildren(...data.windows.map(row =>
      labelledRow(["Meses", "Estabilidade (PSI do score)", "Desempenho", "Ação sugerida"],
        [`${row.current_months.join(", ")} (visto no mês ${row.as_of_month})`, `${row.stability} (${decimal.format(row.score_psi)})`,
         row.performance, row.action])));
    const events = data.audit.map(entry => entry.event);
    fillFacts("credito-facts", [
      ["Champion RiskCredit", `${data.champion.model_version} · ${data.champion.approval_status} · ${data.champion.scope}`],
      ["Família servida", `${data.lab_family.name} · ${data.lab_family.target} (${data.lab_family.horizon_months} meses)`],
      ["Trilha do registry", `${events.length} eventos · promoções ${events.filter(e => e === "promoted").length} · rollbacks ${events.filter(e => e === "rolled_back").length}`],
      ["Verificações da prova", Object.entries(data.checks).map(([name, value]) => `${name}: ${value}`).join(" · ")]
    ]);
    $("credito-content").hidden = false;
  } catch {
    status.textContent = "Não foi possível consultar a prova de risco de crédito.";
  }
}

function azureRealBlock(az) {
  const status = $("azreal-status");
  if (!showEvidenceState(status, az)) return;
  const envLabel = {ACTIVE: "ambiente ATIVO (custo por hora correndo no crédito)", DESTROYED_VERIFIED: "ambiente destruído e verificado"};
  status.textContent = `Execução REAL em Azure ${az.region} · ${az.status} · ${envLabel[az.environment_state] || az.environment_state} · oferta ${az.subscription.offer}, spending limit ${az.subscription.spending_limit}`;
  $("azreal-rows").replaceChildren(...az.attempts.map(a => {
    const checks = Object.values(a.checks || {});
    return labelledRow(["Tentativa", "VM", "Status", "Setup / execução (s)", "Checks", "Lição"],
      [a.label, a.node, a.status, `${a.setup_s} / ${a.execution_s}`, checks.length ? `${checks.filter(Boolean).length}/${checks.length}` : "—", a.lesson]);
  }));
  $("azreal-tables").replaceChildren(...(az.unity_catalog.tables || []).map(t =>
    labelledRow(["Tabela (catálogo.schema.tabela)", "Tipo", "Formato", "Grants"],
      [t.name, t.type, t.format, (t.grants || []).map(g => `${g.principal}: ${(g.privileges || []).join(", ")}`).join(" · ") || "somente owner"])));
  const adf = az.adf || {};
  fillFacts("azreal-facts", [
    ["Data Factory", `${adf.pipeline} · ${adf.status} em ${adf.duration_s} s · ${(adf.activities || []).map(x => `${x.name} (${x.type}) ${x.status}`).join(", ")} · auth ${adf.auth} · trigger ${adf.trigger}`],
    ["Unity Catalog", `metastore ${az.unity_catalog.metastore_region} · catálogos ${(az.unity_catalog.catalogs || []).join(", ")}`],
    ["Recursos", (az.resources || []).map(r => `${r.type.split("/").pop()} ${r.name}`).join(" · ")],
    ["Custo", `estimado US$ ${az.cost.estimated_usd} (${az.cost.basis}) · lançado: ${az.cost.posted_brl ?? "pendente"} · ${az.cost.posted_note}`],
    ["Achados", (az.findings || []).join(" · ")],
    ["Replicar", az.replicate],
    ["Destruição", az.destroy ? `concluída · limpo: ${az.destroy.verify && az.destroy.verify.clean}` : "pendente (após registro e backup)"]
  ]);
  $("azreal-content").hidden = false;
}

async function deLabSection() {
  const status = $("delab-status");
  try {
    const data = await api("de-lab");
    if (!showEvidenceState(status, data)) return;
    const passed = data.stages.filter(row => row.status === "PASS").length;
    status.textContent = `Prova ${data.status} · ${passed}/${data.stages.length} etapas PASS · escala ${data.scale} · gasto em nuvem real R$ ${data.real_cloud_spend_brl}`;
    $("delab-rows").replaceChildren(...data.stages.map(row =>
      labelledRow(["Etapa", "Nível de execução", "Status", "Checks", "Tempo (s)"],
        [row.name, row.level, row.status, row.checks_total ? `${row.checks_passed}/${row.checks_total}` : "—", decimal.format(row.wall_s)])));
    fillFacts("delab-facts", [
      ["Execução", `${data.run_id} · commit ${(data.source_commit || "").slice(0, 7)}`],
      ["Rede", data.network],
      ["Etapas com falha", data.failed_stages.length ? data.failed_stages.join(", ") : "nenhuma"]
    ]);
    $("delab-content").hidden = false;
    azureRealBlock(data.azure_real || {state: "NO_EVIDENCE"});
  } catch {
    status.textContent = "Não foi possível consultar a prova do laboratório de engenharia de dados.";
  }
}

async function k8sSection() {
  const status = $("kubernetes-status");
  try {
    const data = await api("k8s");
    if (!showEvidenceState(status, data)) return;
    status.textContent = `Prova ${data.status} · ${data.cluster.distribution}`;
    const labels = ["Etapa", "Requisições", "Falhas", "Duração (s)"];
    const steps = [["Rolling update v1 → v2", data.rolling_update, "seconds"],
                   ["Commit ruim contido e desfeito", data.bad_rollout, "seconds"],
                   ["Pod apagado e substituído", data.self_healing, "replaced_in_s"]];
    $("kubernetes-rows").replaceChildren(...steps.filter(([, row]) => row).map(([name, row, key]) =>
      labelledRow(labels, [name, String(row.requests), String(row.failed), decimal.format(row[key])])));
    fillFacts("kubernetes-facts", [
      ["Cluster pronto / deploy", `${decimal.format(data.cluster.ready_s)} s / ${decimal.format(data.cluster.deploy_s)} s`],
      ["Drift detectado e reconciliado", data.drift?.detected && data.drift?.reconciled ? "sim" : "não"],
      ["HPA", `3 → ${data.autoscaling.peak_ready} réplicas em ${decimal.format(data.autoscaling.scale_out_after_s)} s`]
    ]);
    $("kubernetes-content").hidden = false;
  } catch {
    status.textContent = "Não foi possível consultar a prova do k3s.";
  }
}

const SVG_NS = "http://www.w3.org/2000/svg";

function svg(tag, attributes = {}, text) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  if (text !== undefined) node.textContent = text;
  return node;
}

function dependencyRanks(nodes, edges) {
  const deps = new Map(nodes.map(node => [node.id, []]));
  for (const edge of edges) if (deps.has(edge.from) && deps.has(edge.to)) deps.get(edge.from).push(edge.to);
  const rank = new Map();
  const visit = (id, trail) => {
    if (rank.has(id)) return rank.get(id);
    if (trail.has(id)) return 0;  // a cycle would be a registry error; draw it without looping
    trail.add(id);
    const value = deps.get(id).length ? 1 + Math.max(...deps.get(id).map(dep => visit(dep, trail))) : 0;
    trail.delete(id);
    rank.set(id, value);
    return value;
  };
  nodes.forEach(node => visit(node.id, new Set()));
  return rank;
}

async function topologySection() {
  const status = $("topology-status");
  try {
    const data = await api("platform/topology");
    const rank = dependencyRanks(data.nodes, data.edges);
    const columns = [];
    for (const node of [...data.nodes].sort((a, b) => a.layer.localeCompare(b.layer) || a.id.localeCompare(b.id))) {
      (columns[rank.get(node.id)] ??= []).push(node);
    }
    const width = 196, height = 26, gapX = 64, gapY = 8, pad = 12;
    const place = new Map();
    columns.forEach((column, x) => column.forEach((node, y) =>
      place.set(node.id, {x: pad + x * (width + gapX), y: pad + y * (height + gapY)})));
    const tallest = Math.max(...columns.map(column => column.length));
    const graph = $("topology-graph");
    const totalWidth = pad * 2 + columns.length * width + (columns.length - 1) * gapX;
    const totalHeight = pad * 2 + tallest * height + (tallest - 1) * gapY;
    graph.setAttribute("viewBox", `0 0 ${totalWidth} ${totalHeight}`);
    graph.setAttribute("width", totalWidth);
    graph.setAttribute("height", totalHeight);
    const edges = svg("g", {class: "topology-edges"});
    for (const edge of data.edges) {
      const from = place.get(edge.from), to = place.get(edge.to);
      if (!from || !to) continue;
      const x1 = from.x, y1 = from.y + height / 2, x2 = to.x + width, y2 = to.y + height / 2, mid = (x1 + x2) / 2;
      edges.append(svg("path", {d: `M${x1},${y1} C${mid},${y1} ${mid},${y2} ${x2},${y2}`}));
    }
    const boxes = svg("g", {class: "topology-nodes"});
    for (const node of data.nodes) {
      const at = place.get(node.id);
      const group = svg("g", {class: "node status-" + node.status.toLowerCase(), transform: `translate(${at.x},${at.y})`});
      const deps = data.edges.filter(edge => edge.from === node.id).map(edge => edge.to);
      group.append(svg("title", {}, `${node.id} · ${node.layer} · ${statusLabels[node.status] ?? node.status}` +
        (deps.length ? ` · depende de ${deps.join(", ")}` : "")));
      group.append(svg("rect", {width, height, rx: 5}));
      group.append(svg("text", {x: 8, y: height / 2 + 4}, node.id.length > 27 ? node.id.slice(0, 26) + "…" : node.id));
      boxes.append(group);
    }
    graph.append(edges, boxes);
    const counts = {};
    data.nodes.forEach(node => { counts[node.status] = (counts[node.status] ?? 0) + 1; });
    $("topology-legend").replaceChildren(...Object.entries(counts).map(([state, count]) => {
      const item = element("li", `${statusLabels[state] ?? state} (${count})`);
      item.className = "status-" + state.toLowerCase();
      return item;
    }));
    status.textContent = `${data.nodes.length} módulos, ${data.edges.length} dependências, ${columns.length} níveis`;
  } catch {
    status.textContent = "Não foi possível consultar a topologia.";
  }
}

const cloudStates = {RUNNING: ["no ar", "pass"], EXPIRED: ["expirada · destrua agora", "warn"], OFF: ["desligada", "off"]};
const modeLabels = {real: "Nuvem real", emulator: "Emulador local"};
const proofActions = {up: "subida", down: "destruição verificada", full: "ciclo completo", verify: "verificação pública"};
const classTones = {ACTIVE_REAL: "pass", OFF_AFTER_VALIDATION: "off", HISTORICAL_EVIDENCE: "off", EMULATED: "warn",
  SIMULATED: "warn", ON_DEMAND: "off"};
let cloudAccountsLoaded = false;

function cloudSlot(account) {
  const live = account.live;
  const [label, tone] = cloudStates[account.state] ?? [account.state, "bad"];
  const slot = element("div", undefined, "cloud-slot " + account.state.toLowerCase());
  const title = element("h4", modeLabels[account.mode] ?? account.mode);
  slot.append(title, element("span", label, "pill " + tone));
  if (account.classification) {
    slot.append(" ", element("span", account.classification_label, "pill class " + (classTones[account.classification] ?? "off")));
  }
  slot.append(element("p", account.label, "run-meta"));
  if (account.notes) slot.append(element("p", account.notes, "run-meta"));
  const facts = [["Serviço", live?.service ?? account.service ?? "—"], ["Região", live?.region ?? account.region ?? "—"]];
  if (live) {
    facts.push(["No ar desde", dateFormat.format(new Date(live.since_utc)) + ` (${live.age_minutes} min)`],
      ["Expira em", live.expires_at === "9999-12-31" ? "permanente" : live.expires_at], ["Recursos", String(live.resources)]);
    if (live.endpoint) facts.push(["Endpoint", live.endpoint]);
    if (live.latency_ms && typeof live.latency_ms === "object") {
      facts.push(["Latência", Object.entries(live.latency_ms).map(([k, v]) => `${k} ${v} ms`).join(" · ")]);
    }
  }
  const proof = account.latest_proof;
  facts.push([account.classification === "ACTIVE_REAL" ? "Última verificação" :
    account.evidence_class === "HISTORICAL_EVIDENCE" ? "Evidência histórica" : "Última prova",
    proof ? `${proof.status}${proof.action ? " · " + (proofActions[proof.action] ?? proof.action) : ""} · ${proof.passed}/${proof.total} checks · ` +
    dateFormat.format(new Date(proof.finished_utc)) : "nenhuma ainda"]);
  const list = element("dl", undefined, "facts");
  list.append(...facts.flatMap(([k, v]) => [element("dt", k), element("dd", v)]));
  slot.append(list);
  if (live?.teardown) {
    slot.append(element("p", "Desligar:", "run-meta"), element("pre", live.teardown));
  }
  return slot;
}

async function cloudsSection() {
  const status = $("clouds-status");
  const account = $("clouds-account").value;
  try {
    const params = new URLSearchParams();
    if (account) params.set("account", account);
    const data = await api("clouds", params);
    if (!cloudAccountsLoaded) {
      $("clouds-account").append(...data.accounts.map(row => {
        const option = element("option", `${row.label}`);
        option.value = row.id;
        return option;
      }));
      cloudAccountsLoaded = true;
    }
    const s = data.summary;
    $("clouds-real").textContent = s.running_real;
    $("clouds-emulator").textContent = s.running_emulator;
    $("clouds-expired").textContent = s.expired;
    $("clouds-invalid").textContent = s.invalid;
    $("clouds-summary").hidden = false;
    const deployment = data.deployment ?? {};
    $("deployment-banner").hidden = deployment.mode !== "showcase";
    if (deployment.mode === "showcase") {
      $("deployment-banner").textContent = `${deployment.label}. ${deployment.note} Versão ${deployment.git_sha}.`;
    }
    $("clouds-legend").replaceChildren(...(data.legend ?? []).flatMap(row => [
      element("dt", `${row.label} (${s.by_class?.[row.id] ?? 0})`), element("dd", row.description)]));
    status.textContent = (data.state === "LIVE_STACKS" ? "Há pilhas no ar." : "Nenhuma pilha no ar agora: tudo desligado.") +
      ` Atualizado em ${dateFormat.format(new Date(data.generated_utc))} (Brasília).` +
      (s.expired ? " Atenção: há pilha expirada, rode o comando de desligamento." : "");
    $("clouds-providers").replaceChildren(...Object.entries(data.providers).map(([key, provider]) => {
      const card = element("article", undefined, "run cloud-provider");
      card.append(element("h3", provider.name));
      const slots = element("div", undefined, "cloud-slots");
      slots.append(...provider.accounts.map(cloudSlot));
      card.append(slots);
      return card;
    }));
  } catch {
    status.textContent = "Não foi possível consultar as nuvens.";
  }
}

$("clouds-filters").addEventListener("submit", (event) => {
  event.preventDefault();
  cloudsSection();
});
$("clouds-account").addEventListener("change", () => cloudsSection());

async function imagesSection() {
  const status = $("images-status");
  try {
    const data = await api("security/images");
    if (!showEvidenceState(status, data)) return;
    const s = data.summary;
    status.textContent = `Prova ${data.status} · ${s.images_scanned}/${s.images_expected} imagens · banco de vulnerabilidades de ` +
      dateFormat.format(new Date(data.vulnerability_db.updated_at));
    const labels = ["Imagem", "Sistema", "Críticas (com correção)", "Altas", "Recomendação"];
    $("images-rows").replaceChildren(...Object.entries(data.images).map(([image, row]) => labelledRow(labels,
      [image, row.os + (row.eosl ? " (fora de suporte)" : ""), `${row.counts.CRITICAL} (${row.critical_fixable_total})`,
       String(row.counts.HIGH), row.recommendation])));
    const facts = [
      ["Totais", `${s.totals.CRITICAL} críticas · ${s.totals.HIGH} altas · ${s.totals.MEDIUM} médias`],
      ["Candidatas a nova versão", s.upgrade_candidates.join(", ") || "nenhuma"],
      ["Cobertura reduzida", (s.reduced_coverage ?? []).join(", ") || "nenhuma"]
    ];
    const chain = data.supply_chain;
    if (chain?.state === "HISTORICAL_EVIDENCE") {
      const p = chain.runtime_passing, n = chain.services;
      const families = {permissive: "permissiva", weak_copyleft: "copyleft fraca", strong_copyleft: "copyleft forte",
        network_copyleft: "copyleft de rede", unknown: "desconhecida"};
      facts.push(["Cadeia de suprimentos", `${chain.run_id} · ${chain.status} · SBOM CycloneDX de ${chain.images_with_sbom} imagens`],
        ["Componentes por licença", Object.entries(families).map(([k, label]) => `${label} ${integerFormat.format(chain.license_components[k] ?? 0)}`).join(" · ")],
        ["Endurecimento no compose do laboratório", ["read_only", "cap_drop_all", "no_new_privileges", "non_root_user", "mem_limit", "cpu_limit", "pids_limit", "ports_loopback_only"].map((k) => `${k} ${p[k] ?? 0}/${n}`).join(" · ")],
        ["Achados de runtime", chain.findings.join("; ") || "nenhum"]);
    }
    const restore = data.backup_restore;
    if (restore?.state === "HISTORICAL_EVIDENCE") {
      facts.push(["Restore do backup da vitrine (fora da VPS)", `${restore.run_id} · ${restore.status} ${restore.passed}/${restore.total} · imagem reconstruída só do backup, sem tocar a VPS`]);
    }
    fillFacts("images-facts", facts);
    $("images-content").hidden = false;
  } catch {
    status.textContent = "Não foi possível consultar o scan de imagens.";
  }
}

async function storageSection() {
  const status = $("storage-status");
  try {
    const data = await api("platform/storage");
    if (data.state !== "REPORT") {
      status.textContent = "Nenhum relatório de armazenamento. Rode tools.storage_manager report.";
      return;
    }
    status.textContent = "Relatório gerado em " + dateFormat.format(new Date(data.generated_utc)) + " (Brasília)";
    $("storage-disks").replaceChildren(...Object.entries(data.disks).map(([disk, row]) => {
      const line = element("div", undefined, "meter");
      const bar = element("progress");
      bar.max = row.total_gb;
      bar.value = row.used_gb;
      bar.setAttribute("aria-label", `Disco ${disk}: ${row.used_gb} de ${row.total_gb} GB usados`);
      line.append(element("strong", disk + ":"), bar, element("span", `${decimal.format(row.free_gb)} GB livres`));
      return line;
    }));
    const facts = [];
    for (const [kind, row] of Object.entries(data.docker?.types ?? {})) {
      facts.push(["Docker · " + kind, `${row.size} (recuperável ${row.reclaimable})`]);
    }
    if (data.jarvis_pool) {
      facts.push(["Pool de referências", `${data.jarvis_pool.repos} repositórios · orçamento ${data.jarvis_pool.budget_gb} GB`]);
    }
    $("storage-facts").replaceChildren(...facts.flatMap(([label, value]) => [element("dt", label), element("dd", value)]));
  } catch {
    status.textContent = "Não foi possível consultar o relatório de armazenamento.";
  }
}

const coverageReasons = {DOCKER_SOCKET_WITHHELD: "Precisa do socket do Docker (negado)",
  NOT_IN_PINNED_IMAGE: "Ausente na versão fixada", NO_FREE_EMULATOR: "Sem emulador gratuito",
  NO_CORRESPONDENCE: "Sem correspondência", MANAGED_AI_PAID: "IA gerenciada paga", EDGE_NETWORK: "Rede de borda"};
const providerNames = {aws: "AWS", azure: "Azure", gcp: "GCP", oci: "OCI"};

async function coverageSection() {
  const status = $("coverage-status");
  try {
    const data = await api("platform/coverage");
    if (data.state !== "HISTORICAL_EVIDENCE") {
      status.textContent = "Cobertura indisponível (" + data.state + ").";
      return;
    }
    const pct = (a, b) => oneDecimal.format(100 * a / b) + "%";
    status.textContent = `${data.proven} de ${data.services} serviços com alguma prova (${pct(data.proven, data.services)})` +
      (data.baseline ? ` · baseline ${data.baseline.proven}` : "") + (data.consistent ? "" : " · justificativas inconsistentes");
    const providerLabels = ["Provedor", "Com prova", "Plano de dados", "Plano de controle", "Open source", "Real", "Sem prova"];
    $("coverage-providers").replaceChildren(...Object.entries(data.by_provider).map(([p, c]) => {
      const total = Object.values(c).reduce((a, b) => a + b, 0);
      const none = c.NOT_VERIFIED ?? 0;
      return labelledRow(providerLabels, [providerNames[p] ?? p, `${total - none} (${pct(total - none, total)})`,
        String(c.DATA_PLANE_VERIFIED_LOCAL ?? 0), String(c.EMULATOR_CONTROL_PLANE ?? 0),
        String((c.PATTERN_OSS_LOCAL ?? 0) + (c.LOCAL_CONTRACT ?? 0)),
        String((c.REAL_ACTIVE ?? 0) + (c.REAL_VALIDATED ?? 0)), String(none)]);
    }));
    const sweeps = data.sweeps ?? {};
    const sweepText = (s) => s?.counts ? `${s.status} · ${s.counts.DATA_PLANE} dados · ${s.counts.CONTROL_PLANE} controle · ` +
      `${s.counts.UNSUPPORTED} sem suporte · ${s.counts.FAILED} falhas` : "sem evidência";
    fillFacts("coverage-facts", [
      ["Varredura Floci AWS", sweepText(sweeps.aws)],
      ["Varredura Floci Azure, GCP e OCI", sweepText(sweeps.multicloud)],
      ["Sem prova por motivo", Object.entries(data.unproven_by_category).map(([k, n]) => `${coverageReasons[k] ?? k}: ${n}`).join(" · ")],
      ["Catálogo", "SHA-256 " + data.catalog_sha256.substring(0, 12)]
    ]);
    $("coverage-categories").replaceChildren(...Object.entries(data.by_category).map(([k, c]) =>
      labelledRow(["Categoria", "Com prova", "Total"], [k, String(c.proven ?? 0), String(c.total)])));
    $("coverage-unproven").replaceChildren(...data.unproven_rows.map((r) =>
      labelledRow(["Serviço", "Faixa", "Motivo", "Razão"], [`${r.service} (${r.id})`, r.tier ?? "—",
        coverageReasons[r.category] ?? r.category, r.reason])));
    $("coverage-content").hidden = false;
  } catch {
    status.textContent = "Não foi possível consultar a cobertura.";
  }
}

cloudsSection();
platformSection();
observabilitySection();
aiopsSection();
loadbalancerSection();
tenantsSection();
mlopsSection();
ragSection();
chaosSection();
finopsSection();
biSection();
marketSection();
creditRiskSection();
deLabSection();
k8sSection();
topologySection();
imagesSection();
storageSection();
coverageSection();
