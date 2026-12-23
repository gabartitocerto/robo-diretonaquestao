# Robô na Nuvem + Fiscais Anti-Spam — @diretonaquestao

Todo o robô do Instagram roda **100% nos servidores do GitHub**, com **2 agentes independentes de fiscalização** para nunca repetir o mesmo concurso em dias seguidos:

1. **Gerador Diário (`modelo/piloto_automatico.py` — todo dia às 10:00 de Brasília):**
   - Busca concursos públicos inéditos do **Rio Grande do Sul, Região Sul e Nacionais** na **Objetiva Concursos** (lendo PDF oficial), **Instituto Legalle** (lendo PDF oficial) e **PCI Concursos (RS/Sul + Nacional)**, alternando notícias estaduais/municipais do RS com grandes concursos nacionais.
   - Gera candidatos **sem autoaprovação** (`status: "aguardando_fiscal"`, `aprovado: false`).

2. **Agente 1 — Fiscal Independente da Fila (`modelo/fiscal.py`):**
   - Roda em etapa separada após a geração das artes (`slide-1.jpg`, `story.jpg`, `slide-1.mp4`) e dos testes automatizados (`tests/test_fiscais.py`).
   - Audita sintaxe de todo o código Python e varre o repositório contra exposição acidental de tokens.
   - Extrai a **identidade canônica** de cada concurso (URL do edital, cidade/UF e sigla/órgão) e aplica:
     - **Janela anti-spam de 5 dias:** o mesmo concurso/cidade/órgão nunca pode sair duas vezes em menos de 5 dias (nem como *"Últimos dias"*);
     - **Quarentena de 21 dias:** notícia normal do mesmo concurso não repete em 21 dias, e alerta de *"Últimos dias"* só sai **1 única vez** por concurso;
     - **Controle de qualidade:** veta títulos/órgãos cortados em preposição (ex.: *"Instituto de Previdência dos:"*), questões malformadas ou mídias ausentes.
   - Registra cada aprovação ou veto em `auditoria/historico.jsonl`.

3. **Agente 2 — Guardião Anti-Spam na Porta do Instagram (`modelo/guardiao.py` + `postar.py`):**
   - Roda segundos antes de enviar qualquer post para a API da Meta.
   - Bloqueia qualquer post autoaprovado sem carimbo do Fiscal, revalida os últimos 5 dias da `fila.json` e **consulta ao vivo as últimas postagens reais do `@diretonaquestao` na Graph API do Instagram** para impedir repetição mesmo de assuntos postados manualmente pelo celular.
