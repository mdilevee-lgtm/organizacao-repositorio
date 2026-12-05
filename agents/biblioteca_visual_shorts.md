# Biblioteca visual base — Shorts 9:16

**Regra de uso:** consultar este arquivo antes de montar qualquer storyboard ou cena. Para cada cena, registrar o motivo visual escolhido, o elemento reutilizado e qualquer necessidade que ainda não exista. Não criar a mesma composição do zero sem motivo; não afirmar que existe um asset se ele não foi localizado no projeto.

## Fontes de verdade do projeto

1. `agents/brand_system.py`: paletas, tipografia, safe areas, captions e ritmo de entrada/saída por canal.
2. `agents/hyperframes_components.py`: componentes de cena reconhecidos (`title_card`, `bar_chart`, `line_chart`, `kpi_card`, `comparison`, `lower_third`) e motivos vetoriais (`chip`, `flow`, `coins`, `bars`).
3. `agents/hyperframes_renderer.py`: composição HyperFrames e captions animadas; use `npx hyperframes check` com zona `shorts` para validar 9:16.
4. `agents/media_pipeline.py`: pipeline local de voz, legendas e vídeo; a direção de câmera e os SFX anotados em uma ficha não são automaticamente serializados no JSON.
5. `backend/app/schemas.py`: contrato estrito; não inserir propriedades que não estejam declaradas nesse schema.
6. `agents/canais_dossie.md`: escopo editorial e tom, não fonte factual.

## Vocabulário visual confirmado

| Canal | Aparência efetiva no `brand_system.py` | Tipografia declarada | Motivos / componentes confirmados |
|---|---|---|---|
| Tech & Chips | Fundo `#090D16`/`#111827`, cartões azul-escuros, ciano `#22D3EE` para dados e âmbar `#F59E0B` para alertas ou pontos de atenção. Estética registrada: `Dark Blueprint / Silicon Neon`. | Outfit (títulos), Inter (corpo), JetBrains Mono (dados). | Motivos vetoriais de chip e fluxo; cartões de título/KPI/comparação; gráficos de barras/linha e lower third. |
| Finanças Explicadas | Papel/creme `#F7F4EC`/`#EFE9DA`, cartões claros, verde `#059669` e âmbar `#D97706`. Estética registrada: `Editorial Papel & Creme`. | Playfair Display (títulos), Inter (corpo), IBM Plex Mono (dados). | Motivos vetoriais de moedas e barras; cartões de título/KPI/comparação; gráficos de barras/linha e lower third. |

**Divergência editorial a acompanhar:** `canais_dossie.md` descreve Finanças como ardósia, enquanto o sistema de marca ativo aplica papel/creme. Para renderização nesta versão, siga `brand_system.py` e preserve verde/âmbar; não troque a paleta silenciosamente. A decisão de reconciliar o dossiê é separada deste padrão.

## Catálogo reutilizável por canal

### Tech & Chips

- **Cartão base:** `title_card`; título curto, uma frase de apoio e motivo `chip` ou `flow`.
- **Fluxo/gargalo:** motivo `flow`; mostrar poucas rotas de dados, com um ponto de estreitamento/espera. Ciano indica movimento ou informação; âmbar marca o gargalo.
- **Memória em camadas:** usar formas empilhadas como diagrama explicativo. É um desenho esquemático, não uma imagem de produto nem um diagrama de fabricação em escala.
- **Comparação/KPI/gráfico:** `comparison`, `kpi_card`, `bar_chart` ou `line_chart` somente quando houver valores e contexto verificados; não gerar números decorativos que pareçam medições.
- **Metadados de cena:** `paper_dark_amber_alert` e `paper_slate_cyan_flow` aparecem em exemplos do projeto; são nomes de tema, não arquivos de imagem.

### Finanças Explicadas

- **Cartão base:** `title_card`; uma pergunta cotidiana e uma resposta por vez.
- **Fluxo do dinheiro:** motivo vetorial `coins` ou `bars`; usar etiquetas, parcelas ou saldos apenas com números fornecidos/verificados ou explicitamente rotulados como exemplo hipotético.
- **Comparação:** cartões empilhados verticalmente, não lado a lado apertados; destacar total e condições, sem sugerir oferta real.
- **Metadados de cena:** usar descrição que corresponda à paleta efetiva, por exemplo `paper_cream_emerald_cost`. É um rótulo de roteiro, não um asset preexistente.

## Personagens, cenas, câmera e som: disponibilidade real

- **Personagens:** não há catálogo de sprites/personagens confirmado no renderer atual. Nomes legados como `friendly_finance_guide` ou `blocker_cutout_character` em roteiros antigos não provam que exista um asset renderizável. Para estes pilotos, `character_preset: "none_symbolic_motif_only"` significa explicitamente “sem personagem”; os símbolos vêm dos motivos vetoriais já confirmados.
- **Cenários e imagens:** os fundos, grades e motivos vetoriais são gerados pelo código; não foi confirmada uma biblioteca de fotos, vídeos ou fundos externos. Não inventar uso de imagens licenciadas. Se necessário, consultar/obter asset autorizado separadamente.
- **Câmera:** entradas de cartões, texto e gráficos têm animações no renderer HyperFrames. Movimento contínuo de câmera (push/pan) deve ser tratado como direção de produção enquanto não existir um campo/implementação correspondente no roteiro executável; o fallback de frame Pillow produz quadros estáticos.
- **Áudio:** a pipeline atual sintetiza narração e cria SRT; não foi confirmada uma biblioteca local de música/SFX nem uma faixa de mixagem SFX. As sugestões sonoras na ficha são cues, não arquivos gerados. Só usar efeitos disponíveis/licenciados e não alegar que foram mixados se não o foram.

## Zona segura para composição vertical

Trabalhar em 1080×1920. Pelo sistema de marca, manter conteúdo essencial na faixa `x=120–888`, `y=288–1248`; abaixo de `y=840`, reduzir a área horizontal até `x=780` para evitar a faixa de ações. Reservar o topo e a área inferior para interface do aplicativo. Legendas queimadas devem ficar dentro da área segura e não cobrir o elemento principal. Rodar o check de Shorts sempre que HyperFrames for usado e inspecionar quadros; a margem de 96 px do fallback Pillow não substitui a zona de segurança da plataforma.

## Ficha de consulta antes de cada cena

Preencher antes de animar:

- Canal/paleta escolhida:
- Motivo/componente reutilizado:
- Elemento novo realmente necessário (e fonte/licença, se aplicável):
- Zona segura e posição do texto:
- Movimento/transição solicitado (direção de produção ou implementação confirmada):
- Cue de áudio disponível/licenciado ou “sem SFX”:
- Afirmação factual da cena e fonte associada:
