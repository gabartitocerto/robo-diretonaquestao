# Rotina diária automática — @diretonaquestao

Roda todo dia às 10h (horário de Brasília) pelo Antigravity no computador (com rede de segurança às 10h45 na nuvem do GitHub Actions via `modelo/piloto_automatico.py`).
Objetivos:
1. Garantir **1 notícia inédita de concurso às 12:15 para os próximos 3 dias (hoje, amanhã e depois de amanhã)**, sempre conferida na fonte oficial — assim, mesmo se o PC ficar desligado no fim de semana, a fila da nuvem já tem folga.
2. Garantir que o estoque de **Questões do Dia (`19:00`)** tenha sempre **pelo menos 7 dias futuros aprovados** na `fila.json` (criando +7 questões inéditas no formato `modelo: "questao"` sempre que restarem menos de 7 dias).

Pasta do projeto: `C:\Users\ADM\.gemini\antigravity\scratch\robo-diretonaquestao` (clone do GitHub, já com login).

## Passo a passo

1. **Atualizar a pasta:** `git pull --rebase` na pasta do projeto.
2. **Ver o que falta na `fila.json`:**
   - **Notícias (`12:15`):** confira HOJE (só se agora for antes das 11:30), AMANHÃ e DEPOIS DE AMANHÃ. Veja quais desses dias ainda não têm post com `"hora": "12:15"`, `status: "aprovado"` (ou já publicado).
   - **Questões (`19:00`):** conte quantos dias a partir de hoje têm post aprovado às `"19:00"` sem `publicado_em`. Se forem **menos de 7 dias**, prepare +7 questões inéditas (`Q45`, `Q46`...) para os próximos dias livres às `19:00`, alternando matérias (Português, Matemática, Raciocínio Lógico, Dir. Constitucional, Dir. Administrativo, Informática).
   - Se os 3 dias já têm notícia às `12:15` e há 7+ dias de questões às `19:00`, pule para o passo 7 e termine.
3. **Pesquisar notícias** (web) de concursos públicos, com prioridade para:
   1. **RS e Região Sul (SC/PR)**: prefeituras, câmaras, guardas municipais, autarquias, institutos federais, hospitais, tribunais, Estados do RS e SC
      (bancas comuns: Fundatec, Legalle, Objetiva, FURB, FEPESE, La Salle, FAURGS, IBGP, FUNDEPS, IBFC, Cebraspe, FGV).
   2. **Nacionais** de grande interesse (federais: PRF, PF, INSS, Receita, Banco do Brasil, Caixa, Correios, IBGE, tribunais, CNU).
   Tipos, nesta ordem de preferência: **inscrições abertas / edital publicado**, **últimos dias** (2 a 3 dias antes do fim),
   **concurso previsto/autorizado** (só com ato oficial), **resultado/gabarito**.
4. **Conferir na fonte oficial** (edital em PDF, Diário Oficial ou site da banca/órgão) TODOS os números:
   vagas, cargos, salários, datas de inscrição, taxa, data da prova, banca. Nunca inventar.
   - Baixe o PDF do edital para `.tmp/` (usando `curl.exe -sL "<url>" -o ".tmp/edital.pdf"`) e leia o arquivo para confirmar cada número.
   - Não repetir concurso que já saiu nos últimos 20 dias (procure o órgão em `modelo/conteudo.json`), a menos que seja "últimos dias" ou fato novo.
   - Não usar notícia com inscrição já encerrada.
5. **Escrever os posts novos** no fim de `modelo/conteudo.json` (lista JSON com recuo de 1 espaço):
   - `id`: próximo número livre (`N58`... para notícias; `Q45`... para questões; confira o maior número em `conteudo.json` E em `fila.json`).
   - Notícias seguem o formato de `N56`/`N57` (`modelo: "noticia"`, incluindo sempre `expira_em: "AAAA-MM-DD HH:MM"` com o fim das inscrições).
   - Questões seguem o formato de `Q43`/`Q44` (`modelo: "questao"`, 100% inéditas e revisadas, nunca copiadas literalmente de prova protegida).
   - Legenda segue `ESTRATEGIA.md` (fato na 1ª linha, bullets curtos com emojis, `📰 Fonte: ...`, 1 CTA de engajamento, CTA das 10 questões grátis com `QUERO` no direct e 5 a 6 hashtags).
6. **Validar e enviar:**
   - `node -e "JSON.parse(require('fs').readFileSync('modelo/conteudo.json','utf8'))"` (não pode dar erro).
   - `git add modelo/conteudo.json` → `git commit -m "Notícia(s)/fila automática: <IDs>"` → `git pull --rebase` → `git push`.
   - O GitHub cria a arte, o story e o Reels sozinho (workflow `Criar artes dos posts novos e colocar na fila`) e coloca o post na fila já aprovado.
7. **Conferir** (espere ~3 a 5 min): `git pull --rebase` e veja se `posts/<ID>/legenda.txt` existe e se o post entrou em `fila.json` com `status: "aprovado"`.
8. **Resumo final** (em português simples, para o dono): quais posts entraram, dia/hora e fonte conferida.

## Nunca
- Nunca mexer em posts já publicados.
- Nunca colocar token, senha ou chave em arquivo ou mensagem.
- Nunca mexer no site/servidor do Direto na Questão nesta rotina.
