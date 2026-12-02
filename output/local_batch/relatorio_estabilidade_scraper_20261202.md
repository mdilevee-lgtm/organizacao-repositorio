# Relatório — painel, scraper e suíte de testes

**Data:** 02/12/2026 09:53 (UTC−03:00)

**Projeto:** `C:\Projetos\MotionStudio-YT`

## Resumo executivo

O painel local continua saudável em `127.0.0.1:8000`; as verificações responderam `/health = ok`, `/ = HTTP 200`, a API de vídeos retornou 1 item e a biblioteca, 22. O teste da suíte terminou com **26 testes aprovados**. O benchmark sintético, já aquecido, completou **16/16 sessões sem falhas**, sob concorrência de até quatro sessões. Nenhuma requisição externa ou chamada a modelo foi feita no benchmark.

## Logs e atividade em segundo plano

`logs/execucao.log`, `output/backend_jobs/fbde6687-f050-4999-b5bd-dc92d2f7c3e3/pipeline.log` e `progress.jsonl` têm como última modificação **01/12/2026 09:00:45**. O último erro persistido é a falha histórica na etapa `research` do job `fbde6687-f050-4999-b5bd-dc92d2f7c3e3`; esse job não foi repetido nem reescrito. Não há entradas mais recentes nesses arquivos.

**Limitação de observabilidade:** o Uvicorn/painel não está configurado para gravar stdout/stderr em arquivo; essas mensagens ficam no console do processo. Portanto, a conclusão se restringe aos logs persistidos e às verificações HTTP atuais — não é possível afirmar, a partir dos arquivos, que nenhuma mensagem transitória tenha sido emitida no console. Não apareceu nova falha nos logs persistidos; o health check e os endpoints consultados responderam normalmente.

## Teste de carga leve do scraper

O teste usou o fluxo de `ResearchTools.search` e `open_independent_pages` com respostas RSS e HTML simuladas, atraso artificial de 1 ms por resposta e no máximo quatro sessões concorrentes. Cada sessão simulou três chamadas HTTP (RSS + duas páginas), totalizando 48 por rodada. Não houve acesso à internet, DNS externo nem uso de modelo.

| Medição | Rodada fria | Após aquecimento |
|---|---:|---:|
| Sessões / concorrência máxima | 16 / 4 | 16 / 4 |
| Chamadas HTTP simuladas | 48 | 48 |
| Sessões aprovadas / falhas | 16 / 0 | 16 / 0 |
| Tempo total | 99,37 ms | 22,28 ms |
| Mediana por sessão | 5,05 ms | 4,99 ms |
| p95 por sessão (nearest rank) | 80,95 ms | 6,03 ms |

A sessão de aquecimento, executada fora da janela medida, passou em 73,64 ms. O resultado aquecido é mais representativo do caminho local após a primeira utilização. A vazão reportada para as respostas simuladas **não representa desempenho contra Google News ou sites reais**; latência, limites e disponibilidade dos publicadores não foram medidos. A rodada fria e a aquecida estão preservadas em `output/local_batch/scraper_load_test_20261202.json`.

## Suíte de testes e melhorias cobertas

Com `C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe`, `py_compile` passou para o runner, worker e testes; `python -m unittest discover -s .\backend\tests -v` passou em **26 testes** (1,765 s).

A cobertura inclui regressões para distinguir RSS vazio de erro de requisição; diagnosticar páginas curtas sem guardar URL completa; manter a proteção contra loopback/hosts locais; forçar UTF-8 no subprocesso do worker; e confirmar que um diagnóstico de falha de pesquisa chega aos campos de erro/progresso e à API consumida pelo painel. Também permanecem cobertos validação editorial e de origem, migração e persistência SQLite, recuperação/retry de jobs, execução serial, histórico de progresso e rotas de mídia/painel.

Comandos reproduzíveis, executados na raiz:

```powershell
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' -m py_compile .\agents\pipeline_runner.py .\backend\app\worker.py .\backend\tests\test_api.py .\backend\tests\test_panel.py
& 'C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe' -m unittest discover -s .\backend\tests -v
```

Nenhum conteúdo do `.env` foi lido para o relatório ou exibido. O painel foi mantido ativo somente no loopback.
