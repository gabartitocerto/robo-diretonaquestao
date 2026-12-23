"""Piloto automático 100% na nuvem (GitHub Actions) — @diretonaquestao.

Roda 100% nos servidores do GitHub (sem depender de nenhum computador ligado), todo dia às 10:00 (Brasília):
  1) Garante as notícias das 12:15 de HOJE e de AMANHÃ na fila.json:
     a) Alerta de ÚLTIMOS DIAS / ÚLTIMO DIA (0 a 3 dias antes do encerramento) de editais abertos;
     b) Descoberta automática de novos Concursos Públicos abertos (prioridade RS e SC) direto nos portais
        oficiais da Objetiva Concursos e do Instituto Legalle, baixando e lendo o PDF oficial do Edital
        de Abertura (via pypdf) para extrair salários, escolaridade, prazo, taxa e data da prova;
     c) Resumo AGENDA DA SEMANA com os concursos abertos conferidos (quando não houver edital inédito no dia).
  2) Garante as Questões do Dia das 19:00 de HOJE e de AMANHÃ na fila.json (entrando automaticamente
     assim que o estoque atual terminar após 07/01/2027).
"""
from __future__ import annotations

import datetime
import html as html_mod
import io
import json
import os
import re
import sys
import unicodedata
import urllib.request
from zoneinfo import ZoneInfo

try:
    from pypdf import PdfReader
except Exception:
    PdfReader = None

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

from modelo import fiscal

ARQ_CONTEUDO = os.path.join(AQUI, "conteudo.json")
ARQ_FILA = os.path.join(RAIZ, "fila.json")
TZ = ZoneInfo("America/Sao_Paulo")
DIAS_SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def normalizar(txt: str) -> str:
    s = unicodedata.normalize("NFD", txt or "")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def http_bytes(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; DiretoNaQuestaoBot/1.0)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fmt_brl(val: float) -> str:
    inteiro = int(round(val))
    s = f"{inteiro:,}".replace(",", ".")
    return f"R$ {s}"


def fmt_brl_exato(val: float) -> str:
    s = f"{val:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def parse_brl(num_str: str) -> float | None:
    limpo = num_str.strip().replace(".", "").replace(",", ".")
    try:
        return float(limpo)
    except ValueError:
        return None


def extrair_dados_pdf_edital(pdf_bytes: bytes, ano_min: int = 2026) -> dict | None:
    """Lê o texto do PDF oficial do edital e extrai faixa salarial, escolaridades, taxas e data da prova."""
    if PdfReader is None:
        return None
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
    except Exception:
        return None

    paginas_txt = []
    # Lê até as primeiras 25 páginas e as últimas 6 (onde normalmente fica o cronograma/anexo)
    total = len(reader.pages)
    indices = sorted(set(list(range(min(25, total))) + list(range(max(0, total - 6), total))))
    for idx in indices:
        try:
            paginas_txt.append(reader.pages[idx].extract_text() or "")
        except Exception:
            continue
    texto = "\n".join(paginas_txt)
    if len(texto) < 400:
        return None

    # Valores em R$ no edital: separamos taxas típicas (R$ 40..R$ 260) e vencimentos (R$ 1.300..R$ 35.000)
    valores_reais = []
    for m in re.finditer(r"R\$\s*(\d{1,2}\.\d{3},\d{2}|\d{3,4},\d{2})", texto):
        v = parse_brl(m.group(1))
        if v:
            valores_reais.append(v)

    salarios = sorted({round(v, 2) for v in valores_reais if 1350.0 <= v <= 35000.0})
    if not salarios:
        return None

    if len(salarios) == 1:
        sal_str = fmt_brl_exato(salarios[0])
        rotulo_sal = "Vencimento<br>básico"
        tam_sal = 70
    else:
        sal_str = f"{fmt_brl(min(salarios))} a {fmt_brl(max(salarios))}"
        rotulo_sal = "Vencimentos<br>no edital"
        tam_sal = 52

    # Taxas de inscrição: busca perto de "taxa" / "inscrição"
    taxas = set()
    for m in re.finditer(r"(?:taxa|inscri[çc][ãa]o|valores)[\s\S]{0,260}", texto, flags=re.IGNORECASE):
        trecho = m.group(0)
        for mv in re.finditer(r"R\$\s*(\d{2,3},\d{2})", trecho):
            tv = parse_brl(mv.group(1))
            if tv and 30.0 <= tv <= 280.0:
                taxas.add(round(tv, 2))
    if taxas:
        ordenadas = sorted(taxas)
        if len(ordenadas) == 1:
            taxa_str = fmt_brl_exato(ordenadas[0])
        elif len(ordenadas) == 2:
            taxa_str = f"{fmt_brl_exato(ordenadas[0])} e {fmt_brl_exato(ordenadas[1])}"
        else:
            taxa_str = f"de {fmt_brl(ordenadas[0])} a {fmt_brl(ordenadas[-1])}"
    else:
        taxa_str = "conforme cargo no edital"

    # Escolaridades mencionadas
    tnorm = normalizar(texto)
    niveis = []
    if "ensino fundamental" in tnorm or "nivel fundamental" in tnorm:
        niveis.append("FUNDAMENTAL")
    if "ensino medio" in tnorm or "nivel medio" in tnorm:
        niveis.append("MÉDIO")
    if "curso tecnico" in tnorm or "nivel tecnico" in tnorm or "ensino tecnico" in tnorm:
        niveis.append("TÉCNICO")
    if "ensino superior" in tnorm or "nivel superior" in tnorm:
        niveis.append("SUPERIOR")
    if not niveis:
        niveis = ["CONFIRA ESCOLARIDADES NO EDITAL"]

    # Data da prova objetiva
    prova_str = "cronograma no edital"
    padroes_prova = [
        r"(?:aplica[çc][ãa]o da prova|prova\s+(?:te[óo]rico-)?objetiva|realiza[çc][ãa]o da prova)[^\n\d]{0,70}(\d{2}/\d{2}/202[6-8])",
        r"(\d{2}/\d{2}/202[6-8])[^\n]{0,60}(?:aplica[çc][ãa]o da prova|prova\s+(?:te[óo]rico-)?objetiva)",
    ]
    for pat in padroes_prova:
        mp = re.search(pat, texto, flags=re.IGNORECASE)
        if mp:
            d_str = mp.group(1)
            prova_str = d_str
            break
    if prova_str == "cronograma no edital":
        # Tenta formato DD/MM/AA no cronograma (ex.: 24/01/27)
        mp2 = re.search(
            r"(?:aplica[çc][ãa]o da prova[^\n\d]{0,60})(\d{2}/\d{2}/2[6-8])\b",
            texto,
            flags=re.IGNORECASE,
        )
        if mp2:
            d_curta = mp2.group(1)
            prova_str = d_curta[:6] + "20" + d_curta[6:]

    return {
        "salario": sal_str,
        "rotulo_salario": rotulo_sal,
        "tam_salario": tam_sal,
        "taxa": taxa_str,
        "niveis": niveis,
        "prova": prova_str,
    }


def encurtar_sem_preposicao(texto: str, limite: int = 36) -> str:
    t = re.sub(r"\s+", " ", texto).strip()
    if len(t) <= limite:
        return t
    palavras = t.split()
    out = []
    for p in palavras:
        cand = " ".join(out + [p])
        if len(cand) > limite:
            break
        out.append(p)
    while out and fiscal.PREPOSICOES_FINAIS_TRUNCADAS.search(out[-1]):
        out.pop()
    return " ".join(out) if out else t[:limite].strip()


def formatar_entidade_limpa(entidade: str, uf: str = "RS") -> tuple[str, str]:
    """Extrai (orgao_arte_ate_36_chars, nome_curto_titulo) sem cortar palavras no meio."""
    limpo = re.sub(r"\s+", " ", entidade).strip()
    # Caso "SIGLA - Nome por extenso..."
    m_sigla = re.match(r"^([A-ZÀ-Ú0-9/\-]{2,12})\s+-\s+(.+)$", limpo)
    sigla = m_sigla.group(1).strip() if m_sigla else ""
    resto = m_sigla.group(2).strip() if m_sigla else limpo

    # Tenta achar cidade no final ("... de Cachoeirinha", "... de São Leopoldo")
    m_cid = re.search(
        r"\b(?:[Mm]unic[íi]pio|[Pp]refeitura(?: [Mm]unicipal)?|[Cc][âa]mara(?: [Mm]unicipal)?(?: de [Vv]ereadores)?|"
        r"[Pp]revid[êe]ncia[^,]{0,65}?|[Ss]ervidores[^,]{0,45}?|[Ss]a[úu]de|[Hh]ospitalar[^,]{0,45}?|"
        r"[Aa]utarquia[^,]{0,35}?|[Gg]uarda[^,]{0,25}?)\s+de\s+"
        r"([A-ZÀ-Ú][A-Za-zÀ-ú'\-]+(?:\s+(?:de|da|do|das|dos|e)?\s*[A-ZÀ-Ú][A-Za-zÀ-ú'\-]+){0,3})$",
        limpo,
    )
    cidade = m_cid.group(1).strip() if m_cid else ""

    norm = fiscal.normalizar(limpo)
    if "municipio de " in norm or "prefeitura" in norm:
        cid = cidade or re.sub(r"(?i)^.*?(?:munic[íi]pio|prefeitura(?: municipal)?)\s+de\s+", "", limpo).strip()
        orgao = encurtar_sem_preposicao(f"PREFEITURA DE {cid.upper()}", 36)
        return orgao, f"{cid}/{uf}" if uf and uf != "BR" else cid
    if "camara" in norm:
        cid = cidade or re.sub(r"(?i)^.*?c[âa]mara(?: municipal)?(?: de vereadores)?\s+de\s+", "", limpo).strip()
        orgao = encurtar_sem_preposicao(f"CÂMARA DE {cid.upper()}", 36)
        return orgao, f"Câmara de {cid}/{uf}" if uf and uf != "BR" else f"Câmara de {cid}"
    if "previdencia" in norm and cidade:
        rot = f"{sigla.upper()} • {cidade.upper()}" if sigla else f"PREVIDÊNCIA DE {cidade.upper()}"
        curto = f"{sigla.upper()} {cidade}/{uf}" if sigla else f"Previdência de {cidade}/{uf}"
        return encurtar_sem_preposicao(rot, 36), curto
    if sigla and cidade:
        return encurtar_sem_preposicao(f"{sigla.upper()} • {cidade.upper()}", 36), f"{sigla} de {cidade}/{uf}"
    if sigla:
        sig_base = sigla.split("/")[0]
        return encurtar_sem_preposicao(f"{sigla.upper()} • {uf}", 36), f"{sig_base}/{uf}" if uf != "BR" else sig_base
    if cidade:
        return encurtar_sem_preposicao(f"{resto.split()[0].upper()} DE {cidade.upper()}", 36), f"{cidade}/{uf}"

    orgao_fb = encurtar_sem_preposicao(limpo.upper(), 36)
    curto_fb = encurtar_sem_preposicao(limpo, 28)
    return orgao_fb, curto_fb


def historico_para_fiscal(conteudo: list[dict], fila_posts: list[dict], novos_rodada: list[dict]) -> list[dict]:
    por_id = {n["id"]: n for n in conteudo if n.get("id")}
    hist: list[dict] = []
    vistos = set()
    for p in fila_posts:
        pid = p.get("id")
        if pid:
            vistos.add(pid)
        hist.append({**por_id.get(pid, {}), **p})
    for n in conteudo:
        pid = n.get("id")
        if pid and pid not in vistos:
            hist.append({**n, "status": "aprovado"})
    for nv in novos_rodada:
        hist.append({**nv, "status": "em_lote"})
    return hist


def descobrir_edital_objetiva(
    data_post: datetime.date,
    agora: datetime.datetime,
    conteudo: list[dict],
    fila_posts: list[dict],
    historico: list[dict],
) -> dict | None:
    """Busca Concursos Públicos abertos no portal oficial da Objetiva Concursos (priorizando RS e SC)."""
    if PdfReader is None:
        return None
    try:
        raw = http_bytes("https://concursos.objetivas.com.br/index/abertos/")
        html = raw.decode("latin1", errors="ignore")
    except Exception as exc:
        print("[piloto] Aviso ao ler Objetiva:", exc)
        return None

    achados = []
    for m in re.finditer(r'href="/informacoes/(\d+)/"[^>]*>([\s\S]*?)</a>', html, flags=re.IGNORECASE):
        cid = m.group(1)
        tit = re.sub(r"<[^>]+>", " ", m.group(2))
        tit = html_mod.unescape(re.sub(r"\s+", " ", tit)).strip()
        if not tit or "Mais Informa" in tit or "Inscri" in tit:
            continue
        # Ex.: "VITÓRIA DAS MISSÕES/RS - Município - Concurso Público 01/2026"
        mm = re.match(r"^([^/]+)/([A-Z]{2})\s*-\s*([^-]+)-\s*(Concurso P[úu]blico.*)$", tit, flags=re.IGNORECASE)
        if not mm:
            continue
        cidade = mm.group(1).strip().title()
        uf = mm.group(2).upper().strip()
        entidade_tipo = mm.group(3).strip()
        edital_nome = mm.group(4).strip()
        prioridade = 0 if uf == "RS" else (1 if uf in ("SC", "PR") else 2)
        achados.append((prioridade, cid, cidade, uf, entidade_tipo, edital_nome))

    achados.sort(key=lambda x: x[0])

    for _, cid, cidade, uf, entidade_tipo, edital_nome in achados:
        if fiscal.avaliar_post(
            {"titulo": f"{cidade}/{uf}: concurso aberto", "local": f"{cidade} • {uf}", "legenda": f"Concurso em {cidade}/{uf} " + "x" * 80},
            historico,
            data_post,
        )[0] is False:
            continue
        try:
            det_html = http_bytes(f"https://concursos.objetivas.com.br/informacoes/{cid}/").decode("utf-8", errors="ignore")
        except Exception:
            continue

        m_ins = re.search(
            r"Inscri(?:ç|&ccedil;|.)*(?:õ|&otilde;|.)*es:\s*(\d{2}/\d{2}/202\d)(?:\s+\d{2}:\d{2})?\s+a\s+(\d{2}/\d{2}/202\d)(?:\s+(\d{2}:\d{2}))?",
            det_html,
            flags=re.IGNORECASE,
        )
        if not m_ins:
            continue
        fim_br = m_ins.group(2)
        fim_hora = m_ins.group(3) or "23:59"
        fim_dt = datetime.datetime.strptime(f"{fim_br} {fim_hora}", "%d/%m/%Y %H:%M").replace(tzinfo=TZ)
        if fim_dt <= agora or fim_dt.date() <= data_post:
            continue

        # Acha link do PDF do Edital de Abertura
        m_pdf = re.search(
            r'data-astv="[^"]*Abertura[^"]*"[\s\S]{0,220}?href="(https://[^"]+\.pdf)"',
            det_html,
            flags=re.IGNORECASE,
        )
        if not m_pdf:
            continue
        try:
            pdf_bytes = http_bytes(m_pdf.group(1), timeout=25)
        except Exception:
            continue

        info = extrair_dados_pdf_edital(pdf_bytes)
        if not info:
            continue

        novo_id = prox_id("N", conteudo, fila_posts)
        orgao_upper = (
            f"PREFEITURA DE {cidade.upper()}"
            if "munic" in normalizar(entidade_tipo)
            else f"{entidade_tipo.upper()} DE {cidade.upper()}"
        )
        niveis_txt = ", ".join(info["niveis"])
        faixa = f"NÍVEL {niveis_txt} • ESTATUTÁRIO"
        cargo_txt = "Vários cargos no edital"
        m_esp = re.search(r"\(([^)]+)\)", edital_nome)
        if m_esp:
            cargo_txt = m_esp.group(1).strip().title()

        materia = f"Notícia • {uf}" if uf in ("RS", "SC") else "Notícia • Nacional"
        regiao = uf if uf in ("RS", "SC") else "BR"
        num_ed = (re.search(r"(\d{2,3}/202\d)", edital_nome) or [None, "01/2026"])[1]

        legenda = (
            f"INSCRIÇÕES ABERTAS: {orgao_upper.title()}/{uf} está com concurso público aberto!\n\n"
            f"🏛️ Órgão: {orgao_upper.title()} ({cidade}/{uf})\n"
            f"🎓 Escolaridades no edital: {niveis_txt.title()}\n"
            f"💰 Remunerações no edital: {info['salario']}\n"
            f"🗓️ Inscrições: até {fim_br} (às {fim_hora}), pelo site da Objetiva Concursos\n"
            f"💳 Taxa de inscrição: {info['taxa']}\n"
            f"📝 Prova objetiva prevista: {info['prova']}\n\n"
            f"📰 Fonte: Edital de Abertura ({edital_nome}), publicado oficialmente no portal da Objetiva Concursos (concursos.objetivas.com.br/informacoes/{cid}/). Leia o edital completo antes de se inscrever.\n\n"
            f"📌 Salve para conferir os cargos e mande para quem estuda para concursos em {uf}!\n"
            "📲 Quer 10 questões grátis? Mande QUERO no nosso direct que o link chega na hora (também está na bio).\n\n"
            f"#concursos{uf.lower()} #objetivaconcursos #concursoprefeitura #concursopublico #inscricoesabertas"
        )

        candidato = {
            "id": novo_id,
            "modelo": "noticia",
            "data": data_post.isoformat(),
            "hora": "12:15",
            "expira_em": fim_dt.strftime("%Y-%m-%d %H:%M"),
            "titulo": f"{cidade}/{uf}: concurso aberto com salários de {info['salario']}",
            "materia": materia,
            "tipo": "Inscrições abertas",
            "selo": "abertas",
            "regiao": regiao,
            "orgao": encurtar_sem_preposicao(orgao_upper, 36),
            "local": f"{cidade} • {uf}",
            "cargo": cargo_txt,
            "tam_cargo": 68 if len(cargo_txt) <= 24 else 58,
            "rotulo_salario": info["rotulo_salario"],
            "salario": info["salario"],
            "tam_salario": info["tam_salario"],
            "faixa": faixa[:52],
            "tam_faixa": 29,
            "tam_linha": 35,
            "linhas": [
                ["cal", "Inscrições", f"até {fim_br}, às {fim_hora}"],
                ["taxa", "Taxa de inscrição", info["taxa"]],
                ["prova", "Prova objetiva", info["prova"]],
            ],
            "banca": "Objetiva",
            "fonte": f"Edital {num_ed} (objetivas.com.br)",
            "fonte_fila": f"{edital_nome} – {orgao_upper}/{uf} • Objetiva Concursos",
            "fonte_conferida_em": datetime.datetime.now(TZ).date().isoformat(),
            "semana": "9",
            "legenda": legenda,
        }
        if fiscal.avaliar_post(candidato, historico, data_post)[0]:
            return candidato
    return None


def descobrir_edital_legalle(
    data_post: datetime.date,
    agora: datetime.datetime,
    conteudo: list[dict],
    fila_posts: list[dict],
    historico: list[dict],
) -> dict | None:
    """Busca Concursos Públicos abertos no portal oficial do Instituto Legalle."""
    if PdfReader is None:
        return None
    try:
        html = http_bytes("https://portal.institutolegalle.org.br/edital/index/abertos").decode("utf-8", errors="ignore")
    except Exception as exc:
        print("[piloto] Aviso ao ler Legalle:", exc)
        return None

    blocos = html.split("https://portal.institutolegalle.org.br/edital/ver/")
    for idx in range(1, min(len(blocos), 14)):
        vid = blocos[idx].split('"')[0].strip()
        if not vid.isdigit():
            continue
        ctx = re.sub(r"<[^>]+>", " ", blocos[idx - 1][-700:] + " " + blocos[idx][:550])
        ctx = html_mod.unescape(re.sub(r"\s+", " ", ctx)).strip()
        if "Concurso Público" not in ctx or "Inscrições Abertas" not in ctx:
            continue
        m_ate = re.search(r"Até:\s*(\d{2}/\d{2}/202\d)\s+às\s+(\d{2}:\d{2})", ctx)
        m_ent = re.search(r"Concurso Público\s*-\s*([^\s]+)\s+(.+?)\s+Período de Inscrição", ctx)
        if not m_ate or not m_ent:
            continue
        num_ed = m_ent.group(1).strip()
        entidade = m_ent.group(2).strip()
        fim_br, fim_hora = m_ate.group(1), m_ate.group(2)
        fim_dt = datetime.datetime.strptime(f"{fim_br} {fim_hora}", "%d/%m/%Y %H:%M").replace(tzinfo=TZ)
        if fim_dt <= agora or fim_dt.date() <= data_post:
            continue

        orgao_upper, nome_curto = formatar_entidade_limpa(entidade, "RS")
        previa = {
            "titulo": f"{nome_curto}: concurso aberto",
            "orgao": orgao_upper,
            "local": f"{nome_curto.split('/')[0]} • RS",
            "legenda": f"INSCRIÇÕES ABERTAS: {entidade} portal.institutolegalle.org.br/edital/ver/{vid} " + ("x" * 60),
        }
        if not fiscal.avaliar_post(previa, historico, data_post)[0]:
            continue

        try:
            ver_html = http_bytes(f"https://portal.institutolegalle.org.br/edital/ver/{vid}").decode("utf-8", errors="ignore")
        except Exception:
            continue
        pdfs = [
            u for u in re.findall(r'href="(https://institutolegalle\.org\.br/arquivo\.php\?file=edital/[^"]+\.pdf)"', ver_html)
        ]
        if not pdfs:
            continue
        try:
            pdf_bytes = http_bytes(pdfs[0], timeout=25)
        except Exception:
            continue

        info = extrair_dados_pdf_edital(pdf_bytes)
        if not info:
            continue

        novo_id = prox_id("N", conteudo, fila_posts)
        niveis_txt = ", ".join(info["niveis"])
        local_curto = nome_curto.split("/")[0].replace("Câmara de ", "").strip()

        legenda = (
            f"INSCRIÇÕES ABERTAS: {entidade} abriu concurso público organizado pelo Instituto Legalle!\n\n"
            f"🏛️ Órgão: {entidade}\n"
            f"🎓 Escolaridades no edital: {niveis_txt.title()}\n"
            f"💰 Remunerações no edital: {info['salario']}\n"
            f"🗓️ Inscrições: até {fim_br}, às {fim_hora}, no site do Instituto Legalle\n"
            f"💳 Taxa de inscrição: {info['taxa']}\n"
            f"📝 Prova objetiva prevista: {info['prova']}\n\n"
            f"📰 Fonte: Edital do Concurso Público {num_ed} ({entidade}), publicado no portal oficial do Instituto Legalle (portal.institutolegalle.org.br/edital/ver/{vid}). Leia o edital antes de se inscrever.\n\n"
            "📌 Salve para conferir os detalhes e mande para quem estuda para concursos na Região Sul!\n"
            "📲 Quer 10 questões grátis? Mande QUERO no nosso direct que o link chega na hora (também está na bio).\n\n"
            "#concursosrs #legalle #concursopublico #inscricoesabertas #diretonaquestao"
        )

        candidato = {
            "id": novo_id,
            "modelo": "noticia",
            "data": data_post.isoformat(),
            "hora": "12:15",
            "expira_em": fim_dt.strftime("%Y-%m-%d %H:%M"),
            "titulo": f"{nome_curto}: concurso aberto com salários de {info['salario']}",
            "materia": "Notícia • RS",
            "tipo": "Inscrições abertas",
            "selo": "abertas",
            "regiao": "RS",
            "orgao": orgao_upper,
            "local": f"{local_curto} • RS",
            "cargo": "Vários cargos no edital",
            "tam_cargo": 64,
            "rotulo_salario": info["rotulo_salario"],
            "salario": info["salario"],
            "tam_salario": info["tam_salario"],
            "faixa": f"NÍVEL {niveis_txt} • ESTATUTÁRIO"[:52],
            "tam_faixa": 29,
            "tam_linha": 35,
            "linhas": [
                ["cal", "Inscrições", f"até {fim_br}, às {fim_hora}"],
                ["taxa", "Taxa de inscrição", info["taxa"]],
                ["prova", "Prova objetiva", info["prova"]],
            ],
            "banca": "Legalle",
            "fonte": f"Concurso {num_ed} (institutolegalle.org.br)",
            "fonte_fila": f"Concurso Público {num_ed} – {entidade} • Instituto Legalle",
            "fonte_conferida_em": datetime.datetime.now(TZ).date().isoformat(),
            "semana": "9",
            "legenda": legenda,
        }
        if fiscal.avaliar_post(candidato, historico, data_post)[0]:
            return candidato
    return None


BANCAS_PCI = [
    ("Fundatec", r"\bfundatec\b"),
    ("FCC", r"\bfunda[çc][ãa]o carlos chagas\b|\bfcc\b"),
    ("FGV", r"\bfunda[çc][ãa]o getulio vargas\b|\bfgv\b"),
    ("Cebraspe", r"\bcebraspe\b|\bcespe\b"),
    ("Legalle", r"\blegalle\b"),
    ("Objetiva", r"\bobjetiva concursos\b"),
    ("FURB", r"\bfurb\b"),
    ("Vunesp", r"\bvunesp\b"),
    ("Cesgranrio", r"\bcesgranrio\b"),
    ("IBADE", r"\bibade\b"),
    ("IBFC", r"\bibfc\b"),
    ("AOCP", r"\baocp\b"),
    ("FAFIPA", r"\bfafipa\b"),
    ("Quadrix", r"\bquadrix\b"),
]


def descobrir_edital_pci(
    data_post: datetime.date,
    agora: datetime.datetime,
    conteudo: list[dict],
    fila_posts: list[dict],
    historico: list[dict],
    preferir_nacional: bool = False,
) -> dict | None:
    """Descobre concursos públicos abertos no RS, Nacional e Sul (SC/PR) via PCI Concursos."""
    fontes = [
        ("BR", "https://www.pciconcursos.com.br/concursos/nacional/"),
        ("SUL", "https://www.pciconcursos.com.br/concursos/sul/"),
    ]
    if not preferir_nacional:
        fontes.reverse()

    opcoes: list[tuple[int, str, str, str, str, str, str]] = []
    for escopo, url_lista in fontes:
        try:
            html = http_bytes(url_lista, timeout=20).decode("utf-8", errors="ignore")
        except Exception as exc:
            print(f"[piloto] Aviso ao ler PCI ({escopo}):", exc)
            continue

        for bloco in html.split('<div class="ca"')[1:]:
            m_link = re.search(r'href="(https://www\.pciconcursos\.com\.br/noticias/[^"]+)"[^>]*title="([^"]+)"[^>]*>([^<]+)</a>', bloco)
            m_uf = re.search(r'<div class="cc">([^<]*)</div>', bloco)
            m_cd = re.search(r'<div class="cd">([\s\S]*?)</div>', bloco)
            m_ce = re.search(r'<div class="ce">([\s\S]*?)</div>', bloco)
            if not (m_link and m_cd and m_ce):
                continue

            link_not, tit_not, nome_orgao = m_link.group(1), html_mod.unescape(m_link.group(2)).strip(), html_mod.unescape(m_link.group(3)).strip()
            uf = html_mod.unescape(m_uf.group(1) if m_uf else "").replace("\xa0", "").strip().upper() or "BR"
            if escopo == "SUL" and uf not in ("RS", "SC", "PR"):
                continue

            tnorm = normalizar(tit_not + " " + nome_orgao)
            # Filtra seleções irrelevantes para o público principal
            if any(p in tnorm for p in ("jovem aprendiz", "estagio", "estagiario", "professor visitante", "professor substituto")):
                continue
            eh_concurso_efetivo = "concurso" in tnorm

            m_prazo = re.search(r"(\d{2}/\d{2}/202\d)", m_ce.group(1))
            if not m_prazo:
                continue
            fim_br = m_prazo.group(1)
            fim_dt = datetime.datetime.strptime(f"{fim_br} 23:59", "%d/%m/%Y %H:%M").replace(tzinfo=TZ)
            if fim_dt <= agora or (fim_dt.date() - data_post).days < 2:
                continue

            cd_partes = [html_mod.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in m_cd.group(1).split("<br>")]
            cd_partes = [x for x in cd_partes if x]
            vagas_sal = cd_partes[0] if cd_partes else ""
            m_sal = re.search(r"R\$\s*(\d{1,2}\.\d{3},\d{2}|\d{3,4},\d{2})", vagas_sal)
            if not m_sal:
                continue

            # Ordem de prioridade: RS Concurso Efetivo (0) / Nacional Efetivo (0 ou 1) / RS Seletivo grande (2) / SC-PR Efetivo (3)
            if preferir_nacional and uf == "BR" and eh_concurso_efetivo:
                prio = 0
            elif uf == "RS" and eh_concurso_efetivo:
                prio = 1
            elif uf == "BR" and eh_concurso_efetivo:
                prio = 2
            elif uf == "RS":
                prio = 3
            elif uf in ("SC", "PR") and eh_concurso_efetivo:
                prio = 4
            else:
                continue

            opcoes.append((prio, uf, link_not, tit_not, nome_orgao, m_cd.group(1), fim_br))

    opcoes.sort(key=lambda x: x[0])

    for _, uf, link_not, tit_not, nome_orgao, cd_raw, fim_br in opcoes[:24]:
        orgao_upper, nome_curto = formatar_entidade_limpa(nome_orgao, uf)
        previa = {
            "titulo": f"{nome_curto}: {tit_not[:40]}",
            "orgao": orgao_upper,
            "local": f"{nome_curto.split('/')[0]} • {uf}",
            "legenda": f"{tit_not} {link_not} " + ("x" * 80),
        }
        if not fiscal.avaliar_post(previa, historico, data_post)[0]:
            continue

        try:
            art_html = http_bytes(link_not, timeout=20).decode("utf-8", errors="ignore")
        except Exception:
            continue
        art_txt = html_mod.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", art_html)))

        cd_partes = [html_mod.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in cd_raw.split("<br>")]
        cd_partes = [x for x in cd_partes if x]
        vagas_sal = cd_partes[0] if cd_partes else ""
        cargo_card = cd_partes[1] if len(cd_partes) >= 2 else "Vários cargos no edital"
        nivel_card = cd_partes[2].upper() if len(cd_partes) >= 3 else "CONFIRA NO EDITAL"

        m_sal = re.search(r"R\$\s*(\d{1,2}\.\d{3},\d{2}|\d{3,4},\d{2})", vagas_sal)
        val_sal = parse_brl(m_sal.group(1)) if m_sal else None
        if not val_sal or val_sal < 1400:
            continue
        sal_str = f"até {fmt_brl_exato(val_sal)}" if "até" in vagas_sal.lower() else fmt_brl_exato(val_sal)
        tam_sal = 56 if len(sal_str) > 12 else 68

        m_vagas = re.search(r"(\d+(?:\.\d+)?)\s*vagas?", vagas_sal, flags=re.IGNORECASE)
        vagas_txt = f"{m_vagas.group(1)} vagas" if m_vagas else "Vagas + CR"

        banca_nome = "Comissão / Edital"
        for b_rot, b_pat in BANCAS_PCI:
            if re.search(b_pat, art_txt, flags=re.IGNORECASE):
                banca_nome = b_rot
                break

        taxa_str = "conforme edital"
        m_tx = re.search(r"taxa[^.]{0,90}?(R\$\s*\d{2,3},\d{2}(?:\s*(?:a|ou|e)\s*R\$\s*\d{2,3},\d{2})?)", art_txt, flags=re.IGNORECASE)
        if m_tx:
            taxa_str = m_tx.group(1).strip()

        prova_str = "cronograma no edital"
        m_pv = re.search(r"prova[^.]{0,90}?(\d{1,2}\s+de\s+[a-zç]+\s+de\s+202[6-8]|\d{2}/\d{2}/202[6-8])", art_txt, flags=re.IGNORECASE)
        if m_pv:
            prova_str = m_pv.group(1).strip()

        novo_id = prox_id("N", conteudo, fila_posts)
        fim_dt = datetime.datetime.strptime(f"{fim_br} 23:59", "%d/%m/%Y %H:%M").replace(tzinfo=TZ)
        regiao = uf if uf in ("RS", "SC", "PR") else "BR"
        materia = f"Notícia • {uf}" if uf in ("RS", "SC", "PR") else "Notícia • Nacional"
        local_esq = nome_curto.split("/")[0].replace("Câmara de ", "").strip()
        local_arte = f"{local_esq} • {uf}" if uf != "BR" else "Brasil • Nacional"
        cargo_arte = encurtar_sem_preposicao(f"{vagas_txt} • {cargo_card}" if cargo_card != "Vários cargos" else f"{vagas_txt} no edital", 32)
        slug_pci = link_not.rstrip("/").rsplit("/", 1)[-1]

        legenda = (
            f"INSCRIÇÕES ABERTAS: {tit_not}!\n\n"
            f"🏛️ Órgão: {nome_orgao}\n"
            f"🎯 Oportunidades: {vagas_txt} ({cargo_card})\n"
            f"🎓 Escolaridade: {nivel_card.title()}\n"
            f"💰 Remuneração: {sal_str}\n"
            f"🗓️ Inscrições: até {fim_br}\n"
            f"💳 Taxa: {taxa_str}\n"
            f"📝 Prova prevista: {prova_str}\n\n"
            f"📰 Fonte: Edital oficial divulgado pela organizadora ({banca_nome}) — resumo em pciconcursos.com.br/noticias/{slug_pci}. Confira sempre o edital completo antes de se inscrever.\n\n"
            f"📌 Salve para não perder o prazo e mande para quem estuda para concursos!\n"
            "📲 Quer 10 questões grátis? Mande QUERO no nosso direct que o link chega na hora (também está na bio).\n\n"
            f"#concursos{uf.lower() if uf != 'BR' else 'publicos'} #concursopublico #editalaberto #diretonaquestao"
        )

        candidato = {
            "id": novo_id,
            "modelo": "noticia",
            "data": data_post.isoformat(),
            "hora": "12:15",
            "expira_em": fim_dt.strftime("%Y-%m-%d %H:%M"),
            "titulo": f"{nome_curto}: {vagas_txt} com salários de {sal_str}",
            "materia": materia,
            "tipo": "Inscrições abertas",
            "selo": "abertas",
            "regiao": regiao,
            "orgao": orgao_upper,
            "local": local_arte,
            "cargo": cargo_arte,
            "tam_cargo": 64 if len(cargo_arte) <= 22 else 54,
            "rotulo_salario": "Remuneração<br>no edital",
            "salario": sal_str,
            "tam_salario": tam_sal,
            "faixa": f"NÍVEL {nivel_card[:36]} • EDITAL ABERTO"[:52],
            "tam_faixa": 28,
            "tam_linha": 34,
            "linhas": [
                ["cal", "Inscrições", f"até {fim_br}"],
                ["taxa", "Taxa de inscrição", taxa_str[:34]],
                ["prova", "Prova objetiva", prova_str[:34]],
            ],
            "banca": banca_nome,
            "fonte": "Edital oficial (pciconcursos.com.br)",
            "fonte_fila": f"{tit_not} • {banca_nome}",
            "fonte_conferida_em": datetime.datetime.now(TZ).date().isoformat(),
            "semana": "9",
            "legenda": legenda,
        }
        if fiscal.avaliar_post(candidato, historico, data_post)[0]:
            return candidato
    return None


# Banco reserva de questões 100% inéditas e revisadas (entra em ação automaticamente após 07/01/2027)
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
    {
        "titulo": "Questão do dia: regência do verbo assistir",
        "materia": "Questão • Português",
        "regiao": "PORTUGUÊS",
        "banca": "Objetiva",
        "chip": "Português • regência verbal • estilo Objetiva",
        "enunciado": "Na norma-padrão, o verbo “assistir” no sentido de “ver, presenciar” é transitivo indireto e exige a preposição “a”. Assinale a frase CORRETA:",
        "alternativas": [
            "Assistimos o documentário sobre a cidade.",
            "Os candidatos assistiram à aula de revisão.",
            "Ela assistiu os jogos pela televisão.",
            "O público assistiu o debate atentamente.",
            "Todos assistiram um grande espetáculo."
        ],
        "correta": 1,
        "explicacao": "No sentido de <b>ver/presenciar</b>, quem assiste, assiste <b>A</b> alguma coisa: <i>assistir a + a aula</i> = <b>assistiram à aula</b>.",
        "fundamento": "Gramática normativa: regência do verbo assistir.",
        "pergunta_legenda": "Assistir o jogo ou assistir ao jogo? Qual está certa?",
        "tag_extra": "#portugues #regenciaverbal #objetiva",
    },
    {
        "titulo": "Questão do dia: poderes administrativos (poder disciplinar)",
        "materia": "Questão • Dir. Administrativo",
        "regiao": "DIR. ADMINISTRATIVO",
        "banca": "Legalle",
        "chip": "Dir. Administrativo • poderes • estilo Legalle",
        "enunciado": "A aplicação de penalidade a um servidor público efetivo após regular processo administrativo decorre diretamente do exercício do poder:",
        "alternativas": [
            "De polícia.",
            "Regulamentar.",
            "Disciplinar.",
            "Legislativo.",
            "Judiciário."
        ],
        "correta": 2,
        "explicacao": "O <b>poder disciplinar</b> alcança quem tem <b>vínculo específico</b> com a Administração (como servidores públicos).<br><br>Já multar um particular sem vínculo especial é <i>poder de polícia</i>.",
        "fundamento": "Direito Administrativo: poder disciplinar x poder de polícia.",
        "pergunta_legenda": "Punir servidor público é poder disciplinar ou poder de polícia?",
        "tag_extra": "#direitoadministrativo #poderesadministrativos #legalle",
    },
    {
        "titulo": "Questão do dia: probabilidade simples com bolas",
        "materia": "Questão • Matemática",
        "regiao": "MATEMÁTICA",
        "banca": "FURB",
        "chip": "Matemática • probabilidade • estilo FURB",
        "enunciado": "Uma urna contém 5 fichas azuis, 4 fichas verdes e 3 fichas amarelas. Sorteando-se uma ficha ao acaso, a probabilidade de ela NÃO ser azul é:",
        "alternativas": [
            "5/12.",
            "1/3.",
            "7/12.",
            "3/4.",
            "5/7."
        ],
        "correta": 2,
        "explicacao": "Total de fichas: 5 + 4 + 3 = <b>12 fichas</b>.<br><br>Fichas que <b>não são azuis</b> (verdes + amarelas): 4 + 3 = <b>7</b>. Logo, a probabilidade é <b>7/12</b>.",
        "fundamento": "Probabilidade clássica: casos favoráveis ÷ casos possíveis.",
        "pergunta_legenda": "Qual a chance de NÃO sair ficha azul?",
        "tag_extra": "#matematica #probabilidade #furb",
    },
    {
        "titulo": "Questão do dia: crimes inafiançáveis e imprescritíveis",
        "materia": "Questão • Dir. Constitucional",
        "regiao": "CONSTITUCIONAL",
        "banca": "Cebraspe",
        "chip": "Constitucional • art. 5º, XLII e XLIV • estilo Cebraspe",
        "enunciado": "Na Constituição Federal de 1988, são crimes simultaneamente INAFIANÇÁVEIS e IMPRESCRITÍVEIS:",
        "alternativas": [
            "Tortura e tráfico ilícito de entorpecentes.",
            "Terrorismo e crimes hediondos.",
            "Racismo e ação de grupos armados contra a ordem constitucional e o Estado Democrático.",
            "Tortura e racismo.",
            "Crimes hediondos e lavagem de capitais."
        ],
        "correta": 2,
        "explicacao": "Mnemônico <b>RAÇÃO</b> = <b>Ra</b>cismo + <b>Ação</b> de grupos armados (civis ou militares) contra a ordem constitucional e o Estado Democrático: são <b>inafiançáveis e imprescritíveis</b>.<br><br>3TH (Tortura, Tráfico, Terrorismo e Hediondos) são inafiançáveis e <i>insuscetíveis de graça/anistia</i>, mas prescrevem.",
        "fundamento": "Constituição Federal de 1988, art. 5º, incisos XLII, XLIII e XLIV.",
        "pergunta_legenda": "Clássica de prova policial e municipal: quais crimes são imprescritíveis na CF/88?",
        "tag_extra": "#direitoconstitucional #art5 #cebraspe",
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


def tem_post_no_slot(fila_posts: list[dict], novos_rodada: list[dict], data_iso: str, hora: str) -> bool:
    for p in novos_rodada:
        if p.get("data") == data_iso and p.get("hora") == hora:
            return True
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
    data_post: datetime.date,
    agora: datetime.datetime,
    conteudo: list[dict],
    fila_posts: list[dict],
    historico: list[dict],
) -> dict | None:
    candidatos = []
    vistos_chaves: list[set[str]] = []
    for n in reversed(conteudo):
        if n.get("modelo") != "noticia" or not n.get("orgao") or not n.get("expira_em"):
            continue
        # Ignora posts antigos com nome truncado
        if fiscal.verificar_texto_truncado(n):
            continue
        ch_n = fiscal.chaves_topico(n)
        if any(ch_n & v for v in vistos_chaves):
            continue
        vistos_chaves.append(ch_n)
        exp_dt = parse_expira(n.get("expira_em"))
        if not exp_dt or exp_dt <= agora or exp_dt.date() < data_post:
            continue
        dias_rest = (exp_dt.date() - data_post).days
        if 0 <= dias_rest <= 3:
            candidatos.append((dias_rest, exp_dt, n))

    if not candidatos:
        return None

    candidatos.sort(key=lambda x: x[0])
    novo_id = prox_id("N", conteudo, fila_posts)

    for dias_rest, exp_dt, base in candidatos:
        dia_sem = DIAS_SEMANA[exp_dt.weekday()]
        data_br = exp_dt.strftime("%d/%m")
        hora_br = exp_dt.strftime("%Hh%M").replace("h00", "h")

        eh_dia_final = dias_rest == 0
        selo = "ultimo_dia" if eh_dia_final else "ultimos"
        tipo = "Último dia" if eh_dia_final else "Últimos dias"
        chamada_topo = (
            f"ÚLTIMO DIA DE INSCRIÇÃO: termina hoje ({data_br}, às {hora_br})"
            if eh_dia_final
            else f"ÚLTIMOS DIAS: inscrições encerram {dia_sem} ({data_br}, às {hora_br})"
        )

        novas_linhas = []
        for ico, rot, val in base.get("linhas", []):
            if ico == "cal":
                novas_linhas.append([
                    "cal",
                    "Prazo final",
                    f"hoje ({data_br}), às {hora_br}" if eh_dia_final else f"até {dia_sem}, {data_br}, às {hora_br}",
                ])
            else:
                novas_linhas.append([ico, rot, val])

        cidade_curta = base.get("local", "").split("•")[0].strip() or base["orgao"].title()
        titulo = (
            f"{cidade_curta}: inscrições terminam hoje ({data_br})"
            if eh_dia_final
            else f"{cidade_curta}: inscrições terminam {dia_sem} ({data_br})"
        )

        corpo_linhas = [ln for ln in base.get("legenda", "").splitlines()[1:] if ln.strip()]
        nova_legenda = f"{chamada_topo} o prazo do concurso — {base['orgao']} ({base.get('local', '')})!\n\n" + "\n".join(corpo_linhas)

        novo = dict(base)
        novo.update({
            "id": novo_id,
            "data": data_post.isoformat(),
            "hora": "12:15",
            "titulo": titulo,
            "tipo": tipo,
            "selo": selo,
            "linhas": novas_linhas,
            "fonte_conferida_em": datetime.datetime.now(TZ).date().isoformat(),
            "legenda": nova_legenda,
        })
        # Só retorna se o Fiscal Independente aprovar (ex.: >= 5 dias desde a abertura e sem alerta duplicado!)
        if fiscal.avaliar_post(novo, historico, data_post)[0]:
            return novo
    return None


def tentar_agenda_abertos(
    data_post: datetime.date,
    agora: datetime.datetime,
    conteudo: list[dict],
    fila_posts: list[dict],
    historico: list[dict],
) -> dict | None:
    abertos_por_chave: dict[str, tuple[datetime.datetime, dict]] = {}
    for n in conteudo:
        if n.get("modelo") != "noticia" or not n.get("orgao") or not n.get("expira_em"):
            continue
        if fiscal.verificar_texto_truncado(n):
            continue
        exp_dt = parse_expira(n.get("expira_em"))
        if not exp_dt or exp_dt <= agora or exp_dt.date() < data_post:
            continue
        ch = sorted(fiscal.chaves_topico(n))
        chave_unica = ch[0] if ch else n["orgao"]
        abertos_por_chave[chave_unica] = (exp_dt, n)

    if len(abertos_por_chave) < 3:
        return None

    ordenados = sorted(abertos_por_chave.values(), key=lambda x: x[0])[:5]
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

    candidato = {
        "id": novo_id,
        "modelo": "agenda",
        "data": data_post.isoformat(),
        "hora": "12:15",
        "titulo": f"Agenda de concursos abertos ({data_post.strftime('%d/%m')}): prazos e salários",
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
        "fonte_conferida_em": datetime.datetime.now(TZ).date().isoformat(),
        "legenda": legenda,
    }
    return candidato if fiscal.avaliar_post(candidato, historico, data_post)[0] else None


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


def escolher_noticia_1215(
    dt_alvo: datetime.date,
    agora: datetime.datetime,
    conteudo: list[dict],
    fila_posts: list[dict],
    novos_rodada: list[dict],
) -> dict | None:
    historico = historico_para_fiscal(conteudo, fila_posts, novos_rodada)

    # Verifica se as últimas 2 notícias foram regionais (RS/SC) para alternar com Nacional quando houver
    ultimas_noticias = [n for n in conteudo if n.get("modelo") == "noticia"][-2:]
    preferir_nac = len(ultimas_noticias) == 2 and all(n.get("regiao") in ("RS", "SC") for n in ultimas_noticias)

    # 1) Alerta único de encerramento iminente (somente se passar na quarentena de 5 dias do Fiscal!)
    p = tentar_alerta_ultimos_dias(dt_alvo, agora, conteudo, fila_posts, historico)
    if p:
        return p
    # 2) Descoberta automática de concursos inéditos: Objetiva (PDF), Legalle (PDF) e PCI Concursos (RS + Nacional)
    if preferir_nac:
        p = descobrir_edital_pci(dt_alvo, agora, conteudo, fila_posts, historico, preferir_nacional=True)
        if p:
            return p
    p = descobrir_edital_objetiva(dt_alvo, agora, conteudo, fila_posts, historico)
    if p:
        return p
    p = descobrir_edital_legalle(dt_alvo, agora, conteudo, fila_posts, historico)
    if p:
        return p
    p = descobrir_edital_pci(dt_alvo, agora, conteudo, fila_posts, historico, preferir_nacional=preferir_nac)
    if p:
        return p
    # 3) Agenda dos concursos abertos conferidos (respeitando intervalo mínimo de 6 dias do Fiscal)
    return tentar_agenda_abertos(dt_alvo, agora, conteudo, fila_posts, historico)


def main() -> None:
    dry_run = "--dry-run" in sys.argv
    agora = datetime.datetime.now(TZ)
    hoje = agora.date()
    amanha = hoje + datetime.timedelta(days=1)

    conteudo = json.load(open(ARQ_CONTEUDO, encoding="utf-8"))
    fila = json.load(open(ARQ_FILA, encoding="utf-8"))
    fila_posts = fila.get("posts", [])

    novos: list[dict] = []

    # 1) Garante as notícias das 12:15 de HOJE (se antes das 12:10) e de AMANHÃ
    for dt_alvo in (hoje, amanha):
        if dt_alvo == hoje and (agora.hour, agora.minute) >= (12, 10):
            continue
        if not tem_post_no_slot(fila_posts, novos, dt_alvo.isoformat(), "12:15"):
            post_1215 = escolher_noticia_1215(dt_alvo, agora, conteudo, fila_posts, novos)
            if post_1215:
                conteudo.append(post_1215)
                novos.append(post_1215)
                print(f"[piloto] Criado post 12:15 ({dt_alvo}): {post_1215['id']} - {post_1215['titulo']}")
        else:
            print(f"[piloto] Slot 12:15 ({dt_alvo}) já está abastecido.")

    # 2) Garante as Questões do Dia das 19:00 de HOJE (se antes das 18:55) e de AMANHÃ
    for dt_alvo in (hoje, amanha):
        if dt_alvo == hoje and (agora.hour, agora.minute) >= (18, 55):
            continue
        if not tem_post_no_slot(fila_posts, novos, dt_alvo.isoformat(), "19:00"):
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
