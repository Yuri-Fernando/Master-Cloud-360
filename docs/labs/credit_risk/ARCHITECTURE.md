# Credit Risk Lifecycle Lab · Arquitetura e ADR

## ADR-CR-001 · Consolidar o ciclo de vida de crédito dentro do Master Cloud 360

- **Status:** aceito (2026-12-08). Execução local, custo adicional R$ 0, sem nuvem real.
- **Contexto:** os componentes já existiam espalhados: modelo e scorecard no RiskCredit, serving e contrato de
  features no Credit Score AWS, motores de ECL no IFRS17_Risk, registry e serverless lab no Master Cloud 360.
  Faltava o elo de **operação de um modelo já implantado**: labels atrasados, drift, explicação, decisão
  governada, challenger e rollback, com evidência verificável.
- **Decisão:**
  1. Não criar repositório novo. O laboratório vive em `cloud360/credit_risk/` e **lê** os repositórios do dono nos
     pins verificados (`git show <pin>:<arquivo>`), sem copiar código nem alterar upstream.
  2. Dois objetos, nunca misturados:
     - **Champion público RiskCredit** (XGBoost, UCI Taiwan 2005, alvo *default no mês seguinte*): só
       **avaliação offline**. O card continua `PendingManualApproval`, risco HIGH. O registry do laboratório o
       recusa (`out_of_scope_model`).
     - **Família sintética `lab-scorecard`** (logística, alvo `default_12m`, horizonte 12 meses): a única servida,
       aprovada por identidade de laboratório declarada, promovida, desafiada e revertida.
  3. O registry existente (`cloud360/mlops_registry.py`) continua sendo a fonte de verdade técnica (assinatura,
     hash, ordem de versão, gate, paridade, trilha encadeada). `governance.py` acrescenta só segregação de funções,
     data de revisão e a regra "revisão vencida bloqueia promoção, não o rollback".
  4. Monitoramento guiado por política versionada (`MODEL_MONITORING_POLICY.yaml`); maturidade de label explícita.
  5. Evidência privada com SHA-256, fora do Git; saída pública por allowlist em
     `docs/labs/credit_risk/`, com varredura de privacidade.
- **Consequências:** a demonstração é reprodutível offline e não depende de nuvem; o custo é que latência e
  operação são medidas em processo (E12 `PARTIAL`), não em infraestrutura real. Dados de cliente da consultoria
  (repositório privado) ficam fora: só uso de estudo privado.
- **Alternativas descartadas:** (a) copiar o modelo e o código para cá, pois duplicaria e perderia a rastreabilidade
  do pin; (b) promover o RiskCredit no registry, pois burlaria a aprovação manual pendente; (c) subir serving na
  nuvem, porque o orçamento é R$ 0 e não há autorização.

## Componentes e fronteiras

```mermaid
flowchart LR
  subgraph Pins["Repositórios do dono (somente leitura, nos pins)"]
    RC["RiskCredit @6f9f0cb8<br/>card, schema, métricas,<br/>golden, XGBoost JSON, UCI CSV"]
    CS["Credit Score AWS @38b92b1f<br/>features.py, contract.py,<br/>cópia servida do modelo"]
    IF["IFRS17_Risk @b0640bc<br/>summary, PD lifetime (referência)"]
  end
  subgraph Lab["cloud360/credit_risk (este repo)"]
    ADP["riskcredit.py<br/>Champion: paridade de bytes,<br/>golden, avaliação offline"]
    EXP["explain.py<br/>SHAP TreeExplainer"]
    SYN["synthetic.py<br/>lab-scorecard, labels com maturidade"]
    SRV["serving.py<br/>validador + champion do registry<br/>→ eventos por contrato"]
    MON["monitoring.py + POLICY.yaml<br/>DQ, PSI, desempenho maduro, ação"]
    FIN["financial.py<br/>EL, cutoff, Vasicek, Kupiec"]
    GOV["governance.py<br/>segregação, revisão, rollback"]
    SCN["scenarios.py E00–E13"]
  end
  REG["mlops_registry.py<br/>(registry existente)"]
  PRF["credit_risk_proof.py<br/>rede bloqueada"]
  EVD[("evidência privada<br/>SHA-256, fora do Git")]
  PUB["docs/labs/credit_risk<br/>SCENARIO_RESULTS, relatório, figuras"]
  API["platform.credit_risk_view<br/>/api/v1/credit-risk · MCP somente leitura"]
  UI["Dashboard · seção Crédito"]

  RC --> ADP
  CS --> ADP
  CS --> SRV
  IF --> FIN
  ADP --> EXP
  SYN --> SRV --> MON
  GOV --> REG
  SRV --> REG
  ADP & EXP & SYN & MON & FIN & GOV --> SCN --> PRF
  PRF --> EVD
  PRF --> PUB
  EVD --> API --> UI
```

| Fronteira | Regra | Onde é verificada |
|---|---|---|
| Pins | Bytes lidos só no commit fixado; modelo do produtor = cópia do consumidor | `riskcredit.Champion` (`SourceError`), `test_refuses_when_served_bytes_differ` |
| Rede | Nenhuma conexão durante a prova | check `no_network_attempted` |
| Aprovação | RiskCredit nunca entra no registry; continua pendente | E10, E11, check `riskcredit_stays_pending_manual_approval` |
| Contratos | Eventos e janelas validados contra JSON Schema | `contracts/credit_*.v1.schema.json`, checks e testes |
| Privacidade | Saída pública só por allowlist; varredura de nomes e caminhos privados | check `public_outputs_pass_privacy_scan` |
| Dashboard | Só lê evidência indexada com SHA-256 conferido | `platform._latest_keyed` / `_artifact` |

## Fluxo ponta a ponta (o que a prova executa)

1. Lê o champion e os dados públicos nos pins; reproduz métricas e paridade golden (E00).
2. Gera safras sintéticas com regimes controlados (covariate, concept, leakage, proxy de grupo) (E01–E08).
3. Serve cada mês pelo validador real e pelo champion do registry; emite `credit_prediction_event.v1` (E04, E05).
4. Labels chegam com atraso: `credit_outcome_event.v1` com `MATURED`, `DEFAULTED_EARLY` ou `UNKNOWN` (E05).
5. Janelas `credit_monitoring_window.v1` com qualidade, PSI, desempenho maduro e ação sugerida (E01–E05).
6. Impacto financeiro no mesmo horizonte; cauda por Vasicek (E09).
7. Challenger em shadow, aprovação independente, promoção, ataques ao registry, rollback (E10, E11).
8. Latência e custo de SHAP em processo (E12); reprodutibilidade por hash (E13).
9. Evidência privada + saídas públicas + view do dashboard.

Execução: `py -3.10 -B -m cloud360.credit_risk_proof` (≈ 3–4 min, 6 núcleos). Testes:
`py -3.10 -B -m unittest cloud360.tests.test_credit_metrics cloud360.tests.test_credit_risk_lab`.
