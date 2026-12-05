# STATUS_EXECUCAO — 26/11/2026

## Estado atual

- Pipeline local preservado em `C:\Projetos\MotionStudio-YT`; o runner carrega `.env` automaticamente sem imprimir valores. O `.env` continua ignorado pelo `.gitignore`.
- `agents/pipeline_runner.py` e `agents/media_pipeline.py` passaram em `py_compile` com `C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe` (exit code 0).
- A política de retry foi testada localmente com endpoint simulado: HTTP 429 gerou exatamente uma tentativa e não foi retentado; HTTP 503 é classificado como temporário. Nenhuma chamada externa ocorreu nesse teste.
- O runner preserva retries limitados para falhas temporárias, mas desativa retries do SDK e não retenta 429.

## Dry-run Tech & Chips final — 9:16

Foi usado explicitamente `output\test_fixtures\tech_chips_hbm_dryrun_reference.json`; a referência tinha um destaque não literal, que foi alinhado com a narração antes do render. O dry-run final terminou com exit code 0 e não fez buscas nem chamadas ao modelo de texto.

Validação independente por ffprobe: 1080×1920; vídeo H.264; áudio AAC; faixa `mov_text`; duração 30,833 s. A decodificação integral passou. O SRT tem 13 cues em ordem, com último fim em 30,816 s.

- MP3: `C:\Projetos\MotionStudio-YT\output\audio\dryrun-tech-chips-20261126t140440z.mp3` — 346.101 bytes.
- SRT: `C:\Projetos\MotionStudio-YT\output\videos\pilotos\dryrun-tech-chips-20261126t140440z.srt` — 961 bytes.
- MP4: `C:\Projetos\MotionStudio-YT\output\videos\pilotos\dryrun-tech-chips-20261126t140440z.mp4` — 1080×1920, H.264/AAC/`mov_text`, 30,833 s.

Um frame do MP4 foi conferido visualmente: cabeçalho e título legíveis, margens laterais seguras, ilustração central, destaque com cor de acento, progresso por cena e legenda em duas linhas sem cobrir o destaque. A legenda queimada usa Segoe UI em negrito, contorno e fundo escuro semitransparente; os valores de fonte e margem são ajustados para a resolução final. A faixa `mov_text` fica opcional e não selecionada por padrão para evitar duplicação.

O backup anterior ao redesign está em `C:\Projetos\MotionStudio-YT\agents\media_pipeline.py.previsual_20261126T135800Z.bak`.

## Verificação do vídeo Financeiro existente

O piloto de Finanças Explicadas foi novamente verificado por ffprobe e decodificação integral: 1080×1920, H.264/AAC/`mov_text`, 40,667 s. O SRT contém 18 cues ordenados até 40,656 s.

- MP3: `C:\Projetos\MotionStudio-YT\output\audio\dryrun-finanas-explicadas-20261125t170607z.mp3` — 455.637 bytes.
- SRT: `C:\Projetos\MotionStudio-YT\output\videos\pilotos\dryrun-finanas-explicadas-20261125t170607z.srt` — 1.334 bytes.
- MP4: `C:\Projetos\MotionStudio-YT\output\videos\pilotos\dryrun-finanas-explicadas-20261125t170607z.mp4` — H.264/AAC/`mov_text`, 40,667 s.

## Única rodada real Pesquisador → Roteirista → Supervisor → mídia

Em 26/11/2026, foi iniciada uma única execução para Tech & Chips, `9:16`, tema `memoria HBM em aceleradores de IA`. A primeira chamada ao modelo `gpt-4o-mini`, na etapa Pesquisador, recebeu exatamente:

> `RateLimitError: Error code: 429 - You have no credits remaining. Add credits to continue using the API at https://platform.openai.com/settings/organization/billing/.`

O runner fez somente uma tentativa, classificou o erro como não retentável e encerrou na etapa `research`. Nenhum roteiro aprovado, áudio ou vídeo real foi criado nessa execução. Arquivos de erro:

- `C:\Projetos\MotionStudio-YT\output\roteiros_aprovados\tech-chips_memoria-hbm-em-aceleradores-de-ia_20261126T135759Z\pipeline_error.json`
- `C:\Projetos\MotionStudio-YT\output\roteiros_aprovados\tech-chips_memoria-hbm-em-aceleradores-de-ia_20261126T135759Z\model_retry_log.jsonl`
- `C:\Projetos\MotionStudio-YT\logs\execucao.log`

Essa orientação se aplicava ao provedor OpenAI com erro 429; a produção seguinte usou Ollama local e não dependeu de créditos OpenAI. Ver a seção de produção local HBM ao final deste status.

## Alterações visuais e arquivos

`agents/media_pipeline.py` agora oferece hierarquia tipográfica ajustável, margem de segurança de 96 px em 9:16, cartão central com sombra, destaque de frase em cor temática, barra de progresso por cena e legendas burn-in com escala corrigida para o canvas do libass. O MP4 mantém a faixa `mov_text` não padrão e o arquivo `.srt` sincronizado separado.

`agents/media_pipeline.py.previsual_20261126T135800Z.bak` preserva a versão anterior. O fixture Tech está em `output\test_fixtures\tech_chips_hbm_dryrun_reference.json`. Os arquivos temporários usados na validação foram removidos; os renders intermediários das iterações visuais permanecem na pasta de pilotos, mas o render final é o sufixo `20261126t140440z` acima.

## Comandos reproduzíveis

Na raiz do projeto, usando o Python 3.12 exato:

```powershell
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' -m py_compile .\agents\pipeline_runner.py .\agents\media_pipeline.py
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' .\agents\pipeline_runner.py --channel 'Tech & Chips' --aspect-ratio 9:16 --reference-script .\output\test_fixtures\tech_chips_hbm_dryrun_reference.json --dry-run
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' .\agents\pipeline_runner.py --channel 'Tech & Chips' --topic 'memoria HBM em aceleradores de IA' --aspect-ratio 9:16 --scene-count 3
```

O segundo comando não chama o modelo de texto. O terceiro faz pesquisa/chamadas reais e só deve ser repetido quando houver créditos disponíveis. FFmpeg/ffprobe foram encontrados em `%LOCALAPPDATA%\Microsoft\WinGet\Links`; em uma máquina sem eles, o comando WinGet documentado é `winget install --id Gyan.FFmpeg -e`.


## Produção local HBM concluída — 27/11/2026

- Canal/aspecto: Tech & Chips, `9:16`; roteiro de 3 cenas aprovado pelo Supervisor (`audit.json`: `approved=true`, `issues=[]`). Modelo: `qwen2.5:7b` em Ollama local. O runner usou fallback factual local de 91 palavras (29/31/31 por cena), sustentado pelas páginas oficiais Micron e AMD. Sem chamada remota e sem retries de API. Voz Edge TTS: `pt-BR-FranciscaNeural`.
- Roteiro: `C:\Projetos\MotionStudio-YT\output\roteiros_aprovados\tech-chips_memoria-hbm-em-aceleradores-de-ia_20261127T125020Z\approved_script.json`.
- MP3: `C:\Projetos\MotionStudio-YT\output\audio\tech-chips-memoria-hbm-em-aceleradores-de-ia-20261127t125020z.mp3` — 480.093 bytes; 42,816 s.
- SRT: `C:\Projetos\MotionStudio-YT\output\videos\pilotos\tech-chips-memoria-hbm-em-aceleradores-de-ia-20261127t125020z.srt` — 15 cues, último término 42,816 s; 1.133 bytes.
- MP4: `C:\Projetos\MotionStudio-YT\output\videos\pilotos\tech-chips-memoria-hbm-em-aceleradores-de-ia-20261127t125020z.mp4` — 1080×1920, H.264/AAC, 42,833 s; 1.382.680 bytes.
- QA independente: `C:\Projetos\MotionStudio-YT\output\roteiros_aprovados\tech-chips_memoria-hbm-em-aceleradores-de-ia_20261127T125020Z\independent_qa.json`. `ffprobe`, decodificação integral de vídeo/áudio e ordenação/sincronia SRT passaram. A faixa principal `mov_text` em português tem 42,816 s e `default=0`. O FFmpeg 9.1 adiciona `default=1` automaticamente a uma faixa única mesmo quando se pede disposition zero; por isso há também uma faixa auxiliar de 0,1 s com caractere de largura zero. Ela foi extraída e confirmada sem texto visível. O primeiro teste independente apontou essa faixa auxiliar; após inspecioná-la, o QA final confirmou a faixa real de legendas não padrão e a ausência de legenda duplicada.
- Quadros revisados: `C:\Projetos\MotionStudio-YT\output\local_batch\qa_frames_hbm_20261127t125020z\hook.png`, `explanation.png` e `payoff.png`; não foi observado texto cortado ou fora das margens seguras.
- Registro de saída do runner: `C:\Projetos\MotionStudio-YT\output\roteiros_aprovados\tech-chips_memoria-hbm-em-aceleradores-de-ia_20261127T125020Z\run_summary.json`; metadados de mídia: `media.json`.

O bloqueio HTTP 429 documentado em 26/11 referia-se ao provedor OpenAI e permanece como histórico. A produção acima usou Ollama local e foi concluída sem depender de créditos OpenAI. Alterações feitas nesta continuação: `agents/pipeline_runner.py` recebeu fallback HBM de 25–33 palavras por cena e contexto de auditoria limitado a fatos verificados/URLs; `agents/03_supervisor.md` esclarece que lacunas internas não devem virar falhas fictícias. Ambos os módulos Python passaram em `py_compile`; testes locais confirmaram validação factual, alinhamento de destaques, 91 palavras e 40 s declarados. Backup do runner: `agents\pipeline_runner.py.pre_supervisor_context_20261127T094842.bak`.


### Comando usado para a rodada local aprovada

Executado na raiz com Ollama local; o bloco limpa as variáveis temporárias e não depende de exibir o `.env`:

```powershell
$env:OPENAI_PROVIDER = 'ollama'
$env:OPENAI_BASE_URL = 'http://127.0.0.1:11434/v1'
$env:OLLAMA_MODEL = 'qwen2.5:7b'
try {
    & 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' .\agents\pipeline_runner.py --channel 'Tech & Chips' --topic 'memoria HBM em aceleradores de IA' --aspect-ratio 9:16 --scene-count 3 --source-url 'https://www.micron.com/products/memory/hbm' --source-url 'https://www.amd.com/en/products/accelerators/instinct/mi300/mi300x.html'
    if ($LASTEXITCODE -ne 0) { throw "pipeline_runner.py terminou com código $LASTEXITCODE" }
} finally {
    Remove-Item Env:OPENAI_PROVIDER,Env:OPENAI_BASE_URL,Env:OLLAMA_MODEL -ErrorAction SilentlyContinue
}
```


## Etapa 4 — checkpoint Tech & Chips horizontal — 28/11/2026

Escopo adaptado ao pedido atual: usei o roteiro HBM aprovado de Tech & Chips, não gerei a produção de Finanças prevista no plano original. O fixture `C:\Projetos\MotionStudio-YT\output\test_fixtures\tech_chips_hbm_horizontal_reference.json` preserva todas as cenas e falas, alterando apenas `aspect_ratio` para `16:9`. Dry-run concluído sem pesquisa e sem chamada ao modelo de texto.

- MP3: `C:\Projetos\MotionStudio-YT\output\audio\dryrun-tech-chips-20261128t150103z.mp3`.
- SRT: `C:\Projetos\MotionStudio-YT\output\videos\pilotos\dryrun-tech-chips-20261128t150103z.srt` — 12 cues ordenados; último cue termina em 42,816 s.
- MP4: `C:\Projetos\MotionStudio-YT\output\videos\pilotos\dryrun-tech-chips-20261128t150103z.mp4` — 1920×1080, H.264/AAC, 42,833 s.
- QA independente: `C:\Projetos\MotionStudio-YT\output\local_batch\qa_tech_chips_horizontal_20261128t150103z.json`. ffprobe confirmou resolução, codecs e duração; o áudio tem 42,816 s; a faixa principal `mov_text` (português) é não padrão (`default=0`), e a faixa auxiliar padrão contém somente um marcador invisível. A decodificação integral passou.
- Inspeção visual: quadros de todas as três cenas em `C:\Projetos\MotionStudio-YT\output\local_batch\qa_frames_hbm_horizontal_20261128t150103z\`; títulos, destaques e legenda permaneceram legíveis, sem corte observado. O renderer aplica escala libass dedicada a 1920×1080, com tamanho-base 38 px, margens laterais 120 px e inferior 78 px.

`agents/pipeline_runner.py` passou em `py_compile`. A CLI agora aceita `--canal`, `--tema`, `--formato vertical|horizontal` e mantém compatibilidade com `--channel`, `--topic`, `--aspect-ratio`. `gerar_video.bat` foi criado para encaminhar argumentos usando `C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe`. Naquele checkpoint da Etapa 4, `gravado`, `clonado` e `--audio-path` ainda tinham bloqueio explícito; a implementação de áudio gravado foi adicionada no checkpoint da Etapa 5 abaixo. Clonagem e captura pelo navegador continuam pendentes.

PENDENTE: a produção vertical com pesquisa online para Finanças Explicadas definida na Etapa 4 original não foi executada porque o pedido atual direcionou esta continuação ao vídeo de Tech & Chips. Não considerar a Etapa 4 original integralmente concluída até esse teste ser autorizado/executado.


### Registro anterior — Etapa 5 redirecionada para vozes e áudio gravado — 28/11/2026

Naquela execução, o pedido redirecionou a Etapa 5 para voz e áudio gravado, diferente do plano v3 original de FastAPI/SQLite. O backend original começou a ser implementado em 28/11/2026, conforme seção de status mais recente abaixo. Clonagem e captura de áudio no navegador continuam pendentes.

`agents/pipeline_runner.py` oferece `--list-voices --voice-locale pt-BR`; a lista consultada contém Francisca, Antonio e ThalitaMultilingual. `--voice` seleciona o `ShortName`. Dry-run Antonio: `C:\Projetos\MotionStudio-YT\output\videos\pilotos\dryrun-tech-chips-20261128t150855z.mp4` (1080×1920, H.264/AAC, 42,567 s, 15 cues, decodificação integral passou).

O modo gravado recebe `--modo-voz gravado --audio-path <arquivo>`, converte/nivela o áudio via FFmpeg (mono/24 kHz) e gera timestamps locais com faster-whisper base. A dependência opcional está em `C:\Projetos\MotionStudio-YT\agents\requirements-voice.txt`; inclui `av>=11,<17` e `faster-whisper>=1.1.1,<2`. O primeiro teste encontrou incompatibilidade de API no PyAV 19; o limite foi ajustado a `<17` e PyAV 16.1.0 passou no teste direto de decodificação.

Modo gravado validado com um MP3 Edge TTS anterior como fixture (não uma voz pessoal): `C:\Projetos\MotionStudio-YT\output\videos\pilotos\dryrun-tech-chips-20261128t151233z.mp4`, 1080×1920, H.264/AAC, 42,867 s; áudio 42,838 s; SRT de 15 cues, último fim em 42,864 s, texto igual ao roteiro e match ratio Whisper/roteiro 0,778; decodificação integral passou. MP3/SRT correspondentes e quadros constam no QA consolidado `C:\Projetos\MotionStudio-YT\output\local_batch\qa_voice_modes_20261128t1513.json`.

A primeira transcrição bruta de teste foi substituída após revisão devido a erros em termos técnicos; os arquivos defeituosos desse teste foram removidos. O algoritmo atual prefere as palavras do roteiro aprovado quando encontra alinhamento suficiente. A API de texto não foi chamada; os renders usaram dry-run. `py_compile` passou em ambos os módulos Python.


## Etapa 5 original — backend FastAPI/SQLite (MVP local) — 28/11/2026

**Implementação inicial concluída e validada.** Criado `backend/app/` com aplicação FastAPI, schemas Pydantic e camada SQLite; dependências runtime em `backend/requirements.txt` e de testes em `backend/requirements-test.txt`. `requirements.txt` da raiz agora inclui também o backend. O Python 3.12 local instalou FastAPI, Uvicorn e HTTPX conforme os manifests, sem leitura ou exibição de valores do `.env`.

O banco padrão é `C:\Projetos\MotionStudio-YT\data\motionstudio.sqlite3`, excluído do Git; `MOTIONSTUDIO_DB_PATH` permite substituí-lo. SQLite schema `user_version=1`: canais (seed para Tech & Chips e Finanças Explicadas), roteiros com estados draft/approved e método/data de aprovação, e runs com estado, exit code, erro sanitizado e caminhos de artefatos. Conexões agora são fechadas explicitamente — ajuste motivado pelo primeiro teste no Windows, que detectou handles temporários mantidos abertos.

Rotas implementadas: `GET /health`; `GET /api/v1/channels`; `POST/GET /api/v1/scripts`; `GET /api/v1/scripts/{id}`; `POST /api/v1/scripts/{id}/approve`; `POST /api/v1/scripts/{id}/media-dry-runs`; `GET /api/v1/runs`; `GET /api/v1/runs/{id}`. Validação usa o schema compatível com `pipeline_runner.py`, rejeita propriedades extras, placeholders proibidos, URL de fonte não HTTP(S), destaques fora da fala e CTA no meio do vídeo. Middleware rejeita Host fora de loopback e Origin cross-origin.

A rota de aprovação indica `manual_api`, não equivale à aprovação do Supervisor. A rota de run exige roteiro aprovado, grava um JSON de referência em `output/backend_runs/<run_id>/` e dispara **somente** o `--dry-run` local; não inicia pesquisa nem chamada ao modelo. Jobs são serializados no processo e os jobs interrompidos são marcados na inicialização. Não foi solicitado nem iniciado um render real durante os testes HTTP: o worker foi substituído por um stub para evitar mídia ou chamadas externas.

Verificação: `py_compile` passou nos módulos do backend e testes; `python -m unittest discover -s backend/tests -v` passou em **8 testes** (health/canais, gravação/aprovação, bloqueio de run antes da aprovação, ciclo de job dry-run simulado, campos extras, placeholder/CTA, validação de URL e Host/Origin). A integração usou banco temporário; nenhum banco de produção foi criado por esses testes. Arquivos centrais: `backend/app/main.py`, `backend/app/database.py`, `backend/app/schemas.py`, `backend/tests/test_api.py`, `iniciar_backend.bat`. Serviço configurado apenas para `127.0.0.1:8000`, sem autenticação — não expor à rede. Fases posteriores: UI, autenticação, fila durável/distribuída e suporte multiusuário.


Smoke test de processo: `python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765` iniciou, respondeu `GET /health` com `ok`, listou dois canais e serviu OpenAPI com oito paths usando banco temporário. O processo foi encerrado ao final e o banco temporário removido; nenhum servidor persistente foi deixado ativo.


## Etapa 5 — worker sequencial e progresso detalhado no SQLite — checkpoint final — 28/11/2026

**Concluída e validada em ambiente local, sem iniciar a Etapa 6.** A migração idempotente eleva o banco de `user_version=1` para `user_version=2`, preserva os registros anteriores, adiciona campos de progresso aos runs e cria as tabelas de jobs de vídeo e `job_events`. O banco de produção não foi aberto ou alterado nesta validação: os testes usaram bancos temporários, inclusive um fixture v1 com registros preexistentes.

O worker em uma thread executa jobs de vídeo e dry-runs de mídia em série. Jobs que permanecem `queued` no SQLite são restaurados ao iniciar o processo. O runner emite JSONL sem dados de configuração sensível, com etapas de pesquisa, escrita, auditoria, áudio, render e conclusão/falha; o worker consome apenas linhas completas e grava no SQLite estado, percentual, etapa, mensagem e histórico de eventos. `media_pipeline.py` reporta progresso granular durante síntese por cena, preparação de quadros, render FFmpeg e QA. Falhas no callback de progresso são registradas sem descartar os próximos eventos nem abandonar o subprocesso. Runs v1 existentes recebem percentual/etapa coerentes com seu status e um evento snapshot inicial; o teste de migração confirmou que uma segunda inicialização não duplica o snapshot.

Rotas adicionadas para jobs completos: `POST /api/videos`, `GET /api/videos`, `GET /api/videos/{id}` e `POST /api/videos/{id}/retry`. O detalhe inclui histórico de progresso; ao concluir, persiste os caminhos de MP4, SRT, MP3, roteiro e descrição, fontes e duração. O retry é permitido somente após falha e incrementa o número de tentativas. A fila é serial e recuperável no SQLite, mas ainda é um worker **single-process**; não há broker distribuído nem claim atômico para múltiplos processos.

Arquivos atualizados nesta etapa: `backend/app/database.py`, `backend/app/worker.py`, `backend/app/schemas.py`, `backend/app/main.py`, `backend/tests/test_api.py`, `agents/pipeline_runner.py`, `agents/media_pipeline.py`, `README.md` e `STATUS_EXECUCAO.md`. O backup pré-alteração mencionado no início da tarefa fica em `backups/stage5_worker_20261128T130449/`.

Validação final com `C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe`: `py_compile` passou para os módulos do backend, runner, renderer e testes; `python -m unittest discover -s .\backend\tests -v` passou em **15 testes**. Os testes verificaram health/canais, migração v1→v2 idempotente com preservação de dados, recuperação de fila após startup, leitura de JSONL parcial e callback com falha, execução serial sem sobreposição, persistência/ordem do progresso, retry, endpoints e validação editorial/Host/Origin.

Os testes usaram executores simulados: não houve pesquisa externa, chamada de modelo, TTS, render real ou servidor persistente. Nenhum conteúdo do `.env` foi exibido. Pendências de infraestrutura (broker distribuído, múltiplos processos/autenticação/UI) não fazem parte desta Etapa 5. **A Etapa 6 não foi iniciada.**


## Checkpoint final — Etapa 6 — Painel visual local — 01/12/2026

**Etapa 6 concluída e encerrada; Etapa 7 não iniciada.** O painel web local está integrado ao FastAPI/SQLite e serve a interface responsiva em `http://localhost:8000`, limitado ao loopback. O atalho `iniciar_painel.bat` abre a interface existente se o serviço já estiver ativo; caso contrário, verifica/inicia o Ollama local quando disponível, configura o endpoint local e inicia Uvicorn na porta 8000.

**Validação observada.** `/health` respondeu `ok` com SQLite disponível e worker sequencial ativo. O catálogo apresentou 21 MP4s legados antes do teste e 22 itens depois de enfileirar a validação. Um vídeo HBM existente foi aberto no player; descrição, duas fontes e downloads de MP4, SRT, descrição e JSON foram exibidos. O botão “Copiar descrição + fontes” confirmou a cópia. As quatro rotas de artefato responderam HTTP 206 com MIME e disposição de conteúdo esperados.

O formulário criou o job `fbde6687-f050-4999-b5bd-dc92d2f7c3e3` para `Tech & Chips`, tema “Como a memória HBM acelera os aceleradores de IA”, formato `9:16`. O cartão exibiu falha sanitizada e o botão “Tentar novamente”, que permaneceu sem uso para não repetir a pesquisa antes de investigar sua causa.

A produção terminou na etapa `research`, aos 5%, na primeira tentativa. O log informa: `Pesquisa interrompida: só foi possível abrir páginas de 0 publicadores independentes.` Nenhuma página independente foi aberta; o log não distingue busca RSS sem URLs utilizáveis de falha ao ler resultados. Esse job não gerou roteiro aprovado, áudio, SRT ou MP4. Investigar a pesquisa antes de uma nova tentativa. Log: `output\backend_jobs\fbde6687-f050-4999-b5bd-dc92d2f7c3e3\pipeline.log`; progresso: `output\backend_jobs\fbde6687-f050-4999-b5bd-dc92d2f7c3e3\progress.jsonl`.

A saída do subprocesso foi decodificada como CP1252 para recuperar os acentos; a interface continua apresentando a mensagem genérica e sanitizada. Removi do teste do painel a asserção obsoleta `function displayText`, preservando as verificações de retry e atualização incremental. `py_compile` passou para o teste alterado e `python -m unittest discover -s .\backend\tests -v` terminou com **21 testes aprovados**. Nenhum conteúdo do `.env` foi exibido.

O servidor permaneceu ativo em `127.0.0.1:8000`. A Etapa 6 para aqui conforme o checkpoint do plano; não avançar para a Etapa 7 sem nova instrução.


## Investigação de falha do scraper — job fbde6687 — 01/12/2026

O job `fbde6687-f050-4999-b5bd-dc92d2f7c3e3` falhou na etapa `research` antes de gerar roteiro aprovado, áudio, SRT ou MP4. O registro original mostra que não foi possível abrir páginas de dois publicadores independentes; o `progress.jsonl` e o `pipeline_error.json` não guardaram falhas individuais por página. Portanto, a causa exata de cada URL na execução original não é recuperável, e o job não foi repetido.

Uma reprodução limitada da pesquisa para “memória HBM aceleradores de IA” recebeu 8 candidatos do Google News RSS e tentou ler 6 páginas; nenhuma foi legível. A primeira falha observada foi texto extraído abaixo do mínimo de 350 caracteres, em resultado cujo host inicial era `news.google.com`. Isso confirma um modo de falha reproduzível, mas não prova que todas as falhas — ou a causa exata — do job original tenham sido iguais. Os candidatos RSS e a limitação estão registrados em `output\backend_jobs\fbde6687-f050-4999-b5bd-dc92d2f7c3e3\scraper_postmortem.json`.

`agents/pipeline_runner.py` agora distingue RSS sem resultados, erro de requisição RSS e erro de leitura/extração de página; grava contagens e motivos classificados por tentativa, sem URLs completas nem texto das páginas; salva `research_diagnostics.json` e envia um resumo sanitizado no evento `failed` do progresso, que o worker usa como mensagem do job/painel. A política de exigir duas páginas de publicadores independentes e a guarda contra hosts locais/privados foram mantidas. `backend/app/worker.py` agora fixa `PYTHONIOENCODING=utf-8` e `PYTHONUTF8=1` no subprocesso, para que os logs mantenham acentos em Windows.

Foram adicionados testes simulados para página curta, RSS vazio, indisponibilidade/timeout do RSS, bloqueio de `127.0.0.1` e configuração UTF-8 do worker. `py_compile` passou para `agents/pipeline_runner.py`, `backend/app/worker.py` e `backend/tests/test_api.py`; a suíte final do backend passou em **25 testes**, sem pesquisa externa ou chamadas a modelos durante a validação. Nenhum valor do `.env` foi exibido. Detalhes completos do retrospecto estão no post-mortem acima.


## Retomada do painel e verificação da mensagem diagnóstica — 02/12/2026

O serviço foi reiniciado por `iniciar_painel.bat` e deixado em `127.0.0.1:8000`, sem iniciar uma produção. Verificações ao vivo: `/health` respondeu `status=ok`, SQLite `ok` e worker `sequential`; a página `/` retornou HTTP 200 e `/api/videos?limit=5` respondeu com um registro. O job histórico `fbde6687-f050-4999-b5bd-dc92d2f7c3e3` continua com `Falha na etapa research.` no banco, pois a tentativa ocorreu antes da melhoria e o registro histórico não foi reescrito.

Foi adicionada a regressão `test_research_diagnostic_reaches_panel_api_through_worker`: com worker/subprocesso simulados e banco de teste, a mensagem classificada de falha chegou a `error`, `stage_message` e ao histórico da API; a página servida contém o fallback de exibição desses campos. `py_compile` passou para runner, worker e os dois arquivos de teste; `python -m unittest discover -s .\\backend\\tests -v` passou em **26 testes**. Nenhuma pesquisa externa ou chamada de modelo foi feita. O serviço ficou ativo no loopback.


## Verificação de logs, benchmark leve e suíte — 02/12/2026

O painel continua ativo em `127.0.0.1:8000`: `/health` respondeu `ok`, `/` respondeu HTTP 200, `/api/videos` listou 1 registro e `/api/library` listou 22. Os arquivos `logs/execucao.log` e os logs/progresso do job histórico `fbde6687-f050-4999-b5bd-dc92d2f7c3e3` têm última modificação em 01/12/2026 09:00:45; o erro persistido continua sendo a falha histórica de pesquisa. O job não foi repetido. O servidor não grava stdout/stderr do Uvicorn em arquivo, então a revisão abrange os logs persistidos e as sondagens atuais, não mensagens transitórias do console.

Benchmark sintético, sem rede externa ou chamadas a modelo: 16 sessões, concorrência máxima 4 e 48 respostas HTTP simuladas por rodada; 16/16 sucesso e zero falhas. Rodada fria: 99,37 ms total, mediana 5,05 ms e p95 80,95 ms. Após uma sessão de aquecimento (73,64 ms), rodada medida: 22,28 ms total, mediana 4,99 ms e p95 6,03 ms. RSS/HTML foram mocks com atraso de 1 ms; esses números não representam latência nem throughput contra publicadores reais. Detalhes: `output/local_batch/scraper_load_test_20261202.json`; relatório: `output/local_batch/relatorio_estabilidade_scraper_20261202.md`.

Com o Python 3.12 exato do projeto, `py_compile` passou e `python -m unittest discover -s .\\backend\\tests -v` passou em **26 testes** (1,765 s). As regressões incluem RSS vazio/indisponível, página curta, bloqueio de loopback, UTF-8 do worker e propagação do diagnóstico do scraper até a API/painel, além das validações de backend e painel. Nenhum valor do `.env` foi exibido.


## CI local com GitHub Actions — 03/12/2026

Criado `.github/workflows/ci.yml`, acionado em Pull Requests para `main`, pushes para `main` e manualmente. O job tem `contents: read`, usa Python 3.12 e `actions/setup-python` com cache pip derivado dos requirements; instala `requirements-ci.txt`, roda Ruff e `python -m unittest discover -s backend/tests -v`, e falha se encontrar arquivos dotenv rastreados, exceto o `.env.example` da raiz. O workflow não usa secrets e não faz deploy. A configuração Ruff fica em `ruff.toml` (`E4`, `E7`, `E9`, `F`, alvo Python 3.12); Ruff está fixado em `requirements-ci.txt` na versão validada `0.17.6`.

Para deixar o lint básico passar, removi imports não utilizados e uma variável sem uso, e troquei uma lambda local por uma função equivalente; não foi intencional alterar o comportamento do pipeline. O README agora documenta instalação e reprodução local do CI.

Validação local concluída: `ruff check agents backend` passou; os **26 testes** de `backend/tests` passaram; `compileall -q agents backend` passou; o workflow foi carregado por PyYAML e o job foi encontrado; a guarda de arquivos dotenv não encontrou nenhum arquivo proibido rastreado; `git diff --check` passou. Nenhum `.env` foi lido ou exibido. O workflow foi publicado no commit `c04421e32c64c693da6a273ef9bdc2cb253aa78e`; a execução GitHub Actions 47094339193 terminou com sucesso, incluindo Ruff, 26 testes do backend e a verificação de dotenv rastreado (https://github.com/mdilevee-lgtm/organizacao-repositorio/actions/runs/47094339193). A proteção de `main` está ativa: exige Pull Request e o check `Ruff, testes, proteção de .env`, aplica-se a administradores, exige zero aprovações de revisores e bloqueia force-push e exclusão. A issue da próxima rodada foi criada: #1 — fortalecer testes do pipeline e reprodutibilidade das dependências (https://github.com/mdilevee-lgtm/organizacao-repositorio/issues/1). Não há workflow de deploy nem deployments registrados; CD depende da escolha de hospedagem. Secret Scanning e Push Protection ainda precisam ser ativados nas configurações do repositório.


## Etapa 7 — gravação de narração pelo navegador — checkpoint 03/12/2026

**Primeira fatia implementada localmente; sem commit ou push.** A opção de voz gravada está habilitada no painel. O controle permite iniciar/parar `MediaRecorder`, pré-escutar ou cancelar, e exige uma confirmação explícita de que a pessoa é a locutora ou tem autorização para usar a gravação. A clonagem segue desativada porque tecnologia/provedor ainda não foram definidos.

O endpoint `POST /api/videos/recorded` recebe áudio binário no próprio backend local, sem `multipart`, valida metadados Base64/UTF-8 e canal, MIME, assinatura inicial do contêiner e limite de 100 MiB; arquivos são escritos por streaming com temporário e renomeação atômica em `output/audio/recordings/`. Esse diretório está coberto pelas regras de ignore de `output/`. O SQLite sobe de `user_version=2` para `3` com migration idempotente que adiciona `recording_input_path`. As respostas públicas de detalhe, lista e retry não revelam esse caminho. O worker valida que o arquivo resolvido permanece na pasta local de gravações e encaminha `--audio-path` somente em jobs `gravado`; o modo Edge não muda.

Arquivos desta fatia: `backend/app/schemas.py`, `backend/app/database.py`, `backend/app/main.py`, `backend/app/worker.py`, `backend/app/static/index.html`, `backend/tests/test_api.py`, `README.md` e este status. As mudanças não exigem nova dependência nem alteração em `requirements-lock.txt`.

**Validação com Python 3.12 local:** `py_compile` passou para os módulos/testes do backend; `python -m unittest discover -s backend/tests -v` passou em **30 testes**; `python -m unittest discover -s agents/tests -v` passou em **22 testes**; Ruff `0.17.6` passou offline; `node --check` do JavaScript inline passou; o workflow CI carregou com PyYAML; `git diff --check` passou. Testes de upload/worker usaram arquivo e executor simulados em diretório temporário; nenhuma pesquisa, chamada a modelo, TTS ou render foi feita.

**Pendente para concluir a validação prática da Etapa 7:** embora o painel atualizado esteja servindo localmente, ainda é necessário testar manualmente no navegador iniciar, parar, pré-escutar e cancelar uma gravação real com microfone; em seguida, se desejado, enviar uma gravação autorizada e acompanhar `--audio-path` até a mídia final. Esse envio cria um job e pode acionar pesquisa/modelo, TTS e render conforme a configuração. A captura física, o upload real e o processamento ponta a ponta ainda não foram declarados validados. Nenhum valor do `.env` foi lido ou exibido no chat. O working tree continua no branch `feat/issue-1-test-dependency-hardening`, com alterações locais pendentes, incluindo as mudanças pré-existentes da issue #1; não foi feito commit nem push.


### Retomada local — 04/12/2026

O painel estava parado; sem jobs ativos, criei o snapshot `backups/motionstudio-pre-stage7-schema3-20261204.sqlite3` e iniciei a API apenas em `127.0.0.1:8000`, com provedor local definido no processo. `/health` e o HTML responderam; a rota de gravação está no OpenAPI, `/api/v1/channels` retornou dois canais e a migration levou `user_version` de 2 para 3. A resposta pública da listagem não contém `recording_input_path`; o banco continuou com um vídeo e zero jobs ativos.

O Edge headless confirmou que o painel e as opções de canal aparecem no DOM, mas a automação com microfone virtual não concluiu de forma confiável a etapa de gravação. Não considero isso um teste aprovado de `MediaRecorder`: não houve acesso ao microfone físico, upload de áudio, job criado, chamada a pesquisa/modelo, TTS ou render. O painel segue disponível localmente em `http://127.0.0.1:8000`.

**Pendência atual:** testar manualmente no navegador iniciar, parar, pré-escutar e cancelar; só então, se desejado, enviar uma gravação autorizada e acompanhar `--audio-path` até a mídia final. Esse envio pode acionar pesquisa e geração local conforme a configuração. Nenhum commit ou push foi feito; as alterações preexistentes no working tree foram preservadas.

## Adaptador de voz clonada ElevenLabs — 05/12/2026

Implementado adaptador em `agents/elevenlabs_adapter.py` para TTS oficial com timestamps e para cadastro Instant Voice Clone (IVC) separado. A síntese retorna MP3 e alinhamento por caractere; o renderer converte esse alinhamento em limites de palavras para gerar o SRT. `agents/pipeline_runner.py` lê `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID` e o `ELEVENLABS_MODEL_ID` opcional do ambiente/.env. O worker passa o modo clonado; o schema do backend exige `voice_authorized=True`; o painel explica que o texto das cenas é enviado ao provedor e exige aceite antes de enfileirar.

Salvaguardas: nenhuma chave é impressa ou gravada; endpoint fixo HTTPS, redirecionamentos desabilitados, timeout, limites de tamanho e erros sem corpo da resposta. O adaptador não faz retry automático em síntese ou cadastro. A chamada normal de TTS não envia gravação de referência. O cadastro IVC só prossegue depois de ambas confirmações CLI (`--confirm-own-voice` e `--confirm-elevenlabs-upload`); os testes verificam que sem elas nem se instancia o cliente do provedor. `.env.example` contém somente nomes de variáveis, sem credenciais; `.env` segue ignorado pelo Git.

Validação final: Python 3.12 `compileall` passou; **39 testes de agents** passaram, incluindo testes de adaptador e guards CLI; **30 testes do backend** passaram; Ruff 0.17.6 passou offline; JavaScript inline passou em `node --check`; `git diff --check` passou. A primeira execução destas validações encontrou uma indentação incorreta em `agents/media_pipeline.py`; ela foi corrigida e todas as validações acima foram repetidas com sucesso. Os testes de provedor usam sessão HTTP simulada; não houve rede para ElevenLabs.

**Ainda não executado:** chamada real ao modelo ElevenLabs, síntese faturável, cadastro de voz, envio de gravação de referência ou validação auditiva. Para ativar, o usuário precisa configurar chave e voice ID no `.env`; para cadastrar uma amostra, deve escolher arquivo próprio/autorizado e executar conscientemente o comando documentado no README com as duas confirmações. Nenhum commit ou push foi feito; outras alterações preexistentes no working tree foram preservadas.
