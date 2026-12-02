# Pipeline local de roteiro e mídia

O runner encadeia Pesquisador → Roteirista → Supervisor. Um roteiro só segue para produção quando a auditoria automática e as validações locais passam. Em seguida, `media_pipeline.py` sintetiza uma locução PT-BR por cena, cria `.srt` com timestamps de palavra do Edge TTS, desenha um quadro gráfico por cena com Pillow e renderiza `.mp4` com FFmpeg. O MP4 contém vídeo, áudio AAC e faixa de legenda `mov_text`; o SRT também é salvo separadamente.

## Dependências

A partir da raiz, `rodar_pipeline.bat` instala/atualiza `requirements.txt` e executa `py_compile` nos dois módulos:

```powershell
C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe -m pip install --upgrade -r .\requirements.txt
C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe -m py_compile .\agents\pipeline_runner.py .\agents\media_pipeline.py
```

A lista completa fica em `agents/requirements.txt` e é incluída pelo `requirements.txt` da raiz. Inclui OpenAI, Requests, BeautifulSoup, `pypdf`, `edge-tts`, `mutagen` e Pillow. FFmpeg e ffprobe são aplicativos externos; o código procura binários no PATH, caminhos comuns do WinGet e diretórios conhecidos. Se necessário, instale com `winget install --id Gyan.FFmpeg -e`. Caminhos explícitos podem ser definidos por `FFMPEG_BINARY`/`FFPROBE_BINARY`.

## Configuração

`pipeline_runner.py` lê o `.env` da raiz via parser nativo, sem imprimir valores ou sobrescrever o ambiente. A produção real precisa de configuração OpenAI-compatível, rede e créditos disponíveis para pesquisa e chamadas ao modelo. Edge TTS não precisa de chave; requer rede ao serviço de voz. A voz padrão é `pt-BR-FranciscaNeural`; use `--voice` ou `EDGE_TTS_VOICE` para alterar.

## Executar

```powershell
# Dry-run audiovisual com approved_script.json; sem busca ou chamada ao modelo de texto
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' .\agents\pipeline_runner.py --channel 'Finanças Explicadas' --dry-run

# Execução completa após aprovação do Supervisor
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' .\agents\pipeline_runner.py --channel 'Finanças Explicadas' --topic 'juros compostos no crédito/parcelamento' --aspect-ratio 9:16
```

O dry-run usa por padrão `output/roteiros_aprovados/financas_exp_nuvem_aprovado_20261124T234338Z/approved_script.json`. Ele sintetiza áudio e produz MP4/SRT, mas não chama o modelo de texto. `--reference-script` permite apontar outro JSON aprovado.

## Execução confirmada

`py_compile` passou com código 0 em 25/11/2026 às 17:05:52 UTC. O dry-run Financeiro terminou com código 0 às 17:06:17 UTC; o QA reportou 40,67 s, 1080×1920, H.264, áudio AAC e legenda `mov_text`. A verificação independente encontrou 18 cues SRT ordenados até 40,656 s.

- `output/audio/dryrun-finanas-explicadas-20261125t170607z.mp3` (455.637 bytes)
- `output/videos/pilotos/dryrun-finanas-explicadas-20261125t170607z.srt` (1.334 bytes)
- `output/videos/pilotos/dryrun-finanas-explicadas-20261125t170607z.mp4` (1.157.521 bytes)

Uma execução anterior de pesquisa/roteiro real recebeu erro 429 por falta de créditos. Nenhuma nova chamada ao modelo foi feita nesta retomada; a produção real permanece pendente até haver créditos disponíveis. Consulte `STATUS_EXECUCAO.md` para detalhes.


## Backend local

O serviço FastAPI/SQLite da Etapa 5 original está isolado em `../backend/`; não altera o contrato dos agentes nem chama o modelo de texto nas rotas de mídia. Consulte o README da raiz para endpoints, instalação e limites de segurança. A aprovação feita por `POST /api/v1/scripts/{id}/approve` é manual, distinta da auditoria de `03_supervisor.md`.
