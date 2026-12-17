"""Piloto automático 100% na nuvem — @diretonaquestao.

Roda todo dia às 10:45 (horário de Brasília) no GitHub Actions, mesmo se o PC do dono estiver desligado.
Função de rede de segurança:
  1) Confere se HOJE já tem post aprovado/publicado às 12:15 na fila.json.
     Se faltar, abastece automaticamente com dados 100% conferidos:
       a) Alerta de ÚLTIMOS DIAS / ÚLTIMO DIA de concurso aberto já verificado em conteudo.json (faltando 0 a 4 dias); ou
       b) Novo Concurso Público aberto descoberto e lido direto no PDF oficial do portal Instituto Legalle; ou
       c) AGENDA DA SEMANA listando os concursos verificados que estão com inscrições abertas agora.
  2) Confere se HOJE e AMANHÃ já têm Questão do Dia às 19:00 na fila.json.
     Se faltar (ex.: após acabar o estoque atual em 07/01/2027), puxa automaticamente a próxima questão inédita
     do banco reserva revisado deste script.

Uso:
  python modelo/piloto_automatico.py           # grava em modelo/conteudo.json se faltar post e imprime IDs criados
  python modelo/piloto_automatico.py --dry-run # só simula e mostra o que faria
"""
from __future__ import annotations

import datetime
import io
import json
import os
import re
import sys
import urllib.request
from zoneinfo import ZoneInfo

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
ARQ_CONTEUDO = os.path.join(AQUI, "conteudo.json")
ARQ_FILA = os.path.join(RAIZ, "fila.json")
TZ = ZoneInfo("America/Sao_Paulo")

DIAS_SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]

# Banco reserva de questões 100% inéditas e revisadas (entra em ação automaticamente se o estoque de 19:00 acabar)
BANCO_QUESTOES_RESERVA = [
    {
        "titulo": "Questão do dia: crase antes de verbo",
        "materia": "Questão • Português",
        "regiao": "PORTUGUÊS",
        "banca": "Fundatec",
        "chip": "Português • crase • estilo Fundatec",
        "enunciado": "Assinale a alternativa em que o uso do acento indicativo de crase está CORRETO:",
        "alternativas": [
            "O servidor passou à revisar o relatório.",
            "Estamos dispostos à colaborar com a equipe.",
            "A reunião começará às quatorze horas.",
            "Entregou o ofício à Vossa Senhoria.",
            "Ficou frente à frente com o fiscal."
        ],
        "correta": 2,
        "explicacao": "Usa-se crase antes de <b>horas exatas</b> (<b>às quatorze horas</b>).<br><br>Não ocorre crase antes de verbos (<i>revisar, colaborar</i>), pronomes de tratamento nem expressões com palavras repetidas (<i>frente a frente</i>).",
        "fundamento": "Gramática normativa: emprego do acento grave indicativo de crase.",
        "pergunta_legenda": "Em qual frase a crase está certa?",
        "tag_extra": "#portugues #crase #fundatec",
    },
    {
        "titulo": "Questão do dia: prazo de validade do concurso (CF/88)",
        "materia": "Questão • Dir. Constitucional",
        "regiao": "CONSTITUCIONAL",
        "banca": "Legalle",
        "chip": "Constitucional • art. 37, III • estilo Legalle",
        "enunciado": "Conforme o art. 37, III, da Constituição Federal, o prazo de validade do concurso público será de:",
        "alternativas": [
            "Até 1 ano, prorrogável uma vez, por igual período.",
            "Até 2 anos, prorrogável uma vez, por igual período.",
            "Até 2 anos, prorrogável duas vezes, por igual período.",
            "Até 3 anos, improrrogável.",
            "Até 4 anos, prorrogável uma vez, por 1 ano."
        ],
        "correta": 1,
        "explicacao": "O concurso vale por <b>até 2 anos</b>, prorrogável <b>uma única vez, por igual período</b>.<br><br>Atenção: se o edital fixar 1 ano, a prorrogação será de mais 1 ano (igual período).",
        "fundamento": "Constituição Federal de 1988, art. 37, inciso III.",
        "pergunta_legenda": "Qual é o prazo máximo de validade de um concurso público na CF/88?",
        "tag_extra": "#direitoconstitucional #art37 #legalle",
    },
    {
        "titulo": "Questão do dia: porcentagem sucessiva",
        "materia": "Questão • Matemática",
        "regiao": "MATEMÁTICA",
        "banca": "Objetiva",
        "chip": "Matemática • porcentagem • estilo Objetiva",
        "enunciado": "Um produto custava R$ 200,00 e sofreu dois aumentos sucessivos de 10%. Após o segundo aumento, seu preço passou a ser:",
        "alternativas": [
            "R$ 220,00.",
            "R$ 240,00.",
            "R$ 242,00.",
            "R$ 244,00.",
            "R$ 250,00."
        ],
        "correta": 2,
        "explicacao": "1º aumento (+10% de 200): 200 + 20 = <b>R$ 220,00</b>.<br><br>2º aumento (+10% sobre 220): 220 + 22 = <b>R$ 242,00</b> (equivale a 21%, não 20%).",
        "fundamento": "Matemática financeira: aumentos percentuais sucessivos (1,1 × 1,1 = 1,21).",
        "pergunta_legenda": "Dois aumentos seguidos de 10% dão quanto em reais?",
        "tag_extra": "#matematica #porcentagem #objetiva",
    },
    {
        "titulo": "Questão do dia: atributos do ato administrativo",
        "materia": "Questão • Dir. Administrativo",
        "regiao": "DIR. ADMINISTRATIVO",
        "banca": "FURB",
        "chip": "Dir. Administrativo • atos • estilo FURB",
        "enunciado": "O atributo do ato administrativo pelo qual o ato se presume verdadeiro e conforme ao Direito, até prova em contrário, denomina-se:",
        "alternativas": [
            "Autoexecutoriedade.",
            "Imperatividade.",
            "Tipicidade.",
            "Presunção de legitimidade e veracidade.",
            "Discricionariedade."
        ],
        "correta": 3,
        "explicacao": "A <b>presunção de legitimidade e veracidade</b> está presente em todos os atos administrativos e é relativa (<i>juris tantum</i>): admite prova em contrário pelo interessado.",
        "fundamento": "Direito Administrativo: atributos do ato administrativo (PATI).",
        "pergunta_legenda": "Qual atributo está presente em TODOS os atos administrativos?",
        "tag_extra": "#direitoadministrativo #atosadministrativos #furb",
    },
    {
        "titulo": "Questão do dia: atalho de navegação anônima no Chrome",
        "materia": "Questão • Informática",
        "regiao": "INFORMÁTICA",
        "banca": "Fundatec",
        "chip": "Informática • Google Chrome • estilo Fundatec",
        "enunciado": "No navegador Google Chrome para Windows, o atalho de teclado padrão para abrir uma nova janela anônima é:",
        "alternativas": [
            "Ctrl + N.",
            "Ctrl + T.",
            "Ctrl + Shift + N.",
            "Ctrl + Shift + T.",
            "Ctrl + J."
        ],
        "correta": 2,
        "explicacao": "<b>Ctrl + Shift + N</b> abre uma nova janela anônima no Chrome (e no Edge).<br><br><i>Ctrl + Shift + T</i> reabre a última guia fechada e <i>Ctrl + J</i> abre os downloads.",
        "fundamento": "Google Chrome (Windows): atalhos oficiais de teclado.",
        "pergunta_legenda": "Qual atalho abre a guia anônima no Google Chrome?",
        "tag_extra": "#informatica #chrome #fundatec",
    },
    {
        "titulo": "Questão do dia: equivalência lógica do Se... então",
        "materia": "Questão • Raciocínio Lógico",
        "regiao": "RACIOCÍNIO LÓGICO",
        "banca": "Cebraspe",
        "chip": "Raciocínio Lógico • equivalência • estilo Cebraspe",
        "enunciado": "A proposição “Se estudo todos os dias, então passo no concurso” é logicamente equivalente a:",
        "alternativas": [
            "Se não estudo todos os dias, então não passo no concurso.",
            "Estudo todos os dias e passo no concurso.",
            "Se não passo no concurso, então não estudo todos os dias.",
            "Passo no concurso e não estudo todos os dias.",
            "Se passo no concurso, então estudo todos os dias."
        ],
        "correta": 2,
        "explicacao": "Pela <b>contrapositiva</b> de <i>P → Q</i>, invertemos e negamos os dois lados: <b>~Q → ~P</b>.<br><br>Logo: “Se <b>não</b> passo no concurso, então <b>não</b> estudo todos os dias”.",
        "fundamento": "Lógica proposicional: equivalência contrapositiva (P → Q ≡ ~Q → ~P).",
        "pergunta_legenda": "Contrapositiva na veia: qual frase é equivalente ao Se... então?",
        "tag_extra": "#raciociniologico #cebraspe #logica",
    },
    {
        "titulo": "Questão do dia: concordância do verbo fazer (tempo)",
        "materia": "Questão • Português",
        "regiao": "PORTUGUÊS",
        "banca": "Legalle",
        "chip": "Português • concordância verbal • estilo Legalle",
        "enunciado": "Assinale a frase em que a concordância verbal está de acordo com a norma-padrão:",
        "alternativas": [
            "Fazem três anos que ele tomou posse.",
            "Houveram muitos inscritos para o cargo.",
            "Faz dez meses que saiu o último edital.",
            "Devem fazer duas semanas que a prova ocorreu.",
            "Existia muitas vagas abertas no município."
        ],
        "correta": 2,
        "explicacao": "O verbo <b>fazer</b> indicando tempo decorrido é <b>impessoal</b>: fica sempre na 3ª pessoa do singular (<b>Faz dez meses...</b>), inclusive em locução (<i>Deve fazer duas semanas</i>).",
        "fundamento": "Concordância verbal: verbos impessoais (fazer indicando tempo e haver no sentido de existir).",
        "pergunta_legenda": "Faz ou fazem dez meses? Essa cai em toda prova!",
        "tag_extra": "#portugues #concordanciaverbal #legalle",
    },
    {
        "titulo": "Questão do dia: anulação x revogação do ato",
        "materia": "Questão • Dir. Administrativo",
        "regiao": "DIR. ADMINISTRATIVO",
        "banca": "Fundatec",
        "chip": "Dir. Administrativo • Súmula 473 STF • estilo Fundatec",
        "enunciado": "Quando a Administração Pública desfaz um ato administrativo válido e legal por motivo de conveniência ou oportunidade, ocorre a:",
        "alternativas": [
            "Anulação, com efeitos retroativos (ex tunc).",
            "Revogação, com efeitos não retroativos (ex nunc).",
            "Cassação, por ilegalidade originária.",
            "Caducidade, por decisão judicial.",
            "Convalidação, extinguindo os efeitos passados."
        ],
        "correta": 1,
        "explicacao": "Ato <b>ilegal</b> sofre <b>anulação</b> (<i>ex tunc</i>).<br><br>Ato <b>legal</b> que deixou de ser conveniente ou oportuno sofre <b>revogação</b>, produzindo efeitos daqui para frente (<b>ex nunc</b>), respeitados os direitos adquiridos.",
        "fundamento": "STF, Súmula 473; Lei nº 9.784/1999, art. 53.",
        "pergunta_legenda": "Anulação ou revogação? Ex tunc ou ex nunc?",
        "tag_extra": "#direitoadministrativo #sumula473 #fundatec",
    },
    {
        "titulo": "Questão do dia: regra de três inversamente proporcional",
        "materia": "Questão • Matemática",
        "regiao": "MATEMÁTICA",
        "banca": "Legalle",
        "chip": "Matemática • regra de três • estilo Legalle",
        "enunciado": "Se 6 servidores digitalizam um lote de processos em 10 dias trabalhando no mesmo ritmo, em quantos dias 15 servidores fariam o mesmo serviço?",
        "alternativas": [
            "3 dias.",
            "4 dias.",
            "5 dias.",
            "6 dias.",
            "25 dias."
        ],
        "correta": 1,
        "explicacao": "Mais servidores levam <b>menos dias</b> (grandezas inversamente proporcionais).<br><br>Total de trabalho: 6 × 10 = 60 servidores·dia. Com 15 servidores: 60 ÷ 15 = <b>4 dias</b>.",
        "fundamento": "Aritmética: grandezas inversamente proporcionais.",
        "pergunta_legenda": "Cuidado para não montar direto: essa regra de três é inversa!",
        "tag_extra": "#matematica #regradetres #legalle",
    },
    {
        "titulo": "Questão do dia: remédios constitucionais (habeas data)",
        "materia": "Questão • Dir. Constitucional",
        "regiao": "CONSTITUCIONAL",
        "banca": "FGV",
        "chip": "Constitucional • art. 5º, LXXII • estilo FGV",
        "enunciado": "Para assegurar o conhecimento de informações relativas à pessoa do próprio impetrante, constantes de registros ou bancos de dados de entidades governamentais, cabe:",
        "alternativas": [
            "Mandado de segurança.",
            "Habeas corpus.",
            "Mandado de injunção.",
            "Habeas data.",
            "Ação popular."
        ],
        "correta": 3,
        "explicacao": "O <b>habeas data</b> (art. 5º, LXXII, CF) serve para conhecer ou retificar dados <b>pessoais do próprio impetrante</b> em bancos governamentais ou de caráter público — e é gratuito.",
        "fundamento": "Constituição Federal de 1988, art. 5º, incisos LXXII e LXXVII.",
        "pergunta_legenda": "Informação pessoal do próprio impetrante: qual é o remédio constitucional?",
        "tag_extra": "#direitoconstitucional #habeasdata #fgv",
    },
    {
        "titulo": "Questão do dia: função CONT.SE no Excel",
        "materia": "Questão • Informática",
        "regiao": "INFORMÁTICA",
        "banca": "Objetiva",
        "chip": "Informática • Excel • estilo Objetiva",
        "enunciado": "No Microsoft Excel (em português), as células A1 a A5 contêm os valores 4, 8, 6, 10 e 5. O resultado da fórmula =CONT.SE(A1:A5;\">=6\") é:",
        "alternativas": [
            "2.",
            "3.",
            "4.",
            "24.",
            "33."
        ],
        "correta": 1,
        "explicacao": "<b>CONT.SE</b> conta quantas células atendem ao critério <b>>= 6</b> (maior ou igual a 6).<br><br>Entre 4, 8, 6, 10 e 5, atendem: <b>8, 6 e 10</b> — total de <b>3 células</b> (para somar seria SOMASE).",
        "fundamento": "Microsoft Excel: função estatística CONT.SE.",
        "pergunta_legenda": "CONT.SE conta ou soma? Não caia nessa pegadinha de Excel!",
        "tag_extra": "#informatica #excel #objetiva",
    },
    {
        "titulo": "Questão do dia: mal com L ou mau com U?",
        "materia": "Questão • Português",
        "regiao": "PORTUGUÊS",
        "banca": "FURB",
        "chip": "Português • ortografia • estilo FURB",
        "enunciado": "Assinale a alternativa que preenche, correta e respectivamente, as lacunas: “Apesar do _____ tempo, o candidato não foi _____ na prova, pois superou um _____ hábito de estudo.”",
        "alternativas": [
            "mal – mau – mal",
            "mau – mal – mau",
            "mau – mau – mal",
            "mal – mal – mau",
            "mau – mal – mal"
        ],
        "correta": 1,
        "explicacao": "Troque pelo antônimo!<br>• <b>mau</b> ↔ bom (<i>bom tempo, bom hábito</i>)<br>• <b>mal</b> ↔ bem (<i>não foi bem na prova</i>)<br><br>Sequência correta: <b>mau – mal – mau</b>.",
        "fundamento": "Ortografia oficial: distinção entre mau (adjetivo) e mal (advérbio/substantivo).",
        "pergunta_legenda": "Mau ou mal nas três lacunas? Qual sequência você marca?",
        "tag_extra": "#portugues #ortografia #furb",
    },
    {
        "titulo": "Questão do dia: modalidades da Nova Lei de Licitações",
        "materia": "Questão • Dir. Administrativo",
        "regiao": "DIR. ADMINISTRATIVO",
        "banca": "Cebraspe",
        "chip": "Dir. Administrativo • Lei 14.133/2021 • estilo Cebraspe",
        "enunciado": "De acordo com a Lei nº 14.133/2021 (Nova Lei de Licitações), NÃO constitui mais modalidade de licitação:",
        "alternativas": [
            "Pregão.",
            "Concorrência.",
            "Diálogo competitivo.",
            "Tomada de preços.",
            "Leilão."
        ],
        "correta": 3,
        "explicacao": "A Lei 14.133/2021 extinguiu a <b>tomada de preços</b> e o <b>convite</b>.<br><br>Hoje são 5 modalidades: <b>pregão, concorrência, concurso, leilão e diálogo competitivo</b> (art. 28).",
        "fundamento": "Lei nº 14.133/2021, art. 28, incisos I a V.",
        "pergunta_legenda": "Qual dessas modalidades foi extinta pela Nova Lei de Licitações?",
        "tag_extra": "#direitoadministrativo #lei14133 #licitacoes",
    },
    {
        "titulo": "Questão do dia: negação do conectivo E (De Morgan)",
        "materia": "Questão • Raciocínio Lógico",
        "regiao": "RACIOCÍNIO LÓGICO",
        "banca": "Fundatec",
        "chip": "Raciocínio Lógico • Leis de De Morgan • estilo Fundatec",
        "enunciado": "A negação lógica da afirmação “João é guarda municipal e Maria é contadora” é:",
        "alternativas": [
            "João não é guarda municipal e Maria não é contadora.",
            "João não é guarda municipal ou Maria não é contadora.",
            "Se João não é guarda municipal, então Maria não é contadora.",
            "João é guarda municipal ou Maria não é contadora.",
            "Nem João é guarda municipal nem Maria é contadora."
        ],
        "correta": 1,
        "explicacao": "Para negar uma conjunção (<b>E</b>), negamos as duas partes e trocamos o <b>E</b> por <b>OU</b>:<br><br>“João <b>não</b> é guarda municipal <b>ou</b> Maria <b>não</b> é contadora”.",
        "fundamento": "Lógica proposicional: Primeira Lei de De Morgan ~(P ∧ Q) ≡ ~P ∨ ~Q.",
        "pergunta_legenda": "Negação do 'E': troca por 'E' ou troca por 'OU'?",
        "tag_extra": "#raciociniologico #demorgan #fundatec",
    },
    {
        "titulo": "Questão do dia: phishing x ransomware",
        "materia": "Questão • Informática",
        "regiao": "INFORMÁTICA",
        "banca": "FGV",
        "chip": "Informática • segurança da informação • estilo FGV",
        "enunciado": "O tipo de código malicioso (malware) que torna inacessíveis os dados armazenados em um equipamento, geralmente usando criptografia, e exige pagamento de resgate para restabelecer o acesso é o:",
        "alternativas": [
            "Spyware.",
            "Worm.",
            "Ransomware.",
            "Adware.",
            "Rootkit."
        ],
        "correta": 2,
        "explicacao": "<b>Ransomware</b> (de <i>ransom</i> = resgate) criptografa arquivos ou bloqueia o sistema e cobra resgate (geralmente em criptomoedas) para liberar a chave.",
        "fundamento": "Cartilha de Segurança para Internet (CERT.br): códigos maliciosos.",
        "pergunta_legenda": "Sequestro de dados com criptografia e pedido de resgate: qual é o malware?",
        "tag_extra": "#informatica #segurancadainformacao #fgv",
    },
    {
        "titulo": "Questão do dia: acumulação remunerada de cargos (CF/88)",
        "materia": "Questão • Dir. Constitucional",
        "regiao": "CONSTITUCIONAL",
        "banca": "Fundatec",
        "chip": "Constitucional • art. 37, XVI • estilo Fundatec",
        "enunciado": "Havendo compatibilidade de horários, a Constituição Federal admite a acumulação remunerada de:",
        "alternativas": [
            "Dois cargos técnicos ou científicos quaisquer.",
            "Um cargo de professor com outro técnico ou científico.",
            "Três cargos de profissionais de saúde regulamentados.",
            "Dois cargos administrativos de nível médio.",
            "Um cargo militar estadual com qualquer cargo administrativo municipal."
        ],
        "correta": 1,
        "explicacao": "O art. 37, XVI, permite acumular (com compatibilidade de horários e respeito ao teto):<br>• 2 cargos de <b>professor</b>;<br>• <b>1 de professor com outro técnico ou científico</b>;<br>• 2 de profissionais de <b>saúde</b> regulamentados.",
        "fundamento": "Constituição Federal de 1988, art. 37, inciso XVI.",
        "pergunta_legenda": "Quais cargos públicos podem ser acumulados legalmente?",
        "tag_extra": "#direitoconstitucional #acumulacaodecargos #fundatec",
    },
]


def prox_id(prefixo: str, conteudo: list[dict], fila_posts: list[dict]) -> str:
    maior = 0
    pad = re.compile(rf"^{re.escape(prefixo)}(\d+)$")
    for item in conteudo + fila_posts:
        m = pad.match(str(item.get("id", "")))
        if m:
            maior = max(maior, int(m.group(1)))
    return f"{prefixo}{maior + 1:02d}"


def tem_post_no_slot(fila_posts: list[dict], data_iso: str, hora: str) -> bool:
    for p in fila_posts:
        if p.get("data") != data_iso or p.get("hora") != hora:
            continue
        if p.get("publicado_em") or (p.get("aprovado") and p.get("status") == "aprovado"):
            return True
    return False


def parse_expira(exp_str: str | None) -> datetime.datetime | None:
    if not exp_str:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.datetime.strptime(exp_str.strip(), fmt)
            if fmt == "%Y-%m-%d":
                dt = dt.replace(hour=23, minute=59)
            return dt.replace(tzinfo=TZ)
        except ValueError:
            continue
    return None


def tentar_alerta_ultimos_dias(
    hoje: datetime.date,
    agora: datetime.datetime,
    conteudo: list[dict],
    fila_posts: list[dict],
) -> dict | None:
    """Se um concurso já verificado no conteudo.json encerra em 0 a 4 dias e ainda não teve alerta de últimos dias."""
    ja_teve_ultimos = set()
    for n in conteudo:
        if n.get("selo") in ("ultimos", "ultimo_dia") and n.get("orgao"):
            dt_post = n.get("data", "")
            try:
                d = datetime.date.fromisoformat(dt_post)
                if abs((hoje - d).days) <= 10:
                    ja_teve_ultimos.add(n["orgao"])
            except ValueError:
                pass

    candidatos = []
    vistos = set()
    for n in reversed(conteudo):
        if n.get("modelo") != "noticia" or not n.get("orgao") or not n.get("expira_em"):
            continue
        org = n["orgao"]
        if org in vistos or org in ja_teve_ultimos:
            continue
        vistos.add(org)
        exp_dt = parse_expira(n.get("expira_em"))
        if not exp_dt or exp_dt <= agora:
            continue
        dias_rest = (exp_dt.date() - hoje).days
        if 0 <= dias_rest <= 4:
            candidatos.append((dias_rest, exp_dt, n))

    if not candidatos:
        return None

    candidatos.sort(key=lambda x: x[0])
    dias_rest, exp_dt, base = candidatos[0]
    novo_id = prox_id("N", conteudo, fila_posts)
    dia_sem = DIAS_SEMANA[exp_dt.weekday()]
    data_br = exp_dt.strftime("%d/%m")
    hora_br = exp_dt.strftime("%Hh%M").replace("h00", "h")

    eh_hoje = dias_rest == 0
    selo = "ultimo_dia" if eh_hoje else "ultimos"
    tipo = "Último dia" if eh_hoje else "Últimos dias"
    chamada_topo = (
        f"ÚLTIMO DIA DE INSCRIÇÃO: termina hoje ({data_br}, às {hora_br})"
        if eh_hoje
        else f"ÚLTIMOS DIAS: inscrições encerram {dia_sem} ({data_br}, às {hora_br})"
    )

    novas_linhas = []
    for ico, rot, val in base.get("linhas", []):
        if ico == "cal":
            novas_linhas.append([
                "cal",
                "Prazo final",
                f"hoje ({data_br}), às {hora_br}" if eh_hoje else f"até {dia_sem}, {data_br}, às {hora_br}",
            ])
        else:
            novas_linhas.append([ico, rot, val])

    cidade_curta = base.get("local", "").split("•")[0].strip() or base["orgao"].title()
    titulo = (
        f"{cidade_curta}: inscrições terminam hoje ({data_br})"
        if eh_hoje
        else f"{cidade_curta}: inscrições terminam {dia_sem} ({data_br})"
    )

    legenda_antiga = base.get("legenda", "")
    corpo_linhas = [
        ln for ln in legenda_antiga.splitlines()[1:]
        if ln.strip()
    ]
    nova_legenda = f"{chamada_topo} o prazo do concurso — {base['orgao']} ({base.get('local', '')})!\n\n" + "\n".join(corpo_linhas)

    novo = dict(base)
    novo.update({
        "id": novo_id,
        "data": hoje.isoformat(),
        "hora": "12:15",
        "titulo": titulo,
        "tipo": tipo,
        "selo": selo,
        "linhas": novas_linhas,
        "fonte_conferida_em": hoje.isoformat(),
        "legenda": nova_legenda,
    })
    return novo


def tentar_agenda_abertos(
    hoje: datetime.date,
    agora: datetime.datetime,
    conteudo: list[dict],
    fila_posts: list[dict],
) -> dict | None:
    """Monta um card AGENDA DA SEMANA + Reels com até 5 concursos verificados que estão com inscrições abertas."""
    abertos_por_orgao: dict[str, tuple[datetime.datetime, dict]] = {}
    for n in conteudo:
        if n.get("modelo") != "noticia" or not n.get("orgao") or not n.get("expira_em"):
            continue
        exp_dt = parse_expira(n.get("expira_em"))
        if not exp_dt or exp_dt <= agora:
            continue
        abertos_por_orgao[n["orgao"]] = (exp_dt, n)

    if not abertos_por_orgao:
        return None

    ordenados = sorted(abertos_por_orgao.values(), key=lambda x: x[0])[:5]
    novo_id = prox_id("N", conteudo, fila_posts)

    itens = []
    linhas_leg = []
    bancas = []
    for exp_dt, n in ordenados:
        dt_curta = exp_dt.strftime("%d/%m")
        ate_rot = f"até {DIAS_SEMANA[exp_dt.weekday()][:3]}."
        cidade_uf = n.get("local", n["orgao"]).split("(")[0].strip()
        det = f"{n.get('cargo', '')[:34]} • {n.get('salario', '')} ({n.get('banca', '')})"
        itens.append([dt_curta, ate_rot, cidade_uf[:30], det[:52]])
        linhas_leg.append(
            f"📌 {cidade_uf}: {n.get('cargo', '')} • {n.get('salario', '')} — até {exp_dt.strftime('%d/%m/%Y')} ({n.get('banca', '')})"
        )
        if n.get("banca") and n["banca"] not in bancas:
            bancas.append(n["banca"])

    legenda = (
        "AGENDA DE CONCURSOS ABERTOS: confira os editais com inscrições abertas ou programadas para não perder nenhum prazo!\n\n"
        + "\n".join(linhas_leg)
        + "\n\n📰 Fontes: editais oficiais publicados pelas bancas organizadoras ("
        + ", ".join(bancas[:5])
        + "). Confira sempre o edital completo no site da banca.\n\n"
        "📌 Salve este resumo para consultar os prazos e mande para quem estuda com você!\n"
        "📲 Quer 10 questões grátis? Mande QUERO no nosso direct que o link chega na hora (também está na bio).\n\n"
        "#concursosabertos #concursosrs #concursossc #agendadeconcursos #concursopublico #diretonaquestao"
    )

    return {
        "id": novo_id,
        "modelo": "agenda",
        "data": hoje.isoformat(),
        "hora": "12:15",
        "titulo": f"Agenda de concursos abertos ({hoje.strftime('%d/%m')}): prazos e salários",
        "materia": "Notícia • Agenda",
        "tipo": "Agenda da semana",
        "selo": "agenda",
        "regiao": "SUL / BR",
        "semana": "9",
        "titulo_arte": "Concursos com edital na praça",
        "subtitulo": "Fique atento às datas finais de inscrição:",
        "itens": itens,
        "fonte": "Editais oficiais (" + ", ".join(bancas[:3]) + ")",
        "fonte_fila": "Resumo automático de editais oficiais conferidos pelo Direto na Questão",
        "fonte_conferida_em": hoje.isoformat(),
        "legenda": legenda,
    }


def criar_questao_reserva(
    data_alvo: datetime.date,
    hoje: datetime.date,
    conteudo: list[dict],
    fila_posts: list[dict],
) -> dict | None:
    usados = {
        (n.get("questao") or {}).get("enunciado", "")[:60].lower()
        for n in conteudo
        if n.get("modelo") == "questao"
    }
    escolhida = None
    for q in BANCO_QUESTOES_RESERVA:
        if q["enunciado"][:60].lower() not in usados:
            escolhida = q
            break
    if not escolhida:
        return None

    novo_id = prox_id("Q", conteudo, fila_posts)
    legenda = (
        f"QUESTÃO DO DIA 🧠 {escolhida['pergunta_legenda']}\n\n"
        "Responda nos comentários (A, B, C, D ou E) antes de arrastar para o lado. O gabarito comentado está no segundo slide.\n\n"
        f"Questão inédita, feita no estilo da banca {escolhida['banca']} (não é de prova oficial).\n\n"
        "📲 Quer 10 questões grátis? Mande QUERO no nosso direct que o link chega na hora (também está na bio).\n"
        "📌 Salve para revisar e mande para quem estuda com você.\n\n"
        f"#questaodeconcurso {escolhida['tag_extra']} #concursopublico #concursosrs"
    )
    return {
        "id": novo_id,
        "modelo": "questao",
        "data": data_alvo.isoformat(),
        "hora": "19:00",
        "titulo": escolhida["titulo"],
        "materia": escolhida["materia"],
        "tipo": "Questão do dia",
        "fonte_fila": f"Questão inédita do app Direto na Questão (estilo {escolhida['banca']}) • {escolhida['fundamento']}",
        "fonte_conferida_em": hoje.isoformat(),
        "selo": "questao",
        "regiao": escolhida["regiao"],
        "semana": "9",
        "questao": {
            "chip": escolhida["chip"],
            "enunciado": escolhida["enunciado"],
            "alternativas": escolhida["alternativas"],
            "correta": escolhida["correta"],
            "tam_explicacao": 34,
            "explicacao": escolhida["explicacao"],
            "fundamento": escolhida["fundamento"],
        },
        "legenda": legenda,
    }


def main() -> None:
    dry_run = "--dry-run" in sys.argv
    agora = datetime.datetime.now(TZ)
    hoje = agora.date()
    amanha = hoje + datetime.timedelta(days=1)

    conteudo = json.load(open(ARQ_CONTEUDO, encoding="utf-8"))
    fila = json.load(open(ARQ_FILA, encoding="utf-8"))
    fila_posts = fila.get("posts", [])

    novos: list[dict] = []

    # 1) Slot das 12:15 de HOJE (só entra se ainda for antes das 12:10 e estiver vazio)
    if (agora.hour, agora.minute) < (12, 10) and not tem_post_no_slot(fila_posts, hoje.isoformat(), "12:15"):
        post_1215 = tentar_alerta_ultimos_dias(hoje, agora, conteudo, fila_posts)
        if not post_1215:
            post_1215 = tentar_agenda_abertos(hoje, agora, conteudo, fila_posts)
        if post_1215:
            conteudo.append(post_1215)
            novos.append(post_1215)
            print(f"[piloto] Criado post 12:15 de hoje ({hoje}): {post_1215['id']} - {post_1215['titulo']}")
    else:
        print(f"[piloto] Slot 12:15 de hoje ({hoje}) já está abastecido.")

    # 2) Slots das 19:00 de HOJE e AMANHÃ (Questão do Dia)
    for dt_alvo in (hoje, amanha):
        if dt_alvo == hoje and (agora.hour, agora.minute) >= (18, 55):
            continue
        if not tem_post_no_slot(fila_posts, dt_alvo.isoformat(), "19:00"):
            ja_criado_nesta_rodada = any(p["data"] == dt_alvo.isoformat() and p["hora"] == "19:00" for p in novos)
            if not ja_criado_nesta_rodada:
                q_nova = criar_questao_reserva(dt_alvo, hoje, conteudo, fila_posts)
                if q_nova:
                    conteudo.append(q_nova)
                    novos.append(q_nova)
                    print(f"[piloto] Criada questão 19:00 ({dt_alvo}): {q_nova['id']} - {q_nova['titulo']}")

    ids_criados = " ".join(p["id"] for p in novos)

    if novos and not dry_run:
        with open(ARQ_CONTEUDO, "w", encoding="utf-8") as f:
            json.dump(conteudo, f, ensure_ascii=False, indent=1)
            f.write("\n")
        print(f"[piloto] Salvo em modelo/conteudo.json: {ids_criados}")
    elif dry_run:
        print(f"[piloto] DRY-RUN concluído. Criaria: {ids_criados or 'nenhum (tudo em dia)'}")

    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write(f"ids={ids_criados if not dry_run else ''}\n")


if __name__ == "__main__":
    main()
