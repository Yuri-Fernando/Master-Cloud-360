# PR-34 · ADWIN e detecção de drift

O AIOps tinha um único detector de mudança online, o Page-Hinkley. O ADWIN
(Bifet e Gavaldà, 2007) estava no plano, mas ficou fora porque dependia do
pacote `river`. Agora ele está em `cloud360/aiops/detectors.py`, só com a
biblioteca padrão. Dados sintéticos apenas; custo R$ 0.

## Como funciona

- A janela guarda até 256 pontos recentes.
- A cada ponto novo, o ADWIN testa todos os cortes entre uma parte antiga (W0)
  e uma nova (W1), com pelo menos 5 pontos de cada lado. W0 é descartada quando
  a diferença das médias passa do limite da versão com variância:
  `eps = sqrt(2/m · var · ln(2/δ')) + 2/(3m) · ln(2/δ')`, com
  `m = 1/(1/n0 + 1/n1)` e `δ' = δ/n`, para `δ = 0,002`.
- O alarme dispara só quando a média nova é maior que a antiga, como nos
  demais detectores de latência.
- A escala vem dos 20 primeiros pontos (mediana dos valores absolutos). Nenhum
  valor futuro é usado, e nenhum ponto do aquecimento gera alarme.
- É o teste exato sobre uma janela limitada, e não a aproximação por
  histograma exponencial do artigo. Essa aproximação só faz diferença em fluxos
  sem limite de tamanho.

## Reproduzir

```powershell
py -3.10 -B -m unittest cloud360.tests.test_aiops
py -3.10 -B -m cloud360.aiops.drift_proof   # cerca de 2 minutos
```

## A prova

`cloud360/aiops/drift_proof.py` gera séries de 600 pontos com sementes fixas,
com a mudança no ponto 300:

- degrau, de 60 a 100 % do nível base;
- degrau sobre série sazonal;
- rampa de 120 pontos;
- só variância (ruído 3 vezes maior, mesma média);
- estacionárias, planas e sazonais.

Os limiares foram fixados no código antes da rodada:

- detectar pelo menos 90 % dos degraus e rampas;
- no máximo 0,5 falso alarme por 1.000 pontos estacionários;
- alarme de alta em no máximo 10 % das séries com mudança só de variância.

A prova também roda a avaliação de 40 cenários de incidente do PR-15, agora
com o ADWIN incluído.

## Resultado

O código entrou no commit `3fca938`, e a rodada
`cloud360-pr34-drift-aa2caccd1293` rodou em árvore limpa: 5/5 PASS. A rodada
anterior, `9f2c007a0745`, teve o mesmo resultado com a árvore alterada; as
séries são reproduzíveis, então os números são idênticos.

| Medida | ADWIN | Page-Hinkley |
| --- | --- | --- |
| Degraus e rampas detectados (120 séries) | 100 % | 100 % |
| Atraso médio (pontos) | 35,2 | 16,6 |
| Atraso máximo (pontos) | 79 | 68 |
| Séries com alarme antes da mudança | 0 | 34 |
| Falsos alarmes por 1.000 pontos estacionários | 0,0 | 2,104 |
| Alarme de alta com mudança só de variância | 0 % | 67,5 % |
| Incidentes detectados (avaliação de 40 cenários) | 92,4 % | 88,0 % |
| MTTD nos incidentes | 106,6 s | 148,1 s |

O ADWIN troca velocidade por confiança. Ele demora cerca do dobro para
confirmar um drift, mas não deu nenhum falso alarme. O Page-Hinkley alarmou em
34 das 120 séries antes da mudança e confundiu ruído maior com aumento de
média em 67,5 % dos casos.

Nos incidentes curtos (picos de 20 a 60 pontos), os dois têm F1 baixo
(ADWIN 0,045, Page-Hinkley 0,043). Isso é esperado: um detector de mudança marca o início do
evento, não cada ponto dele. O melhor detector por ponto continua sendo o
Isolation Forest. O papel do ADWIN é outro: confirmar que o nível mudou e ficou
mudado, como depois de um deploy ou de um crescimento de carga.

## Limites

- Só séries sintéticas. Não há tráfego real.
- O alarme considera só aumento. Uma queda de latência não é tratada como
  incidente.
- O custo por ponto é proporcional à janela (até 256 testes de corte). Isso
  basta para métricas a cada 10 s, mas não para fluxos de alta frequência.
