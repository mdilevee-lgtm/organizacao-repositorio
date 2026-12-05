# MotionStudio-YT — pipeline local de vídeo

## Fluxo completo

`agents/pipeline_runner.py` encadeia Pesquisador → Roteirista → Supervisor. Só depois da aprovação do roteiro, chama `agents/media_pipeline.py` para gerar narração PT-BR por Edge TTS, SRT baseado nos word boundaries e na duração real, quadros gráficos por cena e MP4. As dimensões são 1080×1920 para `9:16` e 1920×1080 para `16:9`. O SRT permanece como arquivo separado e também como faixa `mov_text` no MP4.

O visual mantém a estética modular de recorte/papel, com fundo escuro, formas guiadas por `analogy_visual`, contraste alto e paleta por canal. No formato vertical, a tipografia e os cartões ficam dentro de margens laterais seguras de 96 px; títulos reduzem de tamanho quando necessário, destaques têm cor de acento e cada cena mostra o avanço do vídeo. O FFmpeg também queima legendas em PT-BR com Segoe UI em negrito, contorno e fundo escuro semitransparente, com tamanho e posição convertidos para a resolução final. A faixa `mov_text` permanece opcional e desativada por padrão para não duplicar as legendas queimadas.

A fala é sintetizada por cena; o FFmpeg acrescenta silêncio apenas quando necessário para respeitar `duration_sec` como piso. O QA do renderer confere faixas de vídeo/áudio/legenda, resolução, duração e decodificação integral.

## `.env` e modelo

O runner carrega automaticamente as linhas `KEY=VALUE` de `C:\Projetos\MotionStudio-YT\.env` por parser nativo, sem imprimir valores nem substituir variáveis já presentes no processo. `.env` está protegido pelo `.gitignore`. Edge TTS não requer chave própria, mas precisa de conexão para sintetizar a voz. A pesquisa e as chamadas reais ao modelo precisam de rede e configuração OpenAI-compatível.

## Preparação e execução

Python usado neste PC:

`C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe`

`rodar_pipeline.bat` instala/atualiza as dependências da raiz, valida a sintaxe dos dois módulos e oferece produção completa ou dry-run audiovisual.

Comandos PowerShell, executados na raiz do projeto:

```powershell
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' -m pip install --upgrade -r .\requirements.txt
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' -m py_compile .\agents\pipeline_runner.py .\agents\media_pipeline.py
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' .\agents\pipeline_runner.py --channel 'Finanças Explicadas' --dry-run
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' .\agents\pipeline_runner.py --channel 'Tech & Chips' --aspect-ratio 9:16 --reference-script .\output\test_fixtures\tech_chips_hbm_dryrun_reference.json --dry-run
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' .\agents\pipeline_runner.py --channel 'Tech & Chips' --topic 'memoria HBM em aceleradores de IA' --aspect-ratio 9:16 --scene-count 3
```

O `--dry-run` não chama pesquisa nem o modelo de texto. Para Tech & Chips, use explicitamente `output\test_fixtures\tech_chips_hbm_dryrun_reference.json`; a referência padrão continua sendo o roteiro Financeiro aprovado `output\roteiros_aprovados\financas_exp_nuvem_aprovado_20261124T234338Z\approved_script.json`. Os dry-runs ainda usam Edge TTS, FFmpeg e ffprobe. A voz padrão é `pt-BR-FranciscaNeural`, personalizável por `--voice` ou `EDGE_TTS_VOICE`.

## CI com GitHub Actions

O workflow `.github/workflows/ci.yml` roda em Pull Requests para `main`, pushes para `main` e também pode ser acionado manualmente. O check Ubuntu mantém o nome obrigatório `Ruff, testes, proteção de .env`; um job adicional executa Ruff e as suítes do backend e dos agentes em Windows com Python 3.12. Ambos instalam `requirements-lock.txt` com verificação de hashes e usam cache pip baseado em todos os manifests. O lock é compilado de `requirements-ci.txt` (que agrega as dependências padrão, de backend/teste e Ruff); `agents/requirements-voice.txt` é opcional e não integra o lock padrão nem o CI. Não há secrets nem deploy.

Para repetir localmente o Ruff e os testes, na raiz do projeto:

```powershell
& 'C:\Users\USUARIO\.local\bin\uv.exe' pip compile .\requirements-ci.txt --python-version 3.12 --universal --generate-hashes --output-file .\requirements-lock.txt
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' -m pip install --require-hashes -r .\requirements-lock.txt
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' -m ruff check agents backend
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' -m unittest discover -s backend\tests -v
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' -m unittest discover -s agents\tests -v
```

Para importar áudio gravado com faster-whisper, instale a dependência opcional separadamente após o ambiente padrão: `python -m pip install -r .\agents\requirements-voice.txt`. Ela não é necessária para Edge TTS, os testes de CI ou os dry-runs padrão.

No GitHub, `main` já exige Pull Request e o check `Ruff, testes, proteção de .env`. A regra se aplica também a administradores, não exige aprovação de revisor e bloqueia force-push e exclusão da branch. A execução do CI para o commit `c04421e32c64c693da6a273ef9bdc2cb253aa78e` terminou com sucesso: [ver execução](https://github.com/mdilevee-lgtm/organizacao-repositorio/actions/runs/47094339193).

A issue [#1 — fortalecer testes do pipeline e reprodutibilidade das dependências](https://github.com/mdilevee-lgtm/organizacao-repositorio/issues/1) registra a próxima rodada. Não há workflow de deploy nem deployments registrados; CD fica pendente até a escolha do provedor de hospedagem. Secret Scanning e Push Protection também seguem pendentes de ativação nas configurações do repositório.

## FFmpeg no Windows

O renderer encontrou FFmpeg e ffprobe em `%LOCALAPPDATA%\Microsoft\WinGet\Links`. Se precisar instalar o pacote em outro computador Windows:

```powershell
winget install --id Gyan.FFmpeg -e
```

Depois, reabra o terminal e confirme `ffmpeg -version` e `ffprobe -version`.

## Validação confirmada em 26/11/2026

A sintaxe de `agents/pipeline_runner.py` e `agents/media_pipeline.py` passou em `py_compile` com o executável Python 3.12 exato, exit code 0. Um teste isolado com endpoint simulado confirmou uma tentativa para HTTP 429 (não retentável) e que uma falha HTTP 503 é classificada como temporária; esse teste não chamou a API externa.

### Financeiro — vídeo anterior

O MP4 Financeiro existente passou novamente em ffprobe e decodificação integral: 40,667 s, 1080×1920, H.264, AAC e legenda `mov_text`. A validação independente confirmou 18 cues SRT ordenados até 40,656 s.

- MP3: [narração Financeiro](/C:/Projetos/MotionStudio-YT/output/audio/dryrun-finanas-explicadas-20261125t170607z.mp3) — 455.637 bytes.
- SRT: [legenda Financeiro](/C:/Projetos/MotionStudio-YT/output/videos/pilotos/dryrun-finanas-explicadas-20261125t170607z.srt) — 1.334 bytes.
- MP4: [vídeo Financeiro](/C:/Projetos/MotionStudio-YT/output/videos/pilotos/dryrun-finanas-explicadas-20261125t170607z.mp4) — 40,667 s.

### Tech & Chips — piloto final do dry-run

A referência técnica foi corrigida para que cada `caption_highlights` corresponda literalmente à fala. O dry-run final terminou com exit code 0, sem busca nem chamada ao modelo de texto. ffprobe e decodificação integral confirmaram 30,833 s, 1080×1920, H.264, AAC e `mov_text`; o SRT tem 13 cues ordenados até 30,816 s. Um frame foi revisado visualmente para conferir a hierarquia, as margens e o posicionamento das legendas.

- MP3: [narração Tech & Chips](/C:/Projetos/MotionStudio-YT/output/audio/dryrun-tech-chips-20261126t140440z.mp3) — 346.101 bytes.
- SRT: [legenda Tech & Chips](/C:/Projetos/MotionStudio-YT/output/videos/pilotos/dryrun-tech-chips-20261126t140440z.srt) — 961 bytes.
- MP4: [vídeo Tech & Chips atualizado](/C:/Projetos/MotionStudio-YT/output/videos/pilotos/dryrun-tech-chips-20261126t140440z.mp4) — 30,833 s.

### Rodada real do modelo

Foi executada exatamente uma rodada real para Tech & Chips, aspecto `9:16`, tema `memoria HBM em aceleradores de IA`, com o modelo `gpt-4o-mini` carregado da configuração do projeto. A API recusou a primeira chamada do Pesquisador com a mensagem exata:

> `RateLimitError: Error code: 429 - You have no credits remaining. Add credits to continue using the API at https://platform.openai.com/settings/organization/billing/.`

O runner parou após uma tentativa; não houve retry de 429. Por isso, essa execução de 26/11 não aprovou roteiro nem gerou áudio/vídeo. O erro está registrado em `logs\execucao.log` e em `output\roteiros_aprovados\tech-chips_memoria-hbm-em-aceleradores-de-ia_20261126T135759Z\pipeline_error.json`; o log específico está em `model_retry_log.jsonl` na mesma pasta. A produção completa via Ollama local em 27/11 foi concluída com sucesso; veja a seção seguinte.

## Estrutura de saída

Roteiros e registros de execução: `output\roteiros_aprovados\<execução>\`; áudio: `output\audio\`; vídeos e SRTs: `output\videos\pilotos\`; log consolidado: `logs\execucao.log`. O backup do renderer anterior à mudança visual está em `agents\media_pipeline.py.previsual_20261126T135800Z.bak`. Nenhum valor do `.env` foi exibido ou gravado na documentação.


## Produção local HBM — 27/11/2026

A execução real de `Tech & Chips` foi concluída usando `qwen2.5:7b` via Ollama local, com páginas oficiais da Micron e AMD abertas. Como o primeiro rascunho excedeu o limite, o runner usou uma condensação factual local (91 palavras; 29/31/31 por cena), validada e aprovada pelo Supervisor antes de iniciar Edge TTS e FFmpeg. Não houve chamada ao modelo remoto nem retry de API. Voz: `pt-BR-FranciscaNeural`.

- Roteiro aprovado: `output\roteiros_aprovados\tech-chips_memoria-hbm-em-aceleradores-de-ia_20261127T125020Z\approved_script.json`.
- Áudio: `output\audio\tech-chips-memoria-hbm-em-aceleradores-de-ia-20261127t125020z.mp3` — 480.093 bytes.
- Legenda: `output\videos\pilotos\tech-chips-memoria-hbm-em-aceleradores-de-ia-20261127t125020z.srt` — 15 cues, último término em 42,816 s; 1.133 bytes.
- Vídeo: `output\videos\pilotos\tech-chips-memoria-hbm-em-aceleradores-de-ia-20261127t125020z.mp4` — 1080×1920, H.264/AAC, 42,833 s; 1.382.680 bytes.
- QA independente: `output\roteiros_aprovados\tech-chips_memoria-hbm-em-aceleradores-de-ia_20261127T125020Z\independent_qa.json`.

`ffprobe` confirmou resolução, codecs e duração; a decodificação integral de vídeo/áudio e a ordem/sincronia dos 15 cues passaram. A faixa principal de legenda `mov_text` em português dura 42,816 s e está marcada como não padrão. O FFmpeg 9.1 auto-marca como padrão uma única faixa de legenda; por isso o renderer inclui uma segunda faixa auxiliar de 0,1 s com caractere de largura zero. Ela foi extraída e verificada como sem texto visível; não duplica a legenda queimada. Três quadros (gancho, explicação e payoff) foram inspecionados: títulos e legendas permanecem dentro das margens seguras, sem corte observado. As prévias estão em `output\local_batch\qa_frames_hbm_20261127t125020z\`.


### Reproduzir a produção local Ollama

Na raiz do projeto, este bloco usa o endpoint local `127.0.0.1:11434` e remove as variáveis temporárias ao terminar; não imprime nem lê valores do `.env`:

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


## Etapa 4 — Tech & Chips horizontal — 28/11/2026

Por solicitação específica para o vídeo de Tech & Chips, adaptei a validação horizontal do plano ao roteiro HBM aprovado. O fixture `output\test_fixtures\tech_chips_hbm_horizontal_reference.json` preserva o conteúdo do roteiro aprovado e altera somente `aspect_ratio` para `16:9`; a execução foi dry-run, sem busca e sem chamada ao modelo de texto.

O render terminou com sucesso e passou em QA independente: `1920x1080`, H.264/AAC, 42,833 s de vídeo e 42,816 s de áudio; 12 cues SRT ordenados, com último fim em 42,816 s. A faixa principal `mov_text` em português está `default=0`; a faixa auxiliar padrão contém somente o marcador invisível usado para evitar duplicação. A decodificação integral passou. Quadros representativos das três cenas foram inspecionados e não mostraram corte; a tipografia/legenda está legível na tela horizontal.

MP3: `output\audio\dryrun-tech-chips-20261128t150103z.mp3`. SRT: `output\videos\pilotos\dryrun-tech-chips-20261128t150103z.srt`. MP4: `output\videos\pilotos\dryrun-tech-chips-20261128t150103z.mp4`. QA: `output\local_batch\qa_tech_chips_horizontal_20261128t150103z.json`. Quadros: `output\local_batch\qa_frames_hbm_horizontal_20261128t150103z\`.

O runner aceita `--canal`, `--tema` e `--formato vertical|horizontal`, mantendo também os argumentos em inglês `--channel`, `--topic` e `--aspect-ratio`. `gerar_video.bat` encaminha os argumentos ao Python 3.12 configurado. Exemplo PowerShell:

```powershell
.\gerar_video.bat --canal 'Tech & Chips' --tema 'Como a memória HBM acelera a Inteligência Artificial' --formato horizontal --modo-voz edge --reference-script .\output\test_fixtures\tech_chips_hbm_horizontal_reference.json --dry-run
```

No checkpoint original da Etapa 4, `gravado`, `clonado` e `--audio-path` ainda estavam reservados; o modo gravado foi implementado no checkpoint da Etapa 5 abaixo. Clonagem e gravação pelo navegador continuam fora do escopo. O teste de produção vertical de Finanças Explicadas previsto na Etapa 4 original permanece pendente.


### Registro anterior — vozes Edge e áudio gravado por arquivo — 28/11/2026

Na execução anterior, o pedido redirecionou a Etapa 5 para integração de vozes e modo de áudio gravado; esse registro é histórico. O backend FastAPI/SQLite da Etapa 5 original está sendo iniciado na seção mais recente abaixo. Clonagem de voz e gravação direta pelo navegador continuam fora do escopo.

A CLI agora lista as vozes do Edge TTS com `--list-voices --voice-locale pt-BR` e permite selecionar qualquer `ShortName` usando `--voice`. A lista consultada nesta sessão retornou `pt-BR-FranciscaNeural`, `pt-BR-AntonioNeural` e `pt-BR-ThalitaMultilingualNeural`. O dry-run com `pt-BR-AntonioNeural` foi concluído e validado: 1080×1920, H.264/AAC, 42,567 s, 15 cues sincronizados e decodificação integral aprovada. Arquivos: MP3 `output\audio\dryrun-tech-chips-20261128t150855z.mp3`, SRT `output\videos\pilotos\dryrun-tech-chips-20261128t150855z.srt` e MP4 `output\videos\pilotos\dryrun-tech-chips-20261128t150855z.mp4`.

O modo `--modo-voz gravado --audio-path <arquivo>` normaliza arquivo decodificável pelo FFmpeg para mono/24 kHz com loudness normalizado e usa faster-whisper em CPU para timestamps por palavra. Quando o texto reconhecido se alinha suficientemente ao roteiro aprovado, os timestamps são associados às palavras exatas do roteiro; se a correspondência for baixa, é mantida a transcrição reconhecida em vez de forçar texto divergente. Instalação opcional (modelo Whisper base é baixado no primeiro uso):

```powershell
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' -m pip install -r .\agents\requirements-voice.txt
.\gerar_video.bat --canal 'Tech & Chips' --formato vertical --modo-voz gravado --audio-path .\output\audio\tech-chips-como-a-memria-hbm-acelera-a-inteligncia-artifici-2026.mp3 --whisper-model base --reference-script .\output\roteiros_aprovados\tech-chips_como-a-memria-hbm-acelera-a-inteligncia-artifici_20261128T143836Z\approved_script.json --dry-run
```

`agents/requirements-voice.txt` mantém faster-whisper fora da instalação padrão e limita PyAV a `<17`, faixa testada para evitar a quebra de `av.open(..., metadata_errors=...)` observada com PyAV 19. O modo gravado foi testado com o MP3 Edge TTS anterior como fixture técnico (não é gravação pessoal). O QA final confirma H.264/AAC, 1080×1920, 42,867 s, áudio de 42,838 s, 15 cues até 42,864 s, SRT igual ao roteiro aprovado, decodificação integral e match Whisper/roteiro de 0,778. Arquivos: MP3 `output\audio\dryrun-tech-chips-20261128t151233z.mp3`, SRT `output\videos\pilotos\dryrun-tech-chips-20261128t151233z.srt`, MP4 `output\videos\pilotos\dryrun-tech-chips-20261128t151233z.mp4`; QA consolidado `output\local_batch\qa_voice_modes_20261128t1513.json`.

Quadros de inspeção estão em `output\local_batch\qa_edge-antonio_20261128t1513.png` e `output\local_batch\qa_gravado-whisper-base-alinhado_20261128t1513.png`. Não foi fornecido nem processado áudio pessoal. `py_compile` passou para `pipeline_runner.py` e `media_pipeline.py`.


## Etapa 5 — backend FastAPI/SQLite (MVP local) — 28/11/2026

A estrutura do backend está em `backend/`. O serviço local usa FastAPI/Uvicorn e SQLite da biblioteca padrão; o banco padrão fica em `data/motionstudio.sqlite3` (ignorado pelo Git). O schema atual é `user_version=3`: canais seed, roteiros, dry-runs, jobs de vídeo, estado/progresso atual, histórico de eventos e caminho privado da gravação de entrada. As migrações v1→v2 e v2→v3 são idempotentes e preservam os registros existentes. `MOTIONSTUDIO_DB_PATH` permite apontar para outro caminho de banco, sem carregar nem exibir `.env`.

Instalação, testes e inicialização com Python 3.12:

```powershell
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' -m pip install -r .\requirements.txt
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' -m pip install -r .\backend\requirements-test.txt
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' -m unittest discover -s .\backend\tests -v
.\iniciar_backend.bat
```

Com o serviço ativo, documentação interativa: `http://127.0.0.1:8000/docs`; health: `http://127.0.0.1:8000/health`. Rotas principais: `GET /api/v1/channels`; `POST/GET /api/v1/scripts`; `GET /api/v1/scripts/{id}`; `POST /api/v1/scripts/{id}/approve`; `POST /api/v1/scripts/{id}/media-dry-runs`; `GET /api/v1/runs` e `GET /api/v1/runs/{id}`; `POST/GET /api/videos`; `POST /api/videos/recorded` (upload local binário); `GET /api/videos/{id}`; `POST /api/videos/{id}/retry`. Os dois canais do dossiê são cadastrados automaticamente.

`POST /api/v1/scripts` aceita o mesmo JSON público do runner. A API bloqueia campos extras, URLs que não sejam HTTP(S), placeholders em fala/tela, destaques que não apareçam na narração e CTAs antes da cena final. A rota `/approve` é **aprovação manual pela API** (`approval_method=manual_api`); ela não substitui nem afirma que o Supervisor de IA aprovou o roteiro. Após essa aprovação explícita, `/media-dry-runs` cria um job registrado no SQLite e executa apenas o renderer com `--dry-run`; não faz pesquisa nem chama modelo de texto. MP3/SRT/MP4 são produzidos nas pastas padrão do pipeline, e os caminhos são consultáveis no recurso `/api/v1/runs/{id}`.

O atalho `iniciar_backend.bat` vincula o Uvicorn somente a `127.0.0.1:8000`. A API rejeita hosts que não sejam loopback e Origins HTTP que não correspondam ao host da requisição. Ainda não há autenticação; não exponha à LAN ou à internet. Um único worker em thread processa serialmente jobs de vídeo e dry-runs; a fila é persistida no SQLite e jobs enfileirados voltam a ser lidos na inicialização. Execuções ativas interrompidas no encerramento/reinício são marcadas como falhas para permitir retry explícito. Isso é um backend local, não uma implantação SaaS multiusuário; fila externa/distribuída, autenticação e interface web não fazem parte desta etapa.


Smoke test adicional: iniciei Uvicorn temporariamente em `127.0.0.1:8765`, consultei health (`ok`), os dois canais e OpenAPI (8 rotas), usando banco SQLite temporário; encerrei o servidor e removi o banco de teste. O serviço não ficou rodando em background.

### Worker sequencial e progresso persistido — checkpoint validado

`POST /api/videos` cria e enfileira uma produção completa Pesquisador → Roteirista → Supervisor → mídia. O worker chama `agents/pipeline_runner.py` em subprocesso e acompanha seu arquivo JSONL de progresso; o runner e `agents/media_pipeline.py` reportam pesquisa, escrita, auditoria, síntese de áudio, composição dos quadros, FFmpeg e QA. O SQLite guarda percentual, etapa, mensagem e eventos históricos em `job_events`; o detalhe do job inclui `progress_events` e, ao concluir, caminhos do roteiro, MP3, SRT, MP4 e descrição. `POST /api/videos/{id}/retry` aceita apenas jobs falhos e incrementa `attempt`.

Validação executada com `C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe`: `py_compile` passou para os módulos do backend, testes e pipeline; `python -m unittest discover -s .\backend\tests -v` passou em 13 testes. A cobertura usa executores simulados, confirma execução serial sem sobreposição, eventos e percentuais persistidos, migração v1→v2 idempotente preservando dados, cauda JSONL parcial, retry e regras da API. Nenhuma pesquisa, chamada de modelo, TTS ou render real foi executado nesta validação. O serviço não foi deixado ativo.

Esta atualização conclui a Etapa 5 original do worker/progresso persistido. A Etapa 6 não foi iniciada.


Reteste final do checkpoint, após cobrir recuperação de jobs pendentes no startup e isolamento de falha no callback JSONL: **15 testes passaram**. A contagem de 13 acima corresponde à rodada intermediária anterior; esta linha registra o resultado final. A Etapa 6 permanece não iniciada.


## Etapa 6 — Painel visual local — checkpoint de 01/12/2026

Para iniciar, dê duplo clique em `iniciar_painel.bat` na raiz do projeto. Se o painel já estiver ativo, o atalho apenas abre `http://localhost:8000`; caso contrário, verifica/inicia o Ollama local quando disponível e inicia o Uvicorn em `127.0.0.1:8000`, configurado para o modelo local `qwen2.5:7b`. A rota `http://127.0.0.1:8000/health` verifica API, SQLite e worker. O serviço permanece restrito ao computador local; não o exponha à LAN ou à internet, pois ainda não há autenticação.

A interface oferece formulário para canal, tema, proporção e Edge TTS; acompanhamento automático dos jobs e do estágio atual; catálogo dos MP4s legados; player HTML5; descrição e fontes verificadas; cópia da descrição com fontes; downloads de MP4, SRT, descrição e roteiro JSON; exclusão do registro sem apagar mídia; e retry explícito de jobs falhos. No checkpoint original da Etapa 6, captura pelo navegador e voz clonada ainda estavam desativadas; a primeira fatia da Etapa 7 está documentada abaixo.

**Validação deste checkpoint.** `/health` respondeu `ok` com SQLite disponível e worker sequencial ativo. Antes do job de validação, o catálogo listou 21 vídeos existentes. Um vídeo HBM foi aberto no player; a interface mostrou descrição, duas fontes e quatro downloads. O botão “Copiar descrição + fontes” confirmou a ação e as quatro rotas de artefato foram verificadas com respostas HTTP 206 e MIME/disposição esperados. A UI exibiu “Tentar novamente” para o job falho, mas o botão não foi acionado.

O teste de criação via formulário gerou o job `fbde6687-f050-4999-b5bd-dc92d2f7c3e3`, para `Tech & Chips`, tema “Como a memória HBM acelera os aceleradores de IA”, em `9:16`. A produção terminou em pesquisa, aos 5%, com a mensagem `Pesquisa interrompida: só foi possível abrir páginas de 0 publicadores independentes.` O diagnóstico observado é que nenhuma página independente foi aberta; o log não distingue busca RSS sem URLs utilizáveis de falhas ao ler resultados. Esse job não produziu roteiro aprovado, áudio, SRT ou MP4. Investigue a pesquisa antes de usar retry. Detalhes: `output/backend_jobs/fbde6687-f050-4999-b5bd-dc92d2f7c3e3/pipeline.log` e `progress.jsonl`; a saída desse subprocesso precisou ser decodificada como CP1252 para recuperar os acentos.

O teste Python `py_compile` do arquivo de teste passou e `python -m unittest discover -s .\backend\tests -v` passou em **21 testes**. Nenhum valor do `.env` foi exibido. A Etapa 6 está concluída neste checkpoint; a Etapa 7 não foi iniciada.


## Diagnóstico do scraper — 01/12/2026

O job `fbde6687-f050-4999-b5bd-dc92d2f7c3e3` permanece sem retry. A execução original registrou zero publicadores independentes, mas não preservou motivos por página; a causa exata não pode ser reconstruída. Uma reprodução limitada recebeu 8 itens do Google News RSS, tentou 6 páginas e não leu nenhuma; a primeira falha observada foi texto extraído abaixo do mínimo de 350 caracteres. Esse resultado é evidência de um modo reproduzível, não prova da causa individual do job original. Consulte `output\backend_jobs\fbde6687-f050-4999-b5bd-dc92d2f7c3e3\scraper_postmortem.json`.

Nas próximas execuções, `agents/pipeline_runner.py` gera `research_diagnostics.json` e a mensagem final do job distingue RSS vazio/indisponível e categorias de falha de leitura, com contagens e host, sem salvar URLs completas ou texto das páginas. O requisito de duas páginas independentes e a proteção contra hosts locais permanecem ativos. `backend/app/worker.py` força UTF-8 no subprocesso e no log.

Validação após as alterações: com `C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe`, `py_compile` passou para runner, worker e testes, e `python -m unittest discover -s .\backend\tests -v` passou em **25 testes**. Os testes HTTP são simulados; não houve pesquisa externa, chamada de modelo nem retry do job. Nenhum valor do `.env` foi exibido.


### Reteste do painel — 02/12/2026

`iniciar_painel.bat` reiniciou o serviço em `127.0.0.1:8000`. `/health` respondeu `ok` (SQLite e worker sequencial), a página inicial respondeu HTTP 200 e a API de vídeos foi consultada. Uma regressão com subprocesso e banco simulados confirmou que o diagnóstico classificado de pesquisa aparece em `error`, `stage_message` e no histórico entregue ao painel. O job histórico não foi repetido nem reescrito. Validação final com o Python 3.12: `py_compile` passou e a suíte completa passou em **26 testes**; não houve pesquisa externa nem chamadas a modelos. O painel foi deixado ativo apenas em loopback.


## Etapa 7 — gravação de narração no navegador (primeira fatia) — 03/12/2026

O modo `Gravar narração neste navegador` usa `MediaRecorder` apenas após ação explícita do usuário. A interface oferece iniciar/parar, pré-escuta e cancelamento; antes de enfileirar, exige a confirmação de que a pessoa é a locutora ou tem autorização explícita para usar a gravação. O navegador envia o áudio bruto somente ao endpoint local `POST /api/videos/recorded`; os metadados Unicode vão em um header Base64, sem `python-multipart`. O endpoint aceita formatos de áudio listados no código, confere os bytes iniciais do contêiner, limita a carga a 100 MiB e grava por streaming/arquivo temporário em `output/audio/recordings/`. Essa saída é local e ignorada pelo Git.

Retomada de validação em 04/12/2026: o painel local foi iniciado e respondeu em `http://127.0.0.1:8000`; `/health` confirmou a API, o HTML retornou HTTP 200, a rota `POST /api/videos/recorded` consta no OpenAPI e `/api/v1/channels` retornou dois canais. Antes de iniciar, foi criado o snapshot `backups/motionstudio-pre-stage7-schema3-20261204.sqlite3`; a inicialização aplicou a migration e o SQLite agora reporta `user_version=3`. A listagem pública continuou sem expor `recording_input_path`; havia um vídeo registrado e nenhum job ativo. Um diagnóstico em Edge headless confirmou a página e os controles/canais no DOM, mas a automação de microfone virtual não concluiu o fluxo de gravação; portanto não é considerada validação de captura. Nenhum áudio foi enviado, nenhum job foi criado e não houve chamada a pesquisa, modelo, TTS ou render. A gravação com microfone físico e o fluxo de submissão/worker continuam pendentes.

A migration SQLite `user_version=2→3` adiciona `recording_input_path` e é idempotente. O caminho fica restrito ao banco local: respostas das rotas públicas de job não o incluem. O worker só acrescenta `--audio-path` para `voice_mode=gravado`, depois de confirmar que o arquivo resolvido está dentro de `output/audio/recordings/`; jobs `edge` continuam sem esse argumento. A clonagem permanece desativada até o projeto definir tecnologia e provedor. A captura e o processamento do áudio gravado ficam locais; esta fatia não adiciona envio do áudio a serviço externo.

Validação local em 03/12/2026, sem pesquisa, chamada a modelo, TTS, render ou acesso real ao microfone: `py_compile` passou nos módulos do backend e testes; **30 testes do backend passaram**, incluindo migration v2→v3, autorização, upload binário, MIME/assinatura, limite e ocultação do caminho; **22 testes dos agentes passaram**; Ruff `0.17.6` passou (`uv run --offline --with ruff==0.17.6 -- ruff check agents backend`); o script inline passou em `node --check`; PyYAML carregou `.github/workflows/ci.yml`; `git diff --check` passou. O upload foi testado em cliente HTTP simulado, não por gravação física de microfone no navegador.


## Voz clonada ElevenLabs — implementação local (05/12/2026)

O modo opcional `--modo-voz clonado` foi integrado ao runner, ao renderer, ao worker do backend e ao painel. Configure `ELEVENLABS_API_KEY` e `ELEVENLABS_VOICE_ID` no `.env` local; `ELEVENLABS_MODEL_ID` é opcional e usa `eleven_multilingual_v2` por padrão. O parser do runner carrega o `.env` da raiz sem imprimir os valores. `requests` já fazia parte das dependências, então não foi necessário adicionar uma biblioteca para o adaptador.

A síntese usa `POST /v1/text-to-speech/{voice_id}/with-timestamps`, com retorno MP3 e alinhamento por caractere convertido em limites de palavras para o SRT. O texto aprovado de cada cena é enviado ao serviço externo ao produzir nesse modo; o job normal de síntese **não envia áudio de referência**. O painel mostra esse aviso e exige consentimento explícito antes de enfileirar. O adaptador mantém HTTPS fixo, não segue redirecionamentos, limita tamanho de áudio/arquivo, sanitiza erros e não repete automaticamente chamadas potencialmente faturáveis (inclusive timeout/429). A integração não promete retenção zero; as condições de armazenamento e uso devem ser conferidas na conta/provedor.

O cadastro Instant Voice Clone é uma operação CLI separada, bloqueada salvo se ambos `--confirm-own-voice` e `--confirm-elevenlabs-upload` forem informados, além do nome e arquivo de áudio. Exemplo para uma execução futura — **não executado nesta implementação**:

```powershell
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' .\agents\pipeline_runner.py --create-elevenlabs-clone .\output\audio\recordings\amostra-propria.wav --elevenlabs-clone-name 'Minha voz' --confirm-own-voice --confirm-elevenlabs-upload
```

O comando envia a amostra indicada ao ElevenLabs e imprime o ID não secreto retornado; o usuário deve adicionar esse ID ao `.env` local. Não use uma gravação sem ser a própria voz ou sem autorização do titular. O teste automatizado verifica que a chamada não chega ao cliente HTTP simulado se qualquer consentimento faltar.

Validação local desta implementação: `compileall` passou; os 39 testes de `agents/tests` passaram; os 30 testes de `backend/tests` passaram; Ruff 0.17.6 passou via `uv run --offline --with ruff==0.17.6`; `node --check` no JavaScript inline e `git diff --check` passaram. Os testes do adaptador usam HTTP simulado. **Não foi feita chamada real ao ElevenLabs, não foi gerado áudio clonado e nenhuma gravação de referência foi enviada.**
