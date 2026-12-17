# Piloto automático 100% na nuvem (GitHub Actions) — @diretonaquestao

Todo o robô do Instagram roda **100% nos servidores do GitHub**, sem depender de nenhum computador ligado:

1. **`.github/workflows/piloto-automatico.yml` (`modelo/piloto_automatico.py`) — Todo dia às 10:00 (Brasília):**
   - Confere os slots das **12:15** (Notícia) e das **19:00** (Questão do Dia) de **hoje e de amanhã** na `fila.json`.
   - Quando falta notícia das `12:15`, abastece automaticamente:
     1. Alerta de **ÚLTIMOS DIAS / ÚLTIMO DIA** de concursos abertos que estão encerrando em 0 a 3 dias;
     2. Descoberta automática de novos **Concursos Públicos abertos** (prioridade RS e SC) direto nos portais oficiais da **Objetiva Concursos** (`concursos.objetivas.com.br`) e do **Instituto Legalle** (`portal.institutolegalle.org.br`), baixando e lendo o **PDF oficial do Edital de Abertura** (`pypdf`) para extrair salários, escolaridade, prazo, taxa e data da prova;
     3. **Agenda da Semana** com os concursos abertos conferidos.
   - Quando falta Questão do Dia das `19:00` (após terminar o lote atual), abastece automaticamente com questões inéditas comentadas.
   - Gera as artes (`slide-1.jpg`, `slide-2.jpg`, `story.jpg` e `slide-1.mp4`) via `modelo/gerar_posts.py` e aprova na `fila.json` via `modelo/atualizar_fila.py`.

2. **`.github/workflows/novos-posts.yml` — Sempre que alguém salvar post manual em `modelo/conteudo.json`:**
   - Gera as artes, Story e Reels e coloca aprovado na `fila.json`.

3. **`.github/workflows/postar.yml` (`postar.py`) — A cada 15 min (e a cada 5 min nos horários das 12:15 e 19:00):**
   - Publica automaticamente no Instagram `@diretonaquestao` (Feed/Reels + Story) quando chega a data e hora de cada post aprovado na `fila.json`.
