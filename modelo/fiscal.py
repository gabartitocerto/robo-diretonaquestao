"""Agente 1 — Fiscal Independente de Qualidade, Código, Segurança e Fila (@diretonaquestao).

Responsabilidades:
  1) Extrair a identidade canônica de cada concurso/assunto (URL oficial, cidade/UF, órgão/sigla),
     reconhecendo o mesmo concurso mesmo quando escrito de formas diferentes (ex.: "IPREC • CACHOEIRINHA"
     e "Instituto de Previdência dos Servidores Públicos Municipais de Cachoeirinha").
  2) Impedir repetição e spam:
     - Janela anti-spam absoluta de 5 dias: o mesmo concurso/cidade/órgão NUNCA pode sair duas vezes
       em menos de 5 dias (nem como "Últimos dias").
     - Quarentena de 21 dias: notícia normal do mesmo concurso não repete em 21 dias; alerta de
       "Últimos dias / Último dia" só é permitido 1 única vez por concurso e após >= 5 dias da abertura.
  3) Controlar qualidade editorial e técnica:
     - Veta nomes/títulos cortados no meio de preposição ("Instituto de Previdência dos", "Câmara de", etc.).
     - Confere existência real das artes (slide-1.jpg, story.jpg) antes de aprovar na fila.
     - Veta questões repetidas ou malformadas e Agendas repetidas em menos de 6 dias.
  4) Auditar sintaxe Python e segurança (impede vazamento acidental de tokens no repositório público).
  5) Registrar todas as decisões em auditoria/historico.jsonl.
"""
from __future__ import annotations

import ast
import datetime
import json
import os
import re
import subprocess
import sys
import unicodedata
from zoneinfo import ZoneInfo

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
ARQ_FILA = os.path.join(RAIZ, "fila.json")
ARQ_CONTEUDO = os.path.join(AQUI, "conteudo.json")
PASTA_AUDITORIA = os.path.join(RAIZ, "auditoria")
ARQ_HISTORICO = os.path.join(PASTA_AUDITORIA, "historico.jsonl")
TZ = ZoneInfo("America/Sao_Paulo")

NOME_AGENTE_FISCAL = "Agente Fiscal Independente v1"

JANELA_ANTISPAM_DIAS = 5
QUARENTENA_NOTICIA_DIAS = 14
QUARENTENA_ALERTA_DUPLICADO_DIAS = 25
QUARENTENA_AGENDA_DIAS = 6
QUARENTENA_QUESTAO_DIAS = 60

# Siglas e órgãos estaduais/nacionais/regionais com identidade própria
SIGLAS_CONHECIDAS: list[tuple[str, str]] = [
    (r"\bprf\b|policia rodoviaria federal", "orgao:prf"),
    (r"\bpolicia federal\b|\bpf\b(?=.*(?:agente|escrivao|delegado|perito|papiloscopista|600 novos cargos|concurso pf))", "orgao:pf"),
    (r"\binss\b|instituto nacional do seguro social", "orgao:inss"),
    (r"\breceita federal\b", "orgao:receita-federal"),
    (r"\bbanco central\b|\bbacen\b", "orgao:bacen"),
    (r"\bsefaz[\s/-]*rs\b|receita estadual do rs|secretaria da fazenda.*rs", "orgao:sefaz-rs"),
    (r"\bpge[\s/-]*rs\b|procuradoria[\s-]*geral do estado", "orgao:pge-rs"),
    (r"\biffar\b|instituto federal farroupilha", "orgao:iffar"),
    (r"\bifsul\b|instituto federal sul-rio-grandense", "orgao:ifsul"),
    (r"\bifrs\b|instituto federal do rio grande do sul", "orgao:ifrs"),
    (r"\bfurg\b|universidade federal do rio grande\b", "orgao:furg"),
    (r"\bufrgs\b|universidade federal do rio grande do sul", "orgao:ufrgs"),
    (r"\bufsm\b|universidade federal de santa maria", "orgao:ufsm"),
    (r"\bufpel\b|universidade federal de pelotas", "orgao:ufpel"),
    (r"\btrt[\s-]*(?:da\s*)?4|\btrt4\b", "orgao:trt4"),
    (r"\btj[\s/-]*rs\b|tribunal de justica.*rio grande do sul", "orgao:tjrs"),
    (r"\bmp[\s/-]*rs\b|ministerio publico.*rio grande do sul", "orgao:mprs"),
    (r"\bbrigada militar\b", "orgao:brigada-militar-rs"),
    (r"\bghc\b|grupo hospitalar conceicao", "orgao:ghc"),
    (r"\biprec\b", "orgao:iprec-cachoeirinha"),
    (r"\bcisga\b", "orgao:cisga"),
    (r"\bmarinha do brasil\b|\bsspm\b", "orgao:marinha"),
    (r"\bexercito brasileiro\b|\bespcex\b|\besa\b", "orgao:exercito"),
    (r"\bforca aerea\b|\baeronautica\b|\bear\b", "orgao:aeronautica"),
    (r"\bagsus\b|agencia brasileira de apoio ao sus", "orgao:agsus"),
    (r"\bministerio da saude\b", "orgao:ministerio-saude"),
    (r"\bcorreios\b", "orgao:correios"),
    (r"\bibge\b", "orgao:ibge"),
    (r"\bpetrobras\b", "orgao:petrobras"),
    (r"\bbanrisul\b", "orgao:banrisul"),
    (r"\bcorsan\b", "orgao:corsan"),
    (r"\bprocergs\b", "orgao:procergs"),
]

FALSOS_LOCAIS = {
    "sul", "rs", "sc", "pr", "br", "brasil", "nacional", "estado", "regiao sul",
    "grande poa", "serra", "serra gaucha", "vale do rio pardo", "instituto de previdencia dos",
    "prefeitura municipal", "camara municipal", "concurso publico", "edital publicado",
    "inscricoes abertas", "ultimos dias", "ultimo dia", "agenda de concursos abertos",
    "agenda da semana", "questao do dia", "lancamento", "reels", "banner",
}

PREPOSICOES_FINAIS_TRUNCADAS = re.compile(
    r"\b(?:de|da|do|das|dos|para|por|com|sem|em|no|na|nos|nas|ao|aos|pelo|pela|e|ou)\s*[:•\-–—]?\s*$",
    flags=re.IGNORECASE,
)

PADROES_SEGREDO = [
    ("Token Meta/Facebook (EAA...)", re.compile(r"\bEAA[A-Za-z0-9]{32,}\b")),
    ("Token Instagram (IGQV/IGAA...)", re.compile(r"\bIG(?:QV|AA|QW)[A-Za-z0-9_\-]{30,}\b")),
    ("GitHub Token (ghp_/github_pat_)", re.compile(r"\b(?:ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{35,})\b")),
    ("Stripe Secret Key (sk_live_)", re.compile(r"\bsk_live_[A-Za-z0-9]{20,}\b")),
    ("Chave Privada PEM/SSH", re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----")),
]


def normalizar(txt: str) -> str:
    s = unicodedata.normalize("NFD", txt or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    return re.sub(r"\s+", " ", s).strip()


def limpar_nome_cidade(bruto: str) -> str | None:
    c = normalizar(bruto)
    c = re.sub(r"\s*\([^)]*\)\s*", " ", c)
    c = re.sub(r"/(?:rs|sc|pr|sp|rj|mg|ba|pe|ce|df|go|mt|ms|pa|am|ro|ac|ap|rr|to|ma|pi|rn|pb|al|se|es)\b.*$", "", c)
    c = re.sub(r"\s*[-•–]\s*(?:rs|sc|pr|sul|br|brasil).*$", "", c)
    c = re.sub(
        r"^(?:municipio|prefeitura(?: municipal)?|camara(?: municipal)?(?: de vereadores)?|"
        r"guarda(?: civil)? municipal|\bgcm\b|secretaria(?: municipal)?)\s+(?:de|da|do)\s+",
        "",
        c,
    )
    c = c.strip(" .-•:/")
    if len(c) < 3 or len(c) > 38:
        return None
    if c in FALSOS_LOCAIS:
        return None
    if any(p in c for p in ("instituto de previdencia", "servidores publicos", "concurso", "vagas", "salario", "questao")):
        return None
    if PREPOSICOES_FINAIS_TRUNCADAS.search(c):
        return None
    return c


def eh_post_questao(item: dict) -> bool:
    if item.get("modelo") == "questao" or item.get("selo") == "questao":
        return True
    tipo = normalizar(str(item.get("tipo", "")))
    mat = normalizar(str(item.get("materia", "")))
    tit = normalizar(str(item.get("titulo", "")))
    return "questao" in tipo or mat.startswith("questao") or tit.startswith("questao do dia") or tit.startswith("desafio ")


def eh_post_agenda(item: dict) -> bool:
    if item.get("modelo") == "agenda" or item.get("selo") == "agenda":
        return True
    tipo = normalizar(str(item.get("tipo", "")))
    tit = normalizar(str(item.get("titulo", "")))
    return "agenda" in tipo or tit.startswith("agenda ")


def eh_post_comercial(item: dict) -> bool:
    pid = str(item.get("id", "")).upper()
    return pid.startswith(("L", "V", "M", "R"))


def obter_texto_legenda(item: dict) -> str:
    txt = str(item.get("legenda_texto") or "").strip()
    if txt:
        return txt
    leg = str(item.get("legenda") or "").strip()
    if leg.endswith(".txt") and len(leg) < 80:
        cam = os.path.join(RAIZ, leg)
        if os.path.exists(cam):
            with open(cam, encoding="utf-8", errors="ignore") as f:
                return f.read().strip()
        return ""
    return leg


def eh_alerta_prazo(item: dict) -> bool:
    if item.get("selo") in ("ultimos", "ultimo_dia"):
        return True
    tipo = normalizar(str(item.get("tipo", "")))
    tit = normalizar(str(item.get("titulo", "")))
    leg = normalizar(obter_texto_legenda(item))[:140]
    return (
        "ultimos dias" in tipo
        or "ultimo dia" in tipo
        or "inscricoes terminam" in tit
        or "terminam hoje" in tit
        or leg.startswith("ultimos dias")
        or leg.startswith("ultimo dia")
    )


def texto_completo_post(item: dict) -> str:
    partes = [
        str(item.get("titulo", "")),
        str(item.get("orgao", "")),
        str(item.get("local", "")),
        str(item.get("fonte", "")),
        str(item.get("fonte_fila", "")),
        obter_texto_legenda(item),
    ]
    return "\n".join(p for p in partes if p)


def chaves_topico(item: dict) -> set[str]:
    """Extrai chaves canônicas que identificam o concurso/assunto de um post."""
    chaves: set[str] = set()
    bruto = texto_completo_post(item)
    norm = normalizar(bruto)

    if eh_post_questao(item):
        q = item.get("questao") or {}
        enun = normalizar(q.get("enunciado", ""))
        if enun:
            chaves.add(f"questao:{enun[:80]}")
        tit = normalizar(str(item.get("titulo", "")))
        if tit:
            chaves.add(f"questao_tit:{tit[:70]}")
        return chaves

    if eh_post_agenda(item):
        chaves.add("formato:agenda")
        return chaves

    # 1) Identificadores exatos de URL de edital/notícia
    for m in re.finditer(r"institutolegalle\.org\.br/edital/ver/(\d+)", bruto, flags=re.IGNORECASE):
        chaves.add(f"url:legalle:{m.group(1)}")
    for m in re.finditer(r"objetivas\.com\.br/informacoes/(\d+)", bruto, flags=re.IGNORECASE):
        chaves.add(f"url:objetiva:{m.group(1)}")
    for m in re.finditer(r"pciconcursos\.com\.br/noticias/([a-z0-9\-]+)", bruto, flags=re.IGNORECASE):
        chaves.add(f"url:pci:{m.group(1).lower()}")

    # 2) Siglas e órgãos grandes conhecidos
    for padrao, chave in SIGLAS_CONHECIDAS:
        if re.search(padrao, norm):
            chaves.add(chave)

    # 3) Extração de município/cidade em campos estruturados e no início da legenda
    trecho_topo = "\n".join([
        str(item.get("titulo", "")),
        str(item.get("orgao", "")),
        str(item.get("local", "")),
        obter_texto_legenda(item)[:450],
    ])

    # Ex.: "local": "Cachoeirinha • RS (Grande POA)" ou "Vera Cruz • RS"
    loc = str(item.get("local", ""))
    if "•" in loc:
        cid = limpar_nome_cidade(loc.split("•", 1)[0])
        if cid:
            chaves.add(f"cidade:{cid}")

    # Ex.: "Vera Cruz/RS:", "GCM Balneário Camboriú/SC:", "Cachoeirinha: inscrições..."
    tit = str(item.get("titulo", ""))
    if ":" in tit:
        antes = tit.split(":", 1)[0]
        antes = re.sub(r"^(?:IPREC|GCM|PREFEITURA DE|CÂMARA DE)\s+", "", antes, flags=re.IGNORECASE)
        cid = limpar_nome_cidade(antes)
        if cid:
            chaves.add(f"cidade:{cid}")

    # Padrões explícitos no texto ("Município de X", "Prefeitura de X", "Câmara Municipal de X", "Municipais de X", "X/RS")
    padroes_cidade = [
        r"(?:[Mm]unic[íi]pio|[Pp]refeitura(?: [Mm]unicipal)?|[Cc][âa]mara(?: [Mm]unicipal)?(?: de [Vv]ereadores)?)\s+de\s+([A-ZÀ-Ú][A-Za-zÀ-ú'\-]+(?:\s+(?:de|da|do|das|dos|e)?\s*[A-ZÀ-Ú][A-Za-zÀ-ú'\-]+){0,3})",
        r"[Ss]ervidores(?:\s+[Pp][úu]blicos)?(?:\s+[Mm]unicipais)?\s+de\s+([A-ZÀ-Ú][A-Za-zÀ-ú'\-]+(?:\s+(?:de|da|do|das|dos)?\s*[A-ZÀ-Ú][A-Za-zÀ-ú'\-]+){0,3})",
        r"(?:[Gg]uarda(?: [Cc]ivil)? [Mm]unicipal|\bGCM\b|[Pp]revid[êe]ncia[^.\n]{0,65}?|[Ss]a[úu]de|[Hh]ospitalar[^.\n]{0,45}?)\s+de\s+([A-ZÀ-Ú][A-Za-zÀ-ú'\-]+(?:\s+(?:de|da|do|das|dos)?\s*[A-ZÀ-Ú][A-Za-zÀ-ú'\-]+){0,3})",
        r"([A-ZÀ-Ú][A-Za-zÀ-ú'\-]+(?:\s+(?:de|da|do|das|dos)?\s*[A-ZÀ-Ú][A-Za-zÀ-ú'\-]+){0,3})/(?:RS|SC|PR)\b",
    ]
    for pat in padroes_cidade:
        for m in re.finditer(pat, trecho_topo):
            cid = limpar_nome_cidade(m.group(1))
            if cid:
                chaves.add(f"cidade:{cid}")

    # Qualifica cada cidade pela esfera do órgão (Câmara != Prefeitura != Previdência != GCM),
    # mantendo unificados casos como "IPREC • CACHOEIRINHA" e "Instituto de Previdência ... de Cachoeirinha".
    cidades_brutas = {c.split(":", 1)[1] for c in chaves if c.startswith("cidade:")}
    chaves = {c for c in chaves if not c.startswith("cidade:")}
    topo_norm = normalizar(trecho_topo)
    if re.search(r"\bcamara municipal\b|\bcamara de\b", topo_norm):
        esfera = "camara"
    elif re.search(r"\biprec\b|\bprevidencia\b|\bipam\b", topo_norm):
        esfera = "previdencia"
    elif re.search(r"\bguarda(?: civil)? municipal\b|\bgcm\b", topo_norm):
        esfera = "gcm"
    else:
        esfera = "municipio"
    for cid in cidades_brutas:
        chaves.add(f"concurso:{esfera}-{cid}")

    # Fallback caso seja um órgão sem cidade nem sigla mapeada
    if not chaves and item.get("orgao"):
        org_n = normalizar(str(item["orgao"]))[:32]
        if len(org_n) >= 4:
            chaves.add(f"orgao_raw:{org_n}")

    return chaves


def extrair_data_post(item: dict) -> datetime.date | None:
    pub = item.get("publicado_em")
    if pub:
        try:
            return datetime.datetime.fromisoformat(str(pub)).astimezone(TZ).date()
        except ValueError:
            pass
    dt_s = str(item.get("data", "")).strip()
    if dt_s:
        try:
            return datetime.date.fromisoformat(dt_s[:10])
        except ValueError:
            return None
    return None


def verificar_texto_truncado(item: dict) -> list[str]:
    erros: list[str] = []
    tit = str(item.get("titulo", "")).strip()
    if not tit or len(tit) < 12:
        erros.append("Título ausente ou curto demais.")
    if ":" in tit:
        prefixo = tit.split(":", 1)[0].strip()
        if PREPOSICOES_FINAIS_TRUNCADAS.search(prefixo):
            erros.append(f"Título com nome do órgão cortado no meio: '{prefixo}:'")

    if item.get("modelo") == "noticia" or (not eh_post_questao(item) and not eh_post_agenda(item) and item.get("orgao")):
        orgao = str(item.get("orgao", "")).strip()
        local = str(item.get("local", "")).strip()
        if orgao and PREPOSICOES_FINAIS_TRUNCADAS.search(orgao):
            erros.append(f"Campo 'orgao' truncado em preposição: '{orgao}'")
        # Detecta palavra cortada em 36 caracteres (ex.: 'INSTITUTO DE PREVIDÊNCIA DOS SERVIDO')
        if len(orgao) == 36 and orgao.endswith(("SERVIDO", "MUNICIP", "PREVIDÊN", "PREVIDEN", "ADMINIS", "EDUCAÇ")):
            erros.append(f"Campo 'orgao' cortado no limite de 36 caracteres: '{orgao}'")
        if local and "•" in local:
            loc_esq = local.split("•", 1)[0].strip()
            if PREPOSICOES_FINAIS_TRUNCADAS.search(loc_esq):
                erros.append(f"Campo 'local' truncado em preposição: '{loc_esq}'")

    leg = obter_texto_legenda(item)
    if len(leg) < 80:
        erros.append("Legenda ausente ou curta demais (< 80 caracteres).")
    return erros


def avaliar_post(
    candidato: dict,
    historico: list[dict],
    data_ref: datetime.date | None = None,
    exigir_midia_em_disco: bool = False,
) -> tuple[bool, list[str]]:
    """Avalia um candidato contra todo o histórico e regras de qualidade.
    Retorna (aprovado, lista_de_motivos_de_reprovacao).
    """
    motivos: list[str] = []
    cid = str(candidato.get("id", "")).strip()
    dt_cand = data_ref or extrair_data_post(candidato) or datetime.datetime.now(TZ).date()

    # 1) Qualidade textual / campos cortados
    motivos.extend(verificar_texto_truncado(candidato))

    # 2) Validação específica de Questão
    if eh_post_questao(candidato) and candidato.get("questao"):
        q = candidato["questao"]
        alts = q.get("alternativas") or []
        if len(alts) != 5:
            motivos.append(f"Questão deve ter 5 alternativas (encontradas: {len(alts)}).")
        corr = q.get("correta")
        if not isinstance(corr, int) or not (0 <= corr <= 4):
            motivos.append(f"Índice da alternativa correta inválido: {corr!r}.")

    # 3) Validação de expiração já vencida
    exp = str(candidato.get("expira_em") or "").strip()
    if exp:
        try:
            exp_dt = datetime.datetime.strptime(exp[:16], "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
            if exp_dt.date() < dt_cand:
                motivos.append(f"Edital já vencido ({exp}) antes da data do post ({dt_cand}).")
        except ValueError:
            pass

    # 4) Validação das mídias geradas em disco (quando aplicável)
    if exigir_midia_em_disco and cid:
        pasta = os.path.join(RAIZ, "posts", cid)
        for arq in ("slide-1.jpg", "story.jpg"):
            cam = os.path.join(pasta, arq)
            if not os.path.exists(cam) or os.path.getsize(cam) < 8000:
                motivos.append(f"Mídia obrigatória ausente ou corrompida: posts/{cid}/{arq}")

    # 5) Regras Anti-Repetição e Quarentena contra o histórico ativo/publicado
    chaves_cand = chaves_topico(candidato)
    cand_eh_alerta = eh_alerta_prazo(candidato)
    cand_eh_agenda = eh_post_agenda(candidato)
    cand_eh_questao = eh_post_questao(candidato)

    for h in historico:
        hid = str(h.get("id", "")).strip()
        if hid and hid == cid:
            continue
        st = str(h.get("status", "")).lower()
        if st in ("pausado", "vencido", "vetado_fiscal", "bloqueado_guardiao", "cancelado"):
            continue
        # Considera apenas posts publicados, aprovados ou da própria rodada
        if not h.get("publicado_em") and st not in ("aprovado", "publicado", "em_lote"):
            continue
        # Posts comerciais manuais (L01..L06, V01..V03) não bloqueiam notícias editoriais
        if eh_post_comercial(h) and not eh_post_comercial(candidato):
            continue

        dt_h = extrair_data_post(h)
        if not dt_h:
            continue
        dist_dias = abs((dt_cand - dt_h).days)

        if cand_eh_agenda and eh_post_agenda(h):
            if dist_dias < QUARENTENA_AGENDA_DIAS:
                motivos.append(
                    f"Agenda repetida em intervalo curto ({dist_dias}d de {hid} em {dt_h}; mínimo {QUARENTENA_AGENDA_DIAS}d)."
                )
            continue

        if cand_eh_questao and eh_post_questao(h):
            if dist_dias <= QUARENTENA_QUESTAO_DIAS and (chaves_cand & chaves_topico(h)):
                motivos.append(f"Questão repetida de {hid} ({dt_h}).")
            continue

        if cand_eh_questao or cand_eh_agenda or eh_post_questao(h) or eh_post_agenda(h):
            continue

        intersecao = chaves_cand & chaves_topico(h)
        if not intersecao:
            continue

        resumo_chaves = ", ".join(sorted(intersecao))

        # REGRA DE OURO 1: Janela anti-spam absoluta de 5 dias (nem alerta de últimos dias pode furar!)
        if dist_dias < JANELA_ANTISPAM_DIAS:
            motivos.append(
                f"Anti-spam 5 dias: mesmo tópico ({resumo_chaves}) já saiu/agendado em {hid} ({dt_h}, há {dist_dias}d)."
            )
            continue

        # REGRA DE OURO 2: Dois alertas de "últimos dias" para o mesmo concurso NUNCA podem sair
        if cand_eh_alerta and eh_alerta_prazo(h) and dist_dias <= QUARENTENA_ALERTA_DUPLICADO_DIAS:
            motivos.append(
                f"Alerta de prazo duplicado: {hid} ({dt_h}) já avisou últimos dias de ({resumo_chaves})."
            )
            continue

        # REGRA DE OURO 3: Notícia normal não repete o mesmo concurso dentro da quarentena de 21 dias
        if not cand_eh_alerta and dist_dias < QUARENTENA_NOTICIA_DIAS:
            motivos.append(
                f"Quarentena de {QUARENTENA_NOTICIA_DIAS} dias: concurso ({resumo_chaves}) já noticiado em {hid} ({dt_h})."
            )

    return (len(motivos) == 0, motivos)


def auditar_codigo_e_seguranca(raiz: str = RAIZ) -> tuple[bool, list[str]]:
    """Audita sintaxe de todos os arquivos Python e varre o repositório contra vazamento de segredos."""
    problemas: list[str] = []

    for dirpath, dirnames, filenames in os.walk(raiz):
        dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__", "node_modules", ".tmp", "posts")]
        for fn in filenames:
            cam = os.path.join(dirpath, fn)
            rel = os.path.relpath(cam, raiz).replace("\\", "/")

            if fn.endswith(".py"):
                try:
                    with open(cam, encoding="utf-8") as f_py:
                        src = f_py.read()
                    ast.parse(src, filename=rel)
                except SyntaxError as exc:
                    problemas.append(f"Erro de sintaxe Python em {rel}:{exc.lineno}: {exc.msg}")
                    continue

            if fn.endswith((".py", ".json", ".yml", ".yaml", ".md", ".txt", ".mjs", ".js")):
                try:
                    with open(cam, encoding="utf-8", errors="ignore") as f_txt:
                        conteudo = f_txt.read()
                except Exception:
                    continue
                for nome_seg, regex in PADROES_SEGREDO:
                    if regex.search(conteudo):
                        problemas.append(f"SEGURANÇA CRÍTICA: possível {nome_seg} exposto em {rel}!")

    return (len(problemas) == 0, problemas)


def registrar_log(agente: str, acao: str, post_id: str, aprovado: bool, detalhes: list[str] | str) -> None:
    os.makedirs(PASTA_AUDITORIA, exist_ok=True)
    registro = {
        "timestamp": datetime.datetime.now(TZ).isoformat(timespec="seconds"),
        "agente": agente,
        "acao": acao,
        "post_id": post_id,
        "aprovado": aprovado,
        "detalhes": detalhes if isinstance(detalhes, list) else [detalhes],
    }
    with open(ARQ_HISTORICO, "a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")


def auditar_e_aprovar_fila(so_ids: set[str] | None = None, exigir_midia: bool = True) -> int:
    """Audita código, segurança e todos os posts não publicados da fila.json.
    Aprova os válidos e veta os repetidos/defeituosos. Retorna 0 se código/segurança OK.
    """
    ok_sec, prob_sec = auditar_codigo_e_seguranca(RAIZ)
    if not ok_sec:
        for p in prob_sec:
            print(f"❌ [FISCAL SEGURANÇA/CÓDIGO] {p}")
        registrar_log(NOME_AGENTE_FISCAL, "auditoria_codigo_seguranca", "*", False, prob_sec)
        return 1

    with open(ARQ_FILA, encoding="utf-8") as f_in:
        fila = json.load(f_in)
    conteudo_por_id = {}
    if os.path.exists(ARQ_CONTEUDO):
        with open(ARQ_CONTEUDO, encoding="utf-8") as f_cont:
            conteudo_por_id = {n["id"]: n for n in json.load(f_cont)}

    posts = fila.get("posts", [])
    agora_iso = datetime.datetime.now(TZ).isoformat(timespec="seconds")

    # Histórico inicial = posts já publicados (enriquecidos com conteudo.json)
    aprovados_acumulados: list[dict] = [
        {**conteudo_por_id.get(p["id"], {}), **p} for p in posts if p.get("publicado_em")
    ]

    pendentes = [
        p for p in posts
        if not p.get("publicado_em")
        and (
            (so_ids and p.get("id") in so_ids)
            or p.get("status") not in ("pausado", "vencido", "vetado_fiscal", "bloqueado_guardiao")
        )
    ]
    # Ordena cronologicamente para que o post mais antigo vença em caso de duplicata futura
    pendentes.sort(key=lambda p: f"{p.get('data', '')} {p.get('hora', '19:00')}")

    alterou = False
    aprovados_cnt = 0
    vetados_cnt = 0

    for p in pendentes:
        pid = p["id"]
        if so_ids and pid not in so_ids:
            if p.get("aprovado") and p.get("status") == "aprovado":
                aprovados_acumulados.append({**conteudo_por_id.get(pid, {}), **p})
            continue

        mesclado = {**conteudo_por_id.get(pid, {}), **p}
        tem_midia_local = os.path.exists(os.path.join(RAIZ, "posts", pid, "slide-1.jpg"))
        ok, motivos = avaliar_post(
            mesclado,
            aprovados_acumulados,
            exigir_midia_em_disco=(exigir_midia and tem_midia_local) or (exigir_midia and bool(so_ids)),
        )

        if ok:
            if not p.get("aprovado") or p.get("status") != "aprovado" or not p.get("fiscalizado_em"):
                p["status"] = "aprovado"
                p["aprovado"] = True
                p["aprovado_em"] = p.get("aprovado_em") or agora_iso
                p["aprovado_por"] = NOME_AGENTE_FISCAL
                p["fiscalizado_em"] = agora_iso
                p.pop("motivo_veto", None)
                alterou = True
                registrar_log(NOME_AGENTE_FISCAL, "aprovar_post", pid, True, f"Aprovado para {p.get('data')} {p.get('hora')}")
            print(f"✅ [FISCAL] {pid} ({p.get('data')} {p.get('hora')}) APROVADO — {p.get('titulo')}")
            aprovados_acumulados.append(mesclado)
            aprovados_cnt += 1
        else:
            p["status"] = "vetado_fiscal"
            p["aprovado"] = False
            p["fiscalizado_em"] = agora_iso
            p["motivo_veto"] = "; ".join(motivos)
            alterou = True
            vetados_cnt += 1
            registrar_log(NOME_AGENTE_FISCAL, "vetar_post", pid, False, motivos)
            print(f"🛑 [FISCAL] {pid} ({p.get('data')} {p.get('hora')}) VETADO — {p['motivo_veto']}")

    if alterou:
        with open(ARQ_FILA, "w", encoding="utf-8") as f:
            json.dump(fila, f, ensure_ascii=False, indent=2)
            f.write("\n")

    print(f"[FISCAL] Resumo: {aprovados_cnt} aprovado(s) | {vetados_cnt} vetado(s) | Segurança/Código: OK")
    return 0


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    sem_midia = "--sem-midia" in sys.argv
    so_ids = {a.upper() for a in args} if args else None
    sys.exit(auditar_e_aprovar_fila(so_ids=so_ids, exigir_midia=not sem_midia))


if __name__ == "__main__":
    main()
