# Padrão de produção de Shorts — Tech & Chips e Finanças Explicadas

**Escopo:** Shorts verticais `9:16`, 1080×1920, duração final de 45–60 segundos. Este documento define direção editorial e de produção; os JSONs dos pilotos permanecem estritamente compatíveis com o schema atual. As notas de câmera e efeitos sonoros ficam fora do JSON porque o schema não oferece campos para elas.

---

## 1. BIBLIOTECA BASE DO PROJETO (REUTILIZAÇÃO E CONSISTÊNCIA)

Consulte primeiro [`agents/biblioteca_visual_shorts.md`](biblioteca_visual_shorts.md) antes de criar qualquer cena. A biblioteca separa o que realmente existe no código do que é somente uma sugestão de direção. Para cada cena nova, anote o motivo/componente escolhido, a paleta, a margem segura e a fonte da afirmação factual. Só acrescente asset novo se ele estiver no projeto ou tiver origem/licença registrada.

**Base confirmada no código:** `agents/brand_system.py` define cores, fontes e margens; `agents/hyperframes_components.py` reconhece `title_card`, `bar_chart`, `line_chart`, `kpi_card`, `comparison` e `lower_third`, além de motivos vetoriais de chip, fluxo, moedas e barras. Não foi confirmado catálogo de personagens, imagens de stock, música ou SFX. Em vez de sugerir mascotes inexistentes, estes pilotos usam formas e diagramas, com `character_preset` informando `none_symbolic_motif_only`.

**Tech & Chips.** Fundo escuro, ciano `#22D3EE` para dados/tecnologia e âmbar `#F59E0B` para alerta/limite; fontes Outfit, Inter e JetBrains Mono. Reutilizar cartão de título, chip vetorial, caminho/fluxo de dados e, quando houver dados reais, gráfico ou KPI. Temas como `paper_dark_amber_alert` são rótulos de storyboard, não arquivos de imagem.

**Finanças Explicadas.** O sistema ativo do projeto usa papel/creme `#F7F4EC`/`#EFE9DA`, verde `#059669` e âmbar `#D97706`; fontes Playfair Display, Inter e IBM Plex Mono. Reutilizar moedas, barras, etiquetas e cartões de comparação. Há uma divergência: o dossiê editorial menciona ardósia, enquanto `brand_system.py` aplica papel/creme. Este padrão segue o código para não prometer aparência diferente da renderizada; a reconciliação do dossiê fica separada.

**Enquadramento seguro.** Compor para 1080×1920 e manter texto/elemento essencial em `x=120–888`, `y=288–1248`; abaixo de `y=840`, respeitar o limite horizontal mais estreito até `x=780` por causa da faixa de ações das plataformas. O topo e a parte inferior podem conter apenas textura. Rodar a checagem de Shorts do HyperFrames quando essa rota for usada e inspecionar quadros. O fallback Pillow tem margens de 96 px; não usar esse valor como substituto da zona segura da plataforma.

**Personagens e câmera.** Não tratar nomes encontrados em roteiros antigos como prova de assets disponíveis. Enquanto não houver catálogo confirmado, usar apenas motivos vetoriais. A composição HyperFrames anima cartões, textos e gráficos; movimentos de câmera contínuos não são campo do JSON atual. Escrever zoom/pan como direção de produção e só dizer que foi aplicado se a rota de render realmente o executar.

---

## 2. REGRAS DE RITMO, CORTES, MOVIMENTO E ÁUDIO

### Ritmo e retenção

- Mostrar gancho visual/textual desde o primeiro frame; nada de tela preta ou logo antes da ideia.
- Manter o Short entre 45 e 60 segundos na mídia final. Planejar 6–8 cenas de conteúdo, em geral com 6–10 segundos cada; o teto atual do schema é 12 cenas. O tempo no JSON é alvo/piso, não autorização para acelerar fala: medir o áudio real antes de aprovar a duração final.
- Usar cortes/subbeats de aproximadamente 1–1,5 segundo nos momentos de maior dinamismo (pergunta, revelação, comparação ou mudança de escala), não como regra para trocar tudo o tempo todo. Manter a ideia e a narração de cada cena principal juntas; anotar microcortes na ficha de direção.
- Variar intensidade: gancho rápido, explicação visual, pausa curta para leitura e payoff. Evitar apresentação longa, silêncio sem intenção, repetição e uma sequência de cartões idênticos.
- Narração direta em português brasileiro. Explicar a sigla ou termo técnico na primeira vez; usar uma ideia principal por cena. Confirmar tempo por TTS/medição real, não apenas por contagem aproximada de palavras.

### Movimento e transições

- Proibir entradas/saídas lineares e duras: usar aceleração/frenagem natural. Preferir ease-out longo para a entrada; a saída deve ser suave e aproximadamente 40–50% mais curta que a entrada.
- Usar movimento sutil e contínuo de câmera (push-in ou pan leve) como direção quando suportado; manter textos legíveis e imóveis depois de assentarem. Não usar flutuação/pulsação infinita para simular movimento.
- Fazer a próxima ação começar quando a anterior já estiver em andamento, sem mostrar todos os elementos ao mesmo tempo. Variar 3–5 transições causadas por algo visual: cartão que vira comparação, objeto que atravessa o quadro, fluxo que muda de rota. Reservar cortes secos para punch-ins intencionais; evitar crossfade genérico entre mundos.
- Acelerar somente nos beats dinâmicos. Dar ao payoff tempo de leitura; não cortar a palavra que contém a conclusão.

### Destaques e áudio

- Usar uma palavra/quantia/seta por vez como foco; cor ciano/âmbar em Tech e verde/âmbar em Finanças. Gráficos, cifras e setas só entram com contexto/fonte ou indicação clara de exemplo hipotético.
- Os `caption_highlights` devem ser frases curtas que apareçam literalmente na narração da mesma cena. A legenda palavra a palavra vem da fala/TTS; manter até quatro palavras visíveis por grupo em 9:16, conforme o tema de marca.
- A voz é o relógio da edição: a palavra falada deve iniciar o destaque, e o SFX deve chegar junto ou um quadro depois da ação visual.
- Efeitos sonoros são curtos, raros e discretos: pop/tap no pouso de elemento; whoosh em corte/objeto grande; tick apenas para texto desenhado em partes. Não usar clique sem cursor visível, nem ding/chime sintético. Como ponto de partida, manter cada SFX pelo menos cerca de 12 dB abaixo do pico da narração e reduzir se competir com consoantes; a narração deve continuar claramente em primeiro plano.
- Trilha somente se houver arquivo local/licenciado e possibilidade de mixagem; escolher instrumental discreta e abaixá-la sob a voz. Não declarar que áudio foi mixado sem render/QA. O `media_pipeline.py` atual não confirma uma faixa de SFX/trilha; por isso, as sugestões abaixo são cues de produção, não efeitos já entregues.
- Não adicionar inscrição, like ou comentário no meio. O padrão omite CTA; qualquer convite solicitado só pode aparecer no encerramento.

---

## 3. TEMPLATE PADRÃO DE ROTEIRO POR CENA

Usar a ficha de direção para produção e um arquivo JSON separado para o runner. As colunas de movimento/câmera/SFX não pertencem ao JSON executável: o schema Pydantic estrito proíbe propriedades extras. No JSON, a raiz atual contém `channel`, `aspect_ratio`, `project_title`, `fontes` e `scenes`; cada cena contém os campos obrigatórios `scene_id`, `role`, `top_title`, `bg_theme`, `character_preset`, `analogy_visual`, `narration`, `caption_highlights` e `duration_sec`. `fontes` contém objetos `titulo`/`url`; usar URL consultada e pública. Não adicionar campos de câmera ou SFX.

| ID / tempo | Duração alvo | Narração (curta, direta e factual) | Cena / elemento da biblioteca | Movimento / transição (ficha, não JSON) | Destaque na tela | SFX discreto |
|---|---:|---|---|---|---|---|
| `short_01` | 6–10 s | A fala literal do campo `narration`; medir por TTS. | Um componente/motivo escolhido na biblioteca. | Entrada com ease-out; listar microcortes de 1–1,5 s só se ajudarem a ideia. | 1–3 expressões faladas literalmente em `caption_highlights`. | Cue/tempo ou “sem SFX”; não criar asset por suposição. |
| `short_02` | 6–10 s | Uma ideia principal, com jargão explicado. | Reutilizar paleta e motivo; registrar novidade se houver. | Movimento sutil; saída mais curta; transição com causa visual. | Destaque no beat exato da fala. | Opcional, muito abaixo da voz. |

**Validação antes de aprovar:** validar o JSON em `VideoScript` (`backend/app/schemas.py`); IDs únicos, `9:16`, até 12 cenas, fontes públicas e highlights literais; zero placeholders em qualquer texto visível/falado; zero CTA no meio; conferir duração TTS entre 45–60 s. Não introduzir números técnicos ou financeiros sem fonte. Se usar aritmética inventada para explicar, identificar no áudio e tela como exemplo hipotético.

---

## 4. ROTEIRO PILOTO 1 — TECH & CHIPS (45 A 60 s)

**Tema:** Como a memória HBM acelera a inteligência artificial. **Plano de tempo:** cerca de 51 segundos como piso, a confirmar com TTS real. Não há benchmark, número de geração nem promessa de ganho universal.

| Cena / tempo | Duração | Narração | Visual consultado | Movimento / microcortes | Destaque sincronizado | SFX (opcional, abaixo da voz) |
|---|---:|---|---|---|---|---|
| `tech_hbm_01` · 00:00–00:08,5 | 8,5 s | “Uma GPU de inteligência artificial pode calcular depressa e ainda assim ficar esperando. Às vezes, o limite está em como os dados chegam.” | Cartão de título + motivo chip/fluxo; o gargalo é abstrato, não um produto específico. | Gancho visível no quadro 0; em 1–1,5 s, aproximar o chip; frear os pontos de dados no gargalo; fechar com corte no sentido do fluxo. | “FICAR ESPERANDO” e “DADOS CHEGAM”. | Um tap/pop curto quando o fluxo para; apenas se houver asset local autorizado. |
| `tech_hbm_02` · 00:08,5–00:17 | 8,5 s | “HBM vem do inglês High Bandwidth Memory: memória de alta largura de banda, pensada para mover muitos dados.” | Cartão tipográfico `title_card` e motivo `flow`; expandir HBM com texto grande. | Palavra HBM já entra no começo; revelar a explicação em dois beats de 1–1,5 s; pan leve para a direita apenas se estiver implementado. | “MEMÓRIA DE ALTA LARGURA DE BANDA”; “MOVER MUITOS DADOS”. | Whoosh curto na mudança de cartão, muito abaixo da fala. |
| `tech_hbm_03` · 00:17–00:25,5 | 8,5 s | “Ela empilha camadas de memória na vertical, como andares de uma torre, em um pacote compacto.” | Motivo de chip e diagrama vetorial em camadas; sem foto ou detalhe de fabricação inventado. | Empilhar blocos em 3 passos; cortes de 1–1,5 s durante a subida; repouso breve após a pilha se completar. | “CAMADAS DE MEMÓRIA”; “NA VERTICAL”; “PACOTE COMPACTO”. | Um toque de papel ao completar a pilha; não repetir em cada camada. |
| `tech_hbm_04` · 00:25,5–00:34 | 8,5 s | “Vias que atravessam o silício e microconexões ligam as camadas. A interface ampla move dados em paralelo.” | Diagrama em corte estilizado, vias e linhas paralelas; rótulos “camadas” e “dados”. | Fazer as ligações acenderem de baixo para cima com easing; trocar para linhas paralelas em beats de 1–1,5 s; sem movimento linear. | “ATRAVESSAM O SILÍCIO”; “INTERFACE AMPLA”; “DADOS EM PARALELO”. | Um tick suave junto à ligação principal, se existir efeito licenciado. |
| `tech_hbm_05` · 00:34–00:42,5 | 8,5 s | “Em certas configurações, a HBM fica no mesmo pacote do processador. Isso encurta o caminho físico dos dados.” | Cartão de comparação espacial: memória e processador próximos; esquema sem marca de fabricante. | Aproximar os dois blocos com um push suave; encurtar o traçado do caminho; manter rótulos estáveis para leitura. | “MESMO PACOTE”; “CAMINHO FÍSICO”. | Whoosh muito leve no deslocamento; não cobrir a explicação. |
| `tech_hbm_06` · 00:42,5–00:51,5 | 9 s | “Isso pode ajudar em tarefas que movem muitos dados, como IA. Mas o desempenho depende do sistema e da carga de trabalho.” | Motivo `flow` conectando memória e processador; payoff em cartão tipográfico, sem medidor fictício. | Fluxo chega ao processador; pausa de leitura antes do “Mas”; fechar em quadro limpo por pelo menos 2 s. | “TAREFAS QUE MOVEM MUITOS DADOS”; “DESEMPENHO DEPENDE”; “CARGA DE TRABALHO”. | Sem SFX no fecho; deixar a conclusão clara. |

JSON compatível: [`output/local_batch/shorts_piloto_tech_chips_hbm_20261204.json`](../output/local_batch/shorts_piloto_tech_chips_hbm_20261204.json). As afirmações estruturais se baseiam na Micron e na Samsung Semiconductor; a fonte da Micron também contextualiza a proximidade do processador. Não se transferem números de produto/geração entre fabricantes.

---

## 5. ROTEIRO PILOTO 2 — FINANÇAS EXPLICADAS (45 A 60 s)

**Tema:** Parcela pequena ou custo total? Como comparar crédito. **Plano de tempo:** cerca de 52–53 segundos como piso, a confirmar com TTS real. Os valores do exemplo são inventados apenas para demonstrar soma simples e estão rotulados como hipotéticos; não são taxa, oferta ou simulação de mercado.

| Cena / tempo | Duração | Narração | Visual consultado | Movimento / microcortes | Destaque sincronizado | SFX (opcional, abaixo da voz) |
|---|---:|---|---|---|---|---|
| `fin_cet_01` · 00:00–00:08,5 | 8,5 s | “A parcela parece pequena. Mas quanto você vai pagar no total? Olhar só o valor mensal esconde a conta.” | Motivo de moedas/barras; etiqueta da parcela abre para uma etiqueta do total. | Mostrar pergunta no quadro 0; fazer a etiqueta se abrir em beats de 1–1,5 s; segurar “no total” para leitura. | “PARCELA PARECE PEQUENA”; “PAGAR NO TOTAL”; “VALOR MENSAL”. | Tap discreto quando o total aparece. |
| `fin_cet_02` · 00:08,5–00:17 | 8,5 s | “Exemplo hipotético: mil reais à vista ou dez parcelas de cento e vinte. Somando, dá mil e duzentos reais.” | Dois cartões de papel com “EXEMPLO HIPOTÉTICO”; dez parcelas se agrupam em total R$ 1.200. | Fazer a soma aparecer em dois beats; evitar contador frenético ou símbolo de oferta real. | “EXEMPLO HIPOTÉTICO”; “DEZ PARCELAS”; “MIL E DUZENTOS REAIS”. | Um toque de papel no resultado; sem som em cada parcela. |
| `fin_cet_03` · 00:17–00:25,5 | 8,5 s | “Esse total ajuda, mas juros não mostram sozinhos os custos da operação de crédito. É aí que entra o CET.” | Etiqueta de juros se desdobra em outros itens; paleta creme, verde e âmbar ativa. | Câmera/pan sutil sobre a lista; revelar os itens um por vez em 1–1,5 s; parar no CET. | “JUROS”; “CUSTOS DA OPERAÇÃO”; “CET”. | Whoosh curto apenas na abertura da etiqueta. |
| `fin_cet_04` · 00:25,5–00:34 | 8,5 s | “CET significa Custo Efetivo Total. Reúne juros, tarifas, tributos, seguros e outras despesas da operação.” | `comparison`/cartões empilhados, cada rótulo entra como parte do custo; não usar marca de instituição. | Montar camadas com easing suave; o título CET fica estático após aterrissar. | “CUSTO EFETIVO TOTAL”; “JUROS”; “OUTRAS DESPESAS”. | Um tap suave quando a sigla se resolve. |
| `fin_cet_05` · 00:34–00:43 | 9 s | “Segundo o Banco Central, o CET deve ser informado antes da contratação para comparar propostas. Confira também a soma das parcelas e as condições.” | Duas fichas abstratas, sem taxa inventada; lupa percorre CET, parcelas e condições. | Levar a lupa de um cartão ao outro; microcortes de 1–1,5 s só nos três itens de comparação. | “INFORMADO ANTES DA CONTRATAÇÃO”; “COMPARAR PROPOSTAS”; “SOMA DAS PARCELAS”. | Sem clique de cursor; se houver SFX, usar toque sem imitar ação inexistente. |
| `fin_cet_06` · 00:43–00:52 | 9 s | “Compare valor total e condições. Parcela menor não prova que a oferta custa menos: o conjunto é que importa.” | Cartão final “valor total / condições / o que inclui”; motivo de barras/etiquetas. | Segurar a conclusão; leve afastamento, se implementado; quadro final sem CTA. | “VALOR TOTAL”; “PARCELA MENOR”; “CONJUNTO É QUE IMPORTA”. | Sem SFX no fecho; priorizar a voz. |

JSON compatível: [`output/local_batch/shorts_piloto_financas_cet_20261204.json`](../output/local_batch/shorts_piloto_financas_cet_20261204.json). Fonte principal: Banco Central do Brasil; Resolução CMN nº 4.881/2020 e Glossário do BC confirmam o que compõe o CET. O exemplo de R$ 1.000 versus 10 × R$ 120 é somente aritmética hipotética, sem taxa real.

---

## 6. SKILL REUTILIZÁVEL DO PROJETO

A skill `motionstudio-shorts-production` transforma este documento e [`agents/biblioteca_visual_shorts.md`](biblioteca_visual_shorts.md) em procedimento reutilizável: consulta obrigatória da biblioteca, uso do sistema de marca existente, pesquisa e fontes para fatos, fichas de direção separadas do JSON, movimentos com easing, cuts curtos apenas nos beats dinâmicos e áudio abaixo da voz. O schema e o renderer prevalecem sobre qualquer desejo de colocar câmera/SFX como campos executáveis. Nenhum vídeo ou asset foi gerado nesta entrega.

### Como pedir o próximo vídeo em 3 passos

1. Diga o canal (`Tech & Chips` ou `Finanças Explicadas`), o tema e a ideia/ângulo que quer explicar.
2. Diga a duração desejada entre 45 e 60 segundos e confirme o formato `9:16`; informe se há voz, música ou assets locais autorizados a usar.
3. Peça: “Use a skill `motionstudio-shorts-production`: pesquise e cite fontes, consulte a biblioteca visual, entregue o JSON compatível e a ficha de direção com timing, movimento, destaques e SFX.”

A skill `motionstudio-shorts-production` foi validada e empacotada em [`skills/motionstudio-shorts-production.skill`](../skills/motionstudio-shorts-production.skill).

### Fontes consultadas para os pilotos

- Micron, “High-bandwidth memory (HBM)”: https://www.micron.com/products/memory/hbm
- Samsung Semiconductor, “HBM”: https://semiconductor.samsung.com/dram/hbm/
- Banco Central do Brasil, “Cuidados na hora de contratar uma operação de crédito”: https://www.bcb.gov.br/meubc/faqs/s/emprestimos-e-financiamentos
- Conselho Monetário Nacional, Resolução CMN nº 4.881, de 23/12/2020: https://www.bcb.gov.br/content/estabilidadefinanceira/especialnor/Resolu%C3%A7%C3%A3o4881.pdf
- Banco Central do Brasil, “Glossário Simplificado de Termos Financeiros”: https://www.bcb.gov.br/content/cidadaniafinanceira/documentos_cidadania/Informacoes_gerais/glossario_cidadania_financeira.pdf
