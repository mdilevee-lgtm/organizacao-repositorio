# Roteiro de apresentação — status do MotionStudio-YT

**Duração estimada:** 5 minutos<br>
**Público:** equipe do projeto<br>
**Objetivo:** apresentar o que já está validado, o que foi melhorado e o que ainda impede uma produção inédita completa.

## 1. Abertura — 30 segundos

**[Exibir o nome do projeto e o fluxo geral]**

“Bom dia. Vou apresentar o estado atual do MotionStudio-YT, nosso pipeline local para produzir vídeos explicativos em motion graphics. O objetivo é transformar um roteiro em JSON em narração, legendas sincronizadas e um MP4 vertical ou horizontal. O fluxo previsto é Pesquisador, Roteirista, Supervisor, Áudio e Vídeo. A principal conclusão de hoje é que a cadeia local de mídia foi validada, mas uma nova produção real ainda está bloqueada por falta de créditos na API de texto.”

## 2. O que está funcionando — 50 segundos

**[Mostrar `agents/pipeline_runner.py` e `agents/media_pipeline.py`]**

“O projeto está em `C:\Projetos\MotionStudio-YT`. O runner carrega o `.env` automaticamente sem imprimir seus valores. A sintaxe do runner e do renderer passou no `py_compile` usando o Python 3.12 definido para este computador.

“Depois que o Supervisor aprova um roteiro, o pipeline usa Edge TTS para gerar a fala em português, cria cues SRT a partir dos timestamps de fala e combina os quadros, o áudio e as legendas com FFmpeg. O MP4 mantém a faixa de legenda `mov_text`, além do arquivo `.srt` separado. O modo `--dry-run` percorre a etapa de mídia sem pesquisar nem chamar o modelo de texto.”

## 3. Resultados técnicos — 1 minuto

**[Exibir os dois pilotos e os resultados do ffprobe]**

“No canal Finanças Explicadas, o vídeo já existente foi verificado novamente. Ele tem 40,667 segundos, resolução 1080 por 1920, vídeo H.264, áudio AAC e faixa `mov_text`. A decodificação integral passou, e as 18 legendas terminam dentro da duração do vídeo.

“Para Tech & Chips, rodei um dry-run vertical com um fixture técnico sobre HBM. O fixture serve para testar o render e não deve ser tratado como roteiro aprovado para publicação. O vídeo final tem 30,833 segundos, também em 1080 por 1920, H.264, AAC e `mov_text`. A decodificação passou e as 13 cues SRT terminam em 30,816 segundos. A validação usou explicitamente `output\test_fixtures\tech_chips_hbm_dryrun_reference.json`.”

## 4. Melhoria visual — 50 segundos

**[Exibir o MP4 Tech final ou um frame representativo]**

“O renderer foi aprimorado para dar mais legibilidade e consistência ao formato vertical. O layout agora usa margens laterais seguras, hierarquia tipográfica ajustável, cartão central com sombra, destaque em cor temática e barra de progresso por cena. As legendas são queimadas no vídeo com fonte em negrito, contorno e fundo escuro semitransparente. Corrigi também a escala usada pelo libass para posicionar e dimensionar o texto de acordo com a resolução vertical.

“Revisei um frame do MP4 para confirmar que título, ilustração, destaque e legenda ficam legíveis sem que a legenda cubra o cartão. A faixa `mov_text` continua no arquivo, mas não é marcada como padrão para evitar duplicação quando o vídeo já exibe a legenda queimada.”

## 5. Bloqueio da produção real — 1 minuto

**[Mostrar o registro sanitizado de erro, sem abrir o `.env`]**

“Também executei uma única rodada real para Tech & Chips, com o tema ‘memoria HBM em aceleradores de IA’. A primeira chamada ao modelo `gpt-4o-mini`, na etapa Pesquisador, retornou HTTP 429: ‘You have no credits remaining’. O runner encerrou após uma tentativa; não houve repetição automática do 429.

“Como a pesquisa parou nessa primeira etapa, essa rodada não produziu um roteiro aprovado, nem áudio ou vídeo de produção real. O erro ficou registrado no log e na pasta da execução. O teste separado da política de retry, usando um endpoint simulado, confirmou que 429 não é repetido e que 503 é classificado como falha temporária. Esse teste não chamou a API externa.”

## 6. Próximos passos e encerramento — 50 segundos

**[Exibir a lista de ações]**

“O próximo passo para completar uma produção inédita é restabelecer créditos na conta configurada para a API e então executar novamente o pipeline real. A nova execução deverá completar a pesquisa com fontes verificáveis, gerar o JSON, passar pela auditoria do Supervisor e só depois criar MP3, SRT e MP4. Depois, conferiremos os artefatos finais com ffprobe e decodificação integral.

“Até lá, temos uma base local de mídia funcional e dois arquivos verticais tecnicamente verificados. A produção real com conteúdo novo continua pendente por causa do limite de créditos. O piloto Tech atual é um dry-run técnico, e o piloto Financeiro validado é anterior ao redesign visual; não devemos confundir esses testes com uma nova produção aprovada.”

## Materiais de apoio

- [Piloto Tech & Chips — MP4 final do dry-run](/C:/Projetos/MotionStudio-YT/output/videos/pilotos/dryrun-tech-chips-20261126t140440z.mp4)
- [Piloto Financeiro — MP4 verificado](/C:/Projetos/MotionStudio-YT/output/videos/pilotos/dryrun-finanas-explicadas-20261125t170607z.mp4)
- [Status detalhado da execução](/C:/Projetos/MotionStudio-YT/STATUS_EXECUCAO.md)
- [Documentação do projeto](/C:/Projetos/MotionStudio-YT/README.md)

## Notas para quem apresenta

- Não abrir nem compartilhar o arquivo `.env`; os valores de configuração são confidenciais.
- Identificar o MP4 Tech como **dry-run técnico**, não como roteiro aprovado ou vídeo real produzido após pesquisa.
- A rodada real foi tentada uma vez e interrompida na etapa de pesquisa; nenhum vídeo inédito foi produzido por essa chamada.
- O resultado apresentado para o piloto Financeiro confirma a integridade técnica do arquivo antigo, não a aplicação do novo visual a esse vídeo.
