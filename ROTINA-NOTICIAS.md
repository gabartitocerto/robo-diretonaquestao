# Rotina diária das notícias — @diretonaquestao

Roda todo dia às 10h (horário de Brasília) pelo Antigravity, no computador do dono.
Objetivo: garantir **1 notícia de concurso às 12:15 de hoje e de amanhã**, sempre atual e conferida na fonte.
(As 19:00 são das questões do dia, que já estão na fila. Não mexer nelas.)

Pasta do projeto: `C:\Users\ADM\.gemini\antigravity\scratch\robo-diretonaquestao` (clone do GitHub, já com login).

## Passo a passo

1. **Atualizar a pasta:** `git pull --rebase` na pasta do projeto.
2. **Ver o que falta:** em `fila.json`, para HOJE e AMANHÃ, veja se existe post com `"hora": "12:15"`,
   `status` "aprovado" e sem `publicado_em` (ou já publicado nesse dia às 12:15).
   - Hoje só conta se agora for antes das 11:30 (depois disso, preparar só amanhã).
   - Se os dois dias já têm notícia, pule para o passo 7 (só conferir) e termine.
3. **Pesquisar notícias** (web) de concursos públicos, com prioridade para:
   1. **RS**: prefeituras, câmaras, autarquias, institutos federais, hospitais, tribunais, Estado do RS
      (bancas comuns: Fundatec, Legalle, Objetiva, OBJETIVA Concursos, La Salle, FAURGS, IBGP, FUNDEPS, IBFC, Cebraspe, FGV).
   2. **Nacionais** de grande interesse (federais: PRF, PF, INSS, Receita, Banco do Brasil, Caixa, Correios, IBGE, tribunais, CNU).
   Tipos, nesta ordem de preferência: **inscrições abertas / edital publicado**, **últimos dias** (2 dias antes do fim),
   **concurso previsto/autorizado** (só com ato oficial), **resultado/gabarito**.
   Boas fontes para achar: pciconcursos.com.br, sites das bancas, Diário Oficial (DOE-RS, DOU, FAMURS), site do órgão.
4. **Conferir na fonte oficial** (edital ou Diário Oficial ou site da banca/órgão) TODOS os números:
   vagas, cargos, salários, datas de inscrição, taxa, data da prova, banca. Nunca inventar.
   - Dica: baixe o PDF do edital para a pasta `.tmp/` do projeto (não vai para o GitHub) e leia o arquivo.
     Ex. Legalle: portal.institutolegalle.org.br/edital/index/abertos → página do concurso → "Edital de Abertura".
   - Não repetir concurso que já saiu nos últimos 20 dias (procure o órgão em `modelo/conteudo.json`),
     a menos que seja "últimos dias" ou fato novo.
   - Não usar notícia com inscrição já encerrada.
   - Alternar: se a notícia de hoje é do RS, a de amanhã pode ser nacional (e vice-versa), mas RS tem prioridade.
5. **Escrever o post** no fim de `modelo/conteudo.json` (manter o formato: lista JSON com recuo de 1 espaço).
   - `id`: próximo número livre de notícia (`N55`, `N56`...; olhe o maior `N` em conteudo.json E em fila.json).
   - Copie o formato do post `N54` (modelo "noticia"). Campos:
     `id, modelo:"noticia", data:"AAAA-MM-DD", hora:"12:15", expira_em (fim das inscrições, "AAAA-MM-DD HH:MM"),
     titulo, materia ("Notícia • RS" ou "Notícia • Nacional"), tipo ("Inscrições abertas" / "Edital publicado" /
     "Últimos dias" / "Concurso previsto" / "Resultado"), selo ("abertas" / "edital" / "ultimos" / "ultimo_dia" /
     "previsto" / "resultado"), regiao ("RS" ou "BR"), orgao (MAIÚSCULAS), local ("Cidade • RS" ou "Nacional"),
     cargo, tam_cargo (60 a 88; texto longo = menor), rotulo_salario, salario, tam_salario (≈52),
     faixa (ex.: "MÉDIO E SUPERIOR • 40 VAGAS"), tam_faixa (≈30), banca, fonte (curta, aparece na arte),
     fonte_fila (completa), fonte_conferida_em (data de hoje), semana (copie do último post),
     linhas: 3 itens `[ícone, rótulo, valor]` com ícones de `cal`, `taxa`, `prova`, `vagas`, `info`, `banca`.
   - `legenda` (regras do ESTRATEGIA.md): 1ª linha com o fato; lista curta com emojis (vagas, cargos, salários,
     prazo, taxa, data da prova); "📰 Fonte: ..."; UM pedido (salvar / mandar para alguém / comentar a cidade);
     "📲 Quer 10 questões grátis? Mande QUERO no nosso direct que o link chega na hora (também está na bio).";
     5 a 6 hashtags (cidade, banca, #concursosrs ou #concursosnacionais, #concursopublico).
   - "EDITAL PUBLICADO" só se o edital saiu; antes disso é "CONCURSO PREVISTO". "ÚLTIMOS DIAS" só se for verdade.
6. **Validar e enviar:**
   - `node -e "JSON.parse(require('fs').readFileSync('modelo/conteudo.json','utf8'))"` (não pode dar erro).
   - `git add modelo/conteudo.json` → `git commit -m "Notícia(s) do dia: <IDs>"` → `git pull --rebase` → `git push`.
   - O GitHub cria a arte, o story e o Reels sozinho (workflow "Criar artes dos posts novos e colocar na fila")
     e coloca o post na fila já aprovado.
7. **Conferir** (espere ~5 min): `git pull --rebase` e veja se `posts/<ID>/legenda.txt` existe e se o post está
   na `fila.json` com `status: "aprovado"`. Se o workflow falhou, veja em
   https://github.com/gabartitocerto/robo-diretonaquestao/actions e tente corrigir o conteudo.json.
8. **Resumo final** (em português simples, para o dono): quais notícias entraram, dia/hora, fonte conferida,
   e qualquer problema. Se não achou notícia confiável, diga isso e NÃO publique nada inventado.

## Nunca
- Nunca mexer em posts já publicados nem nas questões das 19:00.
- Nunca colocar token, senha ou chave em arquivo ou mensagem.
- Nunca mexer no site/servidor do Direto na Questão nesta rotina.
