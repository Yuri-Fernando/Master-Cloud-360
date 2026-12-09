# Guia de estudo e defesa · Ciência de Dados aplicada a risco de crédito

Versão pública (portfólio). Usa só dados públicos (UCI Taiwan 2005) e sintéticos. Todo número citado vem de
[SCENARIO_RESULTS.json](SCENARIO_RESULTS.json), gerado por `py -3.10 -B -m cloud360.credit_risk_proof`, ou dos
READMEs dos repositórios nos pins de [REPO_PIN_PROOF.public.json](REPO_PIN_PROOF.public.json). Material educacional,
não parecer regulatório: confira a norma vigente antes de citar requisito.

Prioridade: **90% estudo e defesa, 10% implementação**. Este guia é o centro. Notebooks (`notebooks/credit_risk/`),
dashboard (seção *Crédito*) e código são apoio para mostrar, não para decorar.

---

## 0. Como usar este guia

| Se você tem… | Leia |
|---|---|
| 15 minutos | §1 (o que é meu x portfólio), §2 (história de 2 min), §7 (10 perguntas mais prováveis) |
| 1 hora | + §4 (conceitos de risco, cada um com resposta de 60 s) e §8 (exercícios numéricos) |
| 1 dia | tudo + notebooks 01–10 + rodar a prova e abrir o dashboard |

### Plano de 5 dias (ajuste à data da entrevista; não espere o backlog terminar)

| Dia | Manhã (estudo) | Tarde (prática) | Saída verificável |
|---|---|---|---|
| D1 | §1, §2, §3 (probabilidade, Bayes, Bernoulli, MLE, IC) | Notebook 01; refazer exercícios 1–5 à mão | História de 2 min cronometrada; 5 exercícios sem consulta |
| D2 | §4.1–4.5 (alvo, WoE/IV, scorecard, discriminação, calibração) | Notebooks 02–03; explicar AUC alto + PD ruim em voz alta | Explicar KS, Gini, ECE e O/E sem notas |
| D3 | §4.6–4.10 (cutoff, PSI, drift, maturidade, leakage, SHAP) | Notebooks 04–05; SQL point-in-time (§9) | Escrever a consulta de maturação no papel |
| D4 | §4.11–4.16 (EL/ECL, IFRS 9 x 17, fairness, registry, champion/challenger, AIOps) | Notebooks 06–09; dashboard *Crédito* | Demo de 10 min ([PUBLIC_DEMO_SCRIPT.md](PUBLIC_DEMO_SCRIPT.md)) gravada ou ensaiada |
| D5 | §7 inteiro (30+ perguntas) em voz alta; §10 STAR com fatos reais | Notebook 10; simulado de 30 min no quadro | Lista curta de pontos fracos para revisar na véspera |

---

## 1. O que é trabalho meu e o que é portfólio (diga sempre a diferença)

| Origem | O que foi | O que posso afirmar | O que **não** afirmar |
|---|---|---|---|
| Atuarial (ICTi/IEL, projeto com o Itaú) | Modelagem estatística atuarial: A/E, frequência/severidade, seleção de distribuição (AIC/BIC/KS), credibilidade, Monte Carlo, VaR/CTE | Fundamentos de probabilidade, ajuste de distribuição, simulação e hipóteses | Que era modelo de crédito em produção |
| Consultoria de crédito consignado (cliente sob confidencialidade) | Fase A: monitoramento de variáveis de um modelo **existente**. Fases seguintes: modelagem de **turnover** | Monitoramento de estabilidade, definição de evento, validação temporal, automação de relatório; e o que aprendi com erros de método (PSI, leakage, OOT) | Que turnover é default; números, campos ou telas do cliente; operação contínua de produção |
| RiskCredit (público, UCI) | Scorecard WoE + challengers, XGBoost champion, fairness, threshold por custo, export | Avaliação offline reproduzida (AUC 0,780; Gini 0,560; KS 0,426) e as limitações que encontrei | Que está aprovado: está `PendingManualApproval`, risco HIGH |
| IFRS17_Risk (público/sintético) | Motores de ECL, PD lifetime, PIT/TTC, LGD/EAD, stress | Conceitos e cálculo em população sintética | Que é provisão real de instituição |
| Credit Score AWS (portfólio) | Serving histórico na AWS e local, contrato de features | Contrato producer/consumer e paridade de bytes do modelo | Que serve tráfego real hoje (a nuvem está desligada) |
| Master Cloud 360 (este repo) | Integrador local: registry, monitoramento, governança, rollback, dashboard | Prova local E00–E13 com rede bloqueada, evidência SHA-256 | Produção, clientes, escala; SLO de produção |

Regra de ouro: **número do portfólio vem com a fonte; experiência de cliente vem sem número.**

---

## 2. História de 2 minutos (sem computador)

> "Minha experiência em risco começou pela modelagem estatística e atuarial: frequência e severidade,
> seleção de distribuição, Monte Carlo e medidas de cauda. Em consultoria de crédito consignado, trabalhei
> primeiro no monitoramento de variáveis de um modelo que já existia e depois na modelagem de risco de
> turnover. Essa experiência me mostrou que o mais importante vem antes do algoritmo: definir o evento
> corretamente, validar respeitando o tempo, investigar estabilidade com bins de referência fixos e automatizar
> relatórios. Em projetos de portfólio com dados públicos e sintéticos, aprofundei modelos de inadimplência,
> scorecards, SHAP, calibração e perda esperada. Estou conectando esses componentes a uma infraestrutura local
> para demonstrar o ciclo de um modelo já implantado: inferência, registro, drift com labels atrasados,
> governança, challenger e rollback. A prova local desse ciclo já roda de ponta a ponta com rede bloqueada.
> Se eu assumisse um modelo no banco, começaria entendendo objetivo, versão, política, safras maduras e qualidade
> de dados, antes de propor qualquer mudança."

Notas: diga "estou conectando" (o serving em contêiner/emulador não foi reexecutado nesta etapa; a prova é em
processo). Não cite nome, número ou tela do cliente.

---

## 3. Fundamentos que sustentam tudo

Formato: **definição · intuição · fórmula · exemplo · armadilha · resposta curta**.

### 3.1 Probabilidade condicional e Bayes
- **Definição:** P(A|B) = P(A∩B)/P(B). Bayes: P(mau|alerta) = P(alerta|mau)·P(mau)/P(alerta).
- **Intuição:** com prevalência baixa, mesmo um bom classificador gera muitos falsos positivos.
- **Exemplo:** P(mau)=5%, TPR=80%, FPR=10% ⇒ P(mau|alerta)=0,04/(0,04+0,095)=**29,6%**.
- **Armadilha:** confundir precisão com recall; esquecer que a prevalência muda entre safras.
- **Resposta:** "Um alerta de 80% de sensibilidade numa carteira com 5% de maus acerta só 3 em 10 alertas; por
  isso olho precisão e taxa de maus aprovados, não só AUC."

### 3.2 Esperança, variância, Bernoulli e binomial
- Default de um contrato: Bernoulli(p), E=p, Var=p(1−p). N contratos independentes: Binomial(N,p),
  E=Np, DP=√(Np(1−p)).
- **Exemplo:** 1.000 contratos, PD 2% ⇒ 20 defaults esperados, DP ≈ 4,43.
- **Armadilha:** defaults **não** são independentes (ciclo econômico). Com correlação a variância da perda cresce
  e a cauda engorda: é por isso que capital usa um modelo com fator comum (Vasicek), §4.11.

### 3.3 Normal, lognormal, Poisson
- Normal: somas de muitos efeitos pequenos; **não** serve para perda de carteira concentrada (assimétrica).
- Lognormal: valores positivos e assimétricos (renda, severidade, EAD).
- Poisson(λ): contagem de eventos raros por período (frequência atuarial); E=Var=λ. Sobredispersão ⇒ binomial
  negativa.
- **Ligação atuarial:** perda agregada = frequência × severidade; seleção por AIC/BIC e KS é o mesmo raciocínio
  de escolher a família de distribuição antes de calcular cauda (VaR/CTE).

### 3.4 Correlação não é causalidade
- SHAP, IV e importância medem **associação usada pelo modelo**, não efeito causal. Mudança de política (cutoff,
  limite) altera quem entra na amostra (viés de seleção / *reject inference*).
- **Resposta:** "SHAP explica o modelo, não o mundo. Para causalidade eu precisaria de experimento ou desenho
  quase-experimental, por exemplo um teste A/B de política com faixa controlada."

### 3.5 Máxima verossimilhança (MLE) e regressão logística
- Logística: log(p/(1−p)) = β₀ + βᵀx. MLE maximiza Σ[y log p + (1−y) log(1−p)] (= minimizar log loss).
- **Intuição:** coeficientes são variações no log-odds; e^β é razão de chances.
- **Armadilha:** separação perfeita (coeficiente explode) é sinal de leakage ou de bin com uma só classe.

### 3.6 Regularização e otimização
- L2 (ridge) encolhe; L1 (lasso) zera e seleciona; elastic net mistura. Escolher λ por validação **temporal**.
- Otimização: gradiente/Newton (logística), *gradient boosting* = descida de gradiente no espaço de funções.
- **Armadilha:** regularizar sem padronizar as features penaliza escalas diferentes de forma desigual.

### 3.7 Árvores e boosting
- Árvore: partições que reduzem impureza; captura não linearidade e interação. Boosting (XGBoost/LightGBM):
  soma de árvores rasas, cada uma corrigindo o resíduo (gradiente) das anteriores; controla-se com taxa de
  aprendizado, profundidade, número de árvores, `min_child_weight`, subamostragem.
- **No RiskCredit:** XGBoost 0,780 de AUC contra 0,762 do scorecard WoE no mesmo teste: ganho de 0,035 de Gini,
  acima da regra pré-definida de 0,02 ([README do RiskCredit no pin](REPO_PIN_PROOF.public.json)).
- **Armadilha:** o ganho de boosting às vezes é ajuste a ruído do teste (*winner's curse*, §4.4).

### 3.8 Inferência, intervalo de confiança e bootstrap
- IC por bootstrap: reamostrar o conjunto de teste com reposição e recalcular a métrica. AUC do champion:
  **0,780 [0,768; 0,792]** (IC 95%).
- **Comparação de modelos:** bootstrap **pareado** (mesmas reamostras para os dois modelos), não ICs separados.
- **Resposta:** "Diferença de AUC de 0,005 com IC pareado cruzando zero não justifica troca de modelo."

### 3.9 Amostragem temporal
- Treino no passado, teste no futuro, com **embargo** igual ao horizonte de maturação (12 meses para PD 12m).
- **No lab (E06):** split aleatório deu AUC 0,740; teste prospectivo com embargo deu **0,672**. O aleatório
  superestima o desempenho futuro.

---

## 4. Conceitos de risco de crédito (com arquivo, teste e resultado)

Formato: **definição · intuição · fórmula · exemplo · código · teste · resultado · trade-off · armadilha · resposta
(30–90 s) · aprofundamento**.

### 4.1 Alvo, horizonte, unidade e maturidade
- **Definição:** alvo = evento (ex.: 90+ dias de atraso) dentro de um horizonte (12 meses) após a data de
  observação, numa unidade (contrato/cliente).
- **Intuição:** sem horizonte, "PD" não tem significado; PD mensal e PD de 12 meses são grandezas diferentes.
- **Fórmula (hazard constante):** PD_t = 1 − (1 − PD_mensal)^t. **Nunca** PD_mensal × 12.
- **Exemplo:** PD mensal 1% ⇒ PD 12m = 1 − 0,99¹² = **11,36%** (não 12%).
- **Código:** `cloud360/credit_risk/metrics.py::hazard_to_horizon`; `synthetic.py::labels_as_of`.
- **Teste:** `cloud360/tests/test_credit_metrics.py` (horizonte), `test_credit_risk_lab.py::Synthetic`.
- **Achado real:** o card do RiskCredit se chama `riskcredit-pd-12m`, mas o alvo é *default no mês seguinte*;
  a configuração econômica supõe 12 meses. Registrado em [AUDIT_CREDIT_RISK_COMPARATIVE.md](AUDIT_CREDIT_RISK_COMPARATIVE.md).
- **Armadilha:** *turnover* (saída do cliente/convênio) **não é default**: outro evento, outra política.
- **Resposta:** "Antes do algoritmo, fixo evento, horizonte, unidade e data de observação. Se o modelo prevê o mês
  seguinte e a perda esperada é anual, eu converto o horizonte explicitamente, nunca multiplico por 12."
- **Aprofundamento:** "E se o hazard não for constante?" → curva de sobrevivência / PD lifetime por safra (IFRS17_Risk).

### 4.2 WoE e IV
- **Definição:** WoE_bin = ln(%bons_bin / %maus_bin); IV = Σ(%bons − %maus)·WoE.
- **Intuição:** WoE põe cada faixa na escala de log-odds; IV resume poder preditivo univariado
  (regra de bolso: <0,02 inútil; 0,02–0,1 fraco; 0,1–0,3 médio; >0,3 forte, desconfie de vazamento se >0,5).
- **Exemplo:** faixa com 400 de 8.000 bons (5%) e 200 de 2.000 maus (10%) ⇒ WoE = ln(0,5) = **−0,693**;
  contribuição ao IV = (0,05−0,10)(−0,693) = **0,0347**.
- **Código:** `metrics.py::woe_iv`, `woe_transform` (bins congelados no treino).
- **Teste:** sinal e monotonicidade do WoE; erro com classe única.
- **Trade-off:** WoE dá monotonicidade, robustez a outlier e interpretabilidade; perde informação dentro do bin e
  interações.
- **Armadilha:** binning ajustado com o teste (vazamento); bin com zero maus (WoE infinito) sem suavização.
- **"Por que WoE piorou a logística?"** Pode piorar quando bins grossos jogam fora informação, quando a relação
  não é monotônica e o binning força monotonicidade, ou quando há poucos eventos por bin. No RiskCredit público
  aconteceu o contrário: scorecard WoE 0,762 de AUC contra 0,753 da logística padronizada. A resposta honesta é
  "depende; meço os dois no mesmo split temporal".

### 4.3 Scorecard e PDO
- score = offset + fator·ln(odds_bom:mau), fator = PDO/ln 2.
- **Exemplo (600 pontos em 50:1, PDO 20):** fator = 28,85; offset = 600 − 28,85·ln 50 = 487,1. Odds 100:1 ⇒ 620;
  25:1 ⇒ 580. PD em 600 = 1/51 = **1,96%**.
- Reason codes: as faixas com maior perda de pontos em relação ao melhor bin.
- **Resposta:** "PDO é só reescala do log-odds; o que importa é a ordenação e a calibração por trás."

### 4.4 Discriminação: AUC, Gini, KS, PR-AUC
- AUC = P(score_mau > score_bom); Gini = 2·AUC − 1; KS = máx |F_maus − F_bons|; PR-AUC pesa a classe rara.
- **Código:** `metrics.py::auc` (ranks médios, empates corretos), `ks` (CDF em valores únicos).
- **Teste:** AUC/AP iguais ao scikit-learn; KS invariante à ordem dentro de empates.
- **Resultado:** RiskCredit reproduzido: AUC 0,780001; Gini 0,560002; KS 0,425694 (|Δ| < 1e-6 do reportado).
- **Armadilha 1 (empates):** KS calculado linha a linha depende da ordem dos empates. Calcule em valores únicos.
- **Armadilha 2 (winner's curse):** o champion foi escolhido olhando o mesmo teste em que é reportado; o número é
  otimista. Correção: validação para escolher, holdout intocado (ou OOT) para reportar.
- **Resposta:** "AUC mede ordenação; não diz se a PD está no nível certo. Reporto com IC e escolho modelo em
  validação, não no teste final."

### 4.5 Calibração: Brier, ECE, O/E, reta de calibração, Platt
- Brier = média (p − y)²; ECE = Σ (n_bin/N)·|média p − taxa observada|; O/E = observado/esperado;
  reta logit(y) ~ a + b·logit(p): a≈0, b≈1 ideal.
- **Exemplo:** p=(0,1; 0,8), y=(0; 1) ⇒ Brier = (0,01+0,04)/2 = **0,025**.
- **Resultado (E03):** manter: ECE 0,055, O/E 1,17; **recalibrar (Platt):** ECE 0,013, O/E 1,00, **AUC igual
  (0,766)**; retreinar: AUC 0,780 com mais custo de governança.
- **Resposta "AUC alto e PD ruim?":** "É o caso clássico: ordena bem, nível errado. Diagnóstico por O/E e reta de
  calibração em safra madura; correção por recalibração (Platt/isotônica) numa coorte fora da amostra, que não
  muda a ordem. Retreino só se a discriminação também caiu."
- **Armadilha:** recalibrar com coorte imatura (labels incompletos puxam a taxa para baixo).

### 4.6 Cutoff e política
- Aprovar se (1−p)·margem > p·LGD·EAD ⇒ **p\* = margem / (margem + LGD·EAD)**.
- **Exemplo:** margem 1.200 (12% de 10.000), perda se mau 6.000 ⇒ p\* = 1.200/7.200 = **16,7%**.
- **Resultado (E09):** a curva de cutoff no lab mostra aprovação, taxa de maus aprovados, perda esperada e
  realizada, e resultado antes de custos para cada cutoff.
- **Resposta "como defender um cutoff?":** "Pela economia (margem, perda, custo de capital, custo operacional),
  pelo apetite de risco e pela capacidade; mostro a curva e a sensibilidade. 0,5 não tem nada de especial."
- **Armadilha:** ajustar cutoff por grupo para "corrigir" fairness (§4.13).

### 4.7 PSI e CSI (estabilidade)
- PSI = Σ (a_i − e_i)·ln(a_i/e_i), com **bins definidos na referência** e reaplicados ao atual.
- **Regras de implementação (o que costuma dar errado):**
  1. bins de referência fixos, com −∞/+∞ nas pontas (valores novos caem em algum bin);
  2. bucket separado para missing (não `fillna(0)`, que cria massa falsa num valor legítimo);
  3. suavização normalizada (somar α a cada contagem e renormalizar), não um ε solto;
  4. categóricas: categoria desconhecida e missing explícitos;
  5. amostra mínima (`reliable` só com n ≥ 500 no lab).
- **Exemplo:** referência (0,2; 0,3; 0,5), atual (0,1; 0,3; 0,6) ⇒ PSI = 0,0693 + 0 + 0,0182 = **0,088** (verde
  pela regra de bolso <0,10; 0,10–0,25 atenção; >0,25 alerta).
- **Código/teste:** `metrics.py::psi`, `reference_edges`, `psi_categorical`; teste N(0,1)×N(1,1) dá PSI em
  [0,8; 1,05]; invariância a permutação; bucket de missing.
- **"O que deu errado no PSI do seu trabalho?"** (resposta sem dados do cliente): "Encontrei um cálculo que
  construía o histograma separadamente em cada amostra, então referência e produção tinham bins diferentes e um
  deslocamento puro podia sair com PSI perto de zero; e missing era convertido em zero. Corrigi com bins da
  referência, bucket de missing e suavização normalizada, e escrevi testes com distribuição deslocada conhecida."
- **Resposta "PSI alto sem labels?":** "PSI alto diz que a população mudou, não que o modelo piorou. Sem labels
  maduros, olho qualidade de dados, quais features mudaram, mudança de canal/política, PSI do score e taxa de
  aprovação; aciono investigação, não retreino. No lab (E01), utilização teve PSI 0,58 e PSI do score 0,17, e a
  AUC não caiu."

### 4.8 Tipos de drift
| Pergunta | Nome | Como medir | Precisa de label? |
|---|---|---|---|
| P(X) mudou? | data/covariate drift | PSI/CSI por feature | Não |
| P(score) mudou? | prediction drift | PSI do score, taxa de aprovação | Não |
| P(Y) mudou? | target/prior drift | taxa de maus por safra madura | Sim |
| P(Y\|X) mudou? | concept drift | AUC/KS/O-E em safra madura | Sim |
- **E02 (concept drift):** PSI 0,004 (verde) enquanto a AUC caiu de 0,749 para 0,667. Estabilidade de população
  não prova estabilidade de modelo.

### 4.9 Maturidade de labels (label delay)
- Um contrato de PD 12m só tem label definitivo 12 meses depois. Antes disso: `MATURED`, `DEFAULTED_EARLY`
  (default já observado) ou `UNKNOWN`. **Desconhecido nunca vira 0.**
- **E05:** no mês 30, 0 contratos maduros, 843 defaults antecipados. Tratar desconhecido como bom daria taxa de
  maus de **7,0%** contra **24,2%** real e AUC 0,730. O sistema reporta `NOT_YET_MATURED`.
- **Resposta "como tratar OOT sem maturação?":** "Separo em OOT maduro (mede desempenho) e OOT recente sem label
  (só estabilidade e qualidade). Para sinais antecipados uso indicadores de curto prazo (atraso 30+ em 3 meses),
  rotulados como proxy, nunca como a métrica do alvo."

### 4.10 Leakage e validação temporal
- Leakage = informação indisponível na data de decisão. Exemplos: contato de cobrança, status pós-concessão,
  agregados calculados com dados futuros, bins/encoders ajustados no dataset inteiro.
- **E06:** AUC limpa 0,763; com a feature vazada 0,950. O *availability gate* (data em que cada feature existe)
  bloqueou `collections_contact` antes do treino.
- **Resposta "como evitar leakage?":** "Catálogo de features com data de disponibilidade, join point-in-time
  (§9), split temporal com embargo, pipeline ajustado só no treino, e desconfiança de ganho grande demais ou IV
  acima de 0,5."
- **Resposta "como investigar gap do XGBoost?"** (treino ≫ validação): "Primeiro leakage e split (mesmo cliente
  nos dois lados? feature pós-evento?), depois regularização (profundidade, `min_child_weight`, subsample, early
  stopping em validação temporal), depois estabilidade por safra. Gap grande sem leakage é overfitting; gap que
  só aparece no OOT é drift."

### 4.11 Perda esperada, ECL e capital
- **EL = PD × LGD × EAD**, com os três no **mesmo horizonte e população**. EAD rotativo = sacado + CCF × limite
  não sacado.
- **Exemplo (E09):** PD 8%, LGD 60%, EAD 10.000 ⇒ EL **480**; margem 12% ⇒ 1.200; resultado antes de custos 720.
- **Decomposição da variação de EL** (Shapley 2 fatores): quanto veio de PD (modelo/população) e quanto de EAD
  (política/limite). `financial.py::decompose_el_change`.
- **Capital / cauda:** Vasicek com correlação ρ: a perda esperada não muda com ρ, mas o **VaR 99,9% cresce**.
  O E09 confirma. `financial.py::portfolio_loss_distribution`; backtest de VaR com Kupiec (`kupiec_pof`).
- **IFRS 9 / ECL:** estágio 1 = ECL de 12 meses; estágio 2 (aumento significativo de risco) = lifetime; estágio 3
  (problemático) = lifetime. No Brasil, a Resolução CMN 4.966/2021 trouxe esses conceitos aos bancos a partir de
  2025 (confira a norma vigente). O painel do IFRS17_Risk é outra população sintética: **não somar** com o lab.
- **PIT × TTC:** PIT acompanha o ciclo (provisão, pricing); TTC é estável no ciclo (capital).

### 4.12 IFRS 9 × IFRS 17
- **IFRS 9:** instrumentos financeiros (classificação, *impairment* por perda esperada, hedge). É onde está a ECL de
  crédito.
- **IFRS 17:** contratos de seguro (mensuração de passivos: fluxos de caixa, ajuste de risco, CSM; modelos
  GMM/BBA, PAA, VFA).
- **Resposta:** "Para PD/LGD/EAD de crédito o padrão é IFRS 9; IFRS 17 é seguro. O repositório chama IFRS17_Risk,
  mas os motores de ECL que uso como referência são conceitos de IFRS 9."

### 4.13 Fairness
- AIR (*adverse impact ratio*) = taxa de aprovação do grupo protegido ÷ grupo de referência; < 0,8 é triagem
  para revisão (regra dos 4/5), não teste jurídico. Olhar também TPR/FPR por grupo e calibração por grupo.
- **E08:** proxy moderado ⇒ AIR 0,948 [0,906; 0,996], `NO_FLAG`; proxy forte ⇒ AIR ≈ 0,77,
  `HUMAN_REVIEW_REQUIRED`. Ausência de alerta não prova ausência de viés.
- **RiskCredit:** AIR para idade ≤ 25 de 0,563 consta da avaliação, e por isso o card segue HIGH / pendente.
- **Resposta:** "Corrigir viés não é mudar o cutoff por grupo; é revisar variáveis-proxy, política e dados, com
  dono e aprovação."

### 4.14 SHAP
- **Definição:** φ_j = contribuição de cada feature para afastar a predição do valor-base; aditividade:
  f(x) = base + Σφ_j (em log-odds para XGBoost com saída *raw*).
- **Base value não é a PD média:** base = E[f(x)] em log-odds sobre o background; sigmoid(base) ≠ média de
  sigmoid(f) (Jensen). No E00: base −1,71 ⇒ sigmoid 0,153, contra PD média 0,215.
- **Correlacionadas:** com `interventional`, o crédito se reparte entre PAY_0, max_delay e mean_delay. Explique
  por grupo de features ou mostre a soma do grupo.
- **Código:** `explain.py` (TreeExplainer, background de 100 linhas do treino com seed, aditividade verificada:
  erro máximo 3e-6). **E07:** ranking muda com a população e com o background.
- **Resposta:** "SHAP explica o modelo localmente e soma exatamente à predição em log-odds. Não é causal, depende
  do background, e com features correlacionadas eu explico grupos. Para reason code regulatório, prefiro o
  scorecard ou SHAP agregado em grupos estáveis."
- **Não atribua SHAP** a um modelo que você não executou (ex.: um modelo do cliente sem acesso ao artefato).

### 4.15 Registry, MLflow, feature store e serving
| Peça | Pergunta que responde | No lab |
|---|---|---|
| Registry | Qual versão é o champion, quem aprovou, qual hash? | `cloud360/mlops_registry.py` + `governance.py` |
| MLflow (tracking) | Quais experimentos, parâmetros e métricas geraram o artefato? | referência; não é fonte de verdade de aprovação aqui |
| Feature store | A feature é a mesma no treino e no serving, *as of* a data? | contrato `FeatureContract` do Credit Score (pin) |
| Serving | Como o score chega à decisão com validação e log? | `serving.py` (validador + champion do registry) |
- **Governança provada (E10/E11):** sem aprovação humana ⇒ recusa; autoaprovação ⇒ recusa (segregação);
  revisão vencida ⇒ bloqueia promoção, **não** bloqueia rollback autorizado; sete ataques ao registry recusados
  (hash, assinatura, signatário, features, versão, paridade, fora de escopo); rollback para 1.0.0 com trilha
  encadeada de 26 eventos verificada.

### 4.16 Champion/challenger, shadow e rollback
- Shadow: o challenger pontua em paralelo sem decidir; compara-se ordenação, calibração e decisão.
  Challenger: troca só com regra definida **antes** (ganho mínimo, calibração, estabilidade).
- **E10:** champion 1.0.0 AUC 0,760, O/E 0,81 (superestima PD); refit 1.1.0 AUC 0,773, O/E 0,98 ⇒ promovido com
  aprovação independente; 1.2.0 recusado.
- **"Por que não promover champion HIGH?"** "Porque risco HIGH com aprovação pendente significa que alguém
  independente ainda não aceitou as limitações (fairness, horizonte, seleção no teste). O gate técnico passar não é
  aprovação humana. No lab, o registry recusa o RiskCredit com `out_of_scope_model`."

### 4.17 Drift estatístico × incidente operacional (AIOps)
- Incidente: latência, erro 5xx, fila, schema quebrado, feature nula em massa — **minutos**, sinais de infra.
- Degradação estatística: PSI, O/E, AUC por safra — **semanas a meses**, sinais de dados e labels.
- **Resposta:** "Primeiro descarto quebra de dados (qualidade, schema, contagem, nulos); se a entrada está íntegra e
  a população mudou, é drift. Ações diferentes: incidente ⇒ rollback/correção de pipeline; drift ⇒ diagnóstico e,
  se preciso, recalibração ou retreino governado."

---

## 5. Matriz conceito → código → teste → evidência → resposta

| Conceito | Código | Teste | Evidência (cenário) | Resposta-chave |
|---|---|---|---|---|
| Horizonte de PD | `metrics.hazard_to_horizon` | `test_credit_metrics` | E09 | 1−(1−p)^t, nunca ×12 |
| WoE/IV | `metrics.woe_iv` | `test_credit_metrics` | notebook 02 | bins congelados no treino |
| AUC/KS com empates | `metrics.auc`, `metrics.ks` | igual ao sklearn; empates | E00 | ordenação ≠ nível |
| Calibração | `metrics.calibration`, `ece` | `test_credit_metrics` | E03 | recalibrar não muda AUC |
| PSI correto | `metrics.psi` | N(0,1)×N(1,1) | E01, E02 | bins da referência, missing, suavização |
| Maturidade | `synthetic.labels_as_of`, `monitoring.performance` | `Monitoring` | E05 | desconhecido ≠ 0 |
| Leakage | `scenarios.e06_leakage` | prova | E06 | data de disponibilidade |
| SHAP | `explain.Explainer` | aditividade | E00, E07 | base ≠ PD média |
| Fairness | `scenarios._fairness` | prova | E08 | AIR é triagem |
| EL/VaR | `financial.*` | prova | E09 | EL igual, cauda maior com ρ |
| Governança | `governance.Governed` | `Governance` | E10, E11 | gate ≠ aprovação humana |
| Contrato | `serving.contract_from_pin` | `Serving` | E04 | falha fechada sem ecoar valor |
| Reprodutibilidade | pins + seeds | `RiskCreditAdapter` | E13 | hash idêntico no rerun |

---

## 6. Caso: "assumi um modelo existente hoje" (estudo de caso)

1. **Inventário (semana 1):** model card, objetivo, alvo/horizonte/unidade, versão em produção (hash), política
   de cutoff, dono, última aprovação e data de revisão, dependências de dados.
2. **Reproduzir:** recalcular as métricas reportadas a partir do artefato e dos dados congelados (no lab: E00,
   |Δ| < 1e-6, paridade golden em 25 amostras).
3. **Safras:** desempenho só em safras maduras; estabilidade (PSI) e qualidade em todas.
4. **Diagnóstico:** discriminação caiu? ⇒ concept drift/feature quebrada. Só nível? ⇒ recalibração. Só população?
   ⇒ investigar política/canal.
5. **Decidir com governança:** proposta escrita, challenger em shadow, regra de troca definida antes, aprovação
   independente, plano de rollback testado.
6. **Não fazer:** retreinar no primeiro alerta de PSI; promover sem aprovação; reportar AUC do teste usado na escolha.

---

## 7. Banco de perguntas (34) com respostas de 30–90 s

Níveis: **B** básico · **I** intermediário · **A** avançado.

1. **(I) Assumiu um modelo hoje, o que faria?** §6: inventário, reproduzir, safras maduras, diagnóstico, decisão
   governada. "Antes de mudar, provo que entendo o que está rodando."
2. **(I) PSI alto sem labels?** População mudou; não prova piora. Qualidade de dados, features que mudaram, PSI do
   score, aprovação, mudança de canal/política. Investigar, não retreinar (E01).
3. **(I) AUC alto e PD ruim?** Ordena bem, nível errado: O/E e reta de calibração em safra madura; recalibrar em
   coorte fora da amostra (E03: ECE 0,055 → 0,013, AUC igual).
4. **(A) Como tratar OOT sem maturação?** OOT maduro para desempenho; OOT recente só para estabilidade; proxies de
   curto prazo rotulados como proxy (E05).
5. **(B) Target de turnover vs default?** Eventos diferentes, políticas diferentes, horizontes diferentes. Turnover
   é saída/portabilidade/desligamento; default é inadimplência. Não troque um pelo outro na narrativa.
6. **(A) Como explicar SHAP com features correlacionadas?** Crédito dividido entre correlatas; explicar por grupo,
   reportar soma do grupo, testar estabilidade por background (E07).
7. **(I) O que deu errado no PSI do seu trabalho?** Bins diferentes por amostra e missing virando zero; correção
   com bins da referência, missing explícito, suavização e teste com deslocamento conhecido (§4.7).
8. **(I) Como evitar leakage?** Data de disponibilidade por feature, join point-in-time, split temporal com embargo,
   pipeline ajustado no treino, desconfiança de ganho grande (E06: 0,763 → 0,950 com vazamento).
9. **(I) Por que WoE piorou a logística?** Pode perder informação/forçar monotonicidade; no RiskCredit público
   melhorou (0,762 × 0,753). "Meço os dois no mesmo split."
10. **(A) Como investigar gap do XGB?** Leakage e split primeiro, depois regularização e early stopping temporal,
    depois estabilidade por safra (§4.10).
11. **(A) Como testar mudança sem impactar crédito?** Shadow (pontua sem decidir), backtest em safras maduras,
    piloto pequeno com faixa controlada e critério de parada, rollback testado (E10/E11).
12. **(I) Diferença entre registry, MLflow, feature store e serving?** Tabela §4.15.
13. **(I) Como separar drift de incidente?** Escala de tempo e sinais diferentes (§4.17).
14. **(I) Quando recalibrar?** Discriminação estável e nível fora (O/E fora de [0,85; 1,15] ou ECE > 0,03 na
    política do lab), com coorte madura fora da amostra.
15. **(I) Como defender um cutoff?** Economia (p\* = margem/(margem+perda)), apetite, capacidade, curva de
    sensibilidade (E09).
16. **(A) Por que não promover champion HIGH?** Gate técnico ≠ aprovação humana; limitações não aceitas por
    revisor independente (§4.16).
17. **(B) Diferença IFRS 9 e IFRS 17?** Instrumentos financeiros/ECL × contratos de seguro (§4.12).
18. **(B) Por que PD mensal não é anual?** 1−(1−p)^12 ≠ 12p; 1% ao mês ⇒ 11,36% ao ano.
19. **(I) Como controlar versão e rollback?** Registry com hash/assinatura/trilha encadeada; rollback só para versão
    aprovada; ensaio de rollback (E11).
20. **(B) O que você fez e o que foi portfólio?** Tabela §1, sem números de cliente.
21. **(B) AUC vs KS vs Gini?** §4.4; Gini = 2AUC−1; KS = máxima separação das CDFs.
22. **(B) O que é calibração?** PD prevista bate com a taxa observada por faixa; Brier/ECE/O-E.
23. **(I) Por que não usar acurácia?** Classe rara e custos assimétricos; acurácia premia aprovar todo mundo.
24. **(I) Como escolher o horizonte do alvo?** Produto, ciclo de cobrança, uso (concessão 12m; ECL lifetime),
    volume de eventos e tempo de maturação.
25. **(A) Reject inference?** Só observamos o desempenho dos aprovados; métodos (parcelamento, augmentation,
    faixa de teste) e limitações; o mais honesto é uma faixa experimental controlada.
26. **(I) Bootstrap pareado, por quê?** As duas métricas variam juntas na mesma amostra; o pareamento reduz a
    variância da diferença.
27. **(A) Vasicek em uma frase?** Um fator sistemático comum com correlação ρ; EL não muda, cauda cresce (E09).
28. **(I) LGD e EAD?** LGD = perda após recuperação (% da exposição); EAD = exposição no default (rotativo: sacado
    + CCF × não sacado).
29. **(I) PIT × TTC?** PIT acompanha o ciclo; TTC média do ciclo; uso diferente (provisão × capital).
30. **(A) Fairness: qual métrica?** AIR para triagem de aprovação, TPR/FPR por grupo para erro, calibração por
    grupo para PD; escolha depende do uso; revisar proxy, não ajustar cutoff por grupo (E08).
31. **(I) Por que o base value do SHAP não é a PD média?** Está em log-odds e a sigmoide é não linear (Jensen);
    E00: 0,153 × 0,215.
32. **(A) O champion foi escolhido no teste. Problema?** Winner's curse: métrica otimista; escolher em validação,
    reportar em holdout/OOT intocado (achado no RiskCredit).
33. **(I) O que monitorar em produção?** Qualidade (nulos, faixa, duplicados), estabilidade (PSI por feature e
    score), desempenho em safra madura (AUC, O/E, ECE), fairness, operação (latência, erros) — política em
    `MODEL_MONITORING_POLICY.yaml`.
34. **(I) Como garantir que treino e serving calculam a mesma feature?** Contrato de features, mesmo código
    versionado, paridade golden (E04 detectou skew de pré-processamento: delta 0,10 em 25 amostras).

---

## 8. Exercícios numéricos (com gabarito)

| # | Enunciado | Gabarito |
|---|---|---|
| 1 | PD 8%, LGD 60%, EAD 10.000. EL? | 480 |
| 2 | PD mensal 1% constante. PD 12m? | 1 − 0,99¹² = 11,36% |
| 3 | PD 12m 20%. PD mensal equivalente (hazard constante)? | 1 − 0,8^(1/12) = 1,84% |
| 4 | Bin: 5% dos bons e 10% dos maus. WoE e contribuição ao IV? | −0,693; 0,0347 |
| 5 | Ref. (0,2; 0,3; 0,5), atual (0,1; 0,3; 0,6). PSI? | 0,088 |
| 6 | Scorecard 600 em 50:1, PDO 20. Score em 100:1 e 25:1? PD em 600? | 620; 580; 1,96% |
| 7 | Prevalência 5%, TPR 80%, FPR 10%. P(mau\|alerta)? | 29,6% |
| 8 | 1.000 propostas, 200 maus; recusa 300, das quais 140 maus. TPR, FPR, aprovação, maus aprovados? | 70%; 20%; 70%; 60/700 = 8,57% |
| 9 | Margem 1.200 por bom, perda 6.000 por mau. Cutoff de PD de equilíbrio? | 16,7% |
| 10 | 1.000 contratos independentes, PD 2%. Média e DP do número de defaults? | 20; 4,43 |
| 11 | PD média prevista 4%, observada 5%. O/E e leitura? | 1,25: modelo subestima |
| 12 | p = (0,1; 0,8), y = (0; 1). Brier? | 0,025 |
| 13 | AUC 0,78. Gini? | 0,56 |
| 14 | Bernoulli p = 0,1. Variância? | 0,09 |

---

## 9. SQL: join point-in-time e maturação

```sql
-- 1) Features "as of" a data da decisão: só o último valor conhecido ANTES da proposta.
SELECT p.request_id, p.decision_date, f.utilization
FROM proposals p
LEFT JOIN LATERAL (
  SELECT utilization
  FROM feature_snapshots f
  WHERE f.customer_id = p.customer_id
    AND f.available_at <= p.decision_date        -- disponibilidade, não data de referência
  ORDER BY f.available_at DESC
  LIMIT 1
) f ON TRUE;

-- 2) Label de 12 meses com maturidade: desconhecido fica NULL, nunca 0.
SELECT c.contract_id, c.start_month,
       CASE
         WHEN d.first_90dpd_month IS NOT NULL
              AND d.first_90dpd_month <= c.start_month + INTERVAL '12 months' THEN 1
         WHEN c.start_month + INTERVAL '12 months' <= :as_of THEN 0
         ELSE NULL                                   -- janela aberta: NOT_YET_MATURED
       END AS default_12m
FROM contracts c
LEFT JOIN (SELECT contract_id, MIN(month) AS first_90dpd_month
           FROM delinquency WHERE dpd >= 90 GROUP BY contract_id) d USING (contract_id);

-- 3) Taxa de maus por safra, só com safras maduras.
SELECT date_trunc('month', start_month) AS safra, AVG(default_12m) AS bad_rate, COUNT(*) AS n
FROM labeled
WHERE default_12m IS NOT NULL
GROUP BY 1 ORDER BY 1;
```
Pegadinhas: `available_at` × `reference_date`; `AVG` ignora NULL (bom), mas `COALESCE(label, 0)` reintroduz o
viés do E05; join por cliente sem filtro de data é leakage.

## 10. Python mínimo (para escrever no quadro)

```python
import numpy as np
def psi(ref, cur, bins=10, alpha=0.5):
    edges = np.unique(np.quantile(ref[~np.isnan(ref)], np.linspace(0, 1, bins + 1)))
    edges[0], edges[-1] = -np.inf, np.inf                      # pontas abertas
    def share(x):
        idx = np.where(np.isnan(x), len(edges) - 1, np.searchsorted(edges, x, side="left") - 1)
        idx = np.clip(idx, 0, len(edges) - 1)                   # último bucket = missing
        counts = np.bincount(idx, minlength=len(edges)) + alpha  # suavização normalizada
        return counts / counts.sum()
    e, a = share(ref), share(cur)
    return float(np.sum((a - e) * np.log(a / e)))

def ks(y, p):
    order = np.unique(p)                                        # avalia nos valores únicos (empates)
    cdf_bad = np.searchsorted(np.sort(p[y == 1]), order, side="right") / (y == 1).sum()
    cdf_good = np.searchsorted(np.sort(p[y == 0]), order, side="right") / (y == 0).sum()
    return float(np.max(np.abs(cdf_bad - cdf_good)))
```
SHAP em três linhas: `explainer = shap.TreeExplainer(model, background, feature_perturbation="interventional",
model_output="raw")`; `phi = explainer.shap_values(X)`; confira `base + phi.sum(1) ≈ margin`. A versão completa
e testada está em `cloud360/credit_risk/metrics.py` e `explain.py`.

## 11. Comportamentais (STAR) — preencha só com fatos reais

Modelos de estrutura, **sem eventos inventados**. Substitua os colchetes por fatos que você viveu.

- **Erro de método que você encontrou:** S [monitoramento de um modelo existente] · T [garantir alertas
  confiáveis] · A [identifiquei o problema de bins/missing no cálculo de estabilidade; propus a correção e
  testes] · R [o que mudou de fato; sem números do cliente].
- **Discordância técnica:** S [pedido de retreino após alerta] · T [decidir com evidência] · A [separei
  estabilidade de desempenho, pedi safra madura] · R [decisão tomada].
- **Comunicar para não técnicos:** S · T · A [traduzi PSI/AUC em aprovação e perda] · R.
- **Aprender algo rápido:** S [nova ferramenta/norma] · T · A · R.

## 12. O que não dizer

- "Turnover é default." · "Multipliquei a PD mensal por 12." · "O SHAP mostra a causa." · "O base value é a PD
  média." · "O modelo está aprovado" (RiskCredit está pendente). · "Está em produção" (é laboratório local). ·
  Qualquer número, campo ou tela do cliente da consultoria.

## 13. Referências

James et al., *An Introduction to Statistical Learning* (statlearning.com) · guia do scikit-learn ·
documentação do SHAP e do XGBoost · MLflow · Evidently (drift) · Fairlearn · NIST AI RMF · IFRS 9 e IFRS 17
(ifrs.org) · normas do BCB (busca de normas; Resolução CMN 4.966/2021). Verifique versões antes de citar requisito.
