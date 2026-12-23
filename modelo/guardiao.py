"""Agente 2 — Guardião Anti-Spam Independente na Porta do Instagram (@diretonaquestao).

Roda dentro do postar.py SEGUNDOS ANTES de publicar qualquer mídia na API da Meta:
  1) Impede autoaprovação sem fiscalização nos posts novos gerados por robô.
  2) Recalcula de forma independente os tópicos de todos os posts publicados nos últimos 5 dias na fila.json.
  3) Confere também as últimas postagens REAIS do perfil @diretonaquestao na Graph API do Instagram
     (protegendo até contra repetição de posts feitos manualmente pelo celular).
  4) Se detectar o mesmo concurso/cidade/órgão nos últimos 5 dias (ou título truncado/inválido),
     BLOQUEIA a publicação na hora e registra o veto em auditoria/historico.jsonl.
"""
from __future__ import annotations

import datetime
from zoneinfo import ZoneInfo

from modelo import fiscal

TZ = ZoneInfo("America/Sao_Paulo")
NOME_GUARDIAO = "Agente Guardião Anti-Spam v1"

AUTORES_AUTOAPROVACAO_ANTIGOS = {
    "piloto automático na nuvem (github)",
    "piloto automatico",
    "robo",
}


def autorizar_publicacao(
    post: dict,
    fila_posts: list[dict],
    agora_dt: datetime.datetime,
    posts_reais_ig: list[dict] | None = None,
) -> tuple[bool, str]:
    """Retorna (autorizado, motivo). Nunca confia cegamente no status 'aprovado' da fila."""
    pid = str(post.get("id", "")).strip()
    hoje = agora_dt.astimezone(TZ).date()

    # 1) Bloqueia autoaprovação direta do script criador em posts novos (IDs N62+ / Q45+)
    aprovador = str(post.get("aprovado_por") or "").strip().lower()
    if aprovador in AUTORES_AUTOAPROVACAO_ANTIGOS and not post.get("fiscalizado_em"):
        motivo = f"Autoaprovação bloqueada: '{post.get('aprovado_por')}' não pode aprovar o próprio post sem o Fiscal."
        fiscal.registrar_log(NOME_GUARDIAO, "bloquear_autoaprovacao", pid, False, motivo)
        return False, motivo

    # 2) Checagem independente de qualidade textual (título cortado, legenda vazia, etc.)
    erros_txt = fiscal.verificar_texto_truncado(post)
    if erros_txt:
        motivo = "Qualidade reprovada pelo Guardião: " + "; ".join(erros_txt)
        fiscal.registrar_log(NOME_GUARDIAO, "bloquear_qualidade", pid, False, motivo)
        return False, motivo

    chaves_cand = fiscal.chaves_topico(post)
    cand_eh_questao = fiscal.eh_post_questao(post)
    cand_eh_agenda = fiscal.eh_post_agenda(post)

    # 3) Checagem anti-spam de 5 dias contra todos os posts publicados na fila.json
    for p in fila_posts:
        if p.get("id") == pid or not p.get("publicado_em"):
            continue
        if fiscal.eh_post_comercial(p) and not fiscal.eh_post_comercial(post):
            continue
        try:
            dt_pub = datetime.datetime.fromisoformat(str(p["publicado_em"])).astimezone(TZ).date()
        except ValueError:
            continue
        dias = (hoje - dt_pub).days
        if dias < 0 or dias >= fiscal.JANELA_ANTISPAM_DIAS:
            continue

        if cand_eh_agenda and fiscal.eh_post_agenda(p):
            motivo = f"Agenda já publicada há {dias} dia(s) ({p.get('id')} em {dt_pub})."
            fiscal.registrar_log(NOME_GUARDIAO, "bloquear_antispam_fila", pid, False, motivo)
            return False, motivo

        if cand_eh_questao and fiscal.eh_post_questao(p):
            if chaves_cand & fiscal.chaves_topico(p):
                motivo = f"Questão repetida de {p.get('id')} ({dt_pub})."
                fiscal.registrar_log(NOME_GUARDIAO, "bloquear_antispam_fila", pid, False, motivo)
                return False, motivo
            continue

        if cand_eh_questao or cand_eh_agenda or fiscal.eh_post_questao(p) or fiscal.eh_post_agenda(p):
            continue

        comum = chaves_cand & fiscal.chaves_topico(p)
        if comum:
            resumo = ", ".join(sorted(comum))
            motivo = (
                f"Trava anti-spam de {fiscal.JANELA_ANTISPAM_DIAS} dias: tópico ({resumo}) "
                f"já foi publicado em {p.get('id')} ({dt_pub}, há {dias}d)."
            )
            fiscal.registrar_log(NOME_GUARDIAO, "bloquear_antispam_fila", pid, False, motivo)
            return False, motivo

    # 4) Checagem ao vivo contra as últimas legendas REAIS publicadas na conta @diretonaquestao
    if posts_reais_ig and not cand_eh_questao and not cand_eh_agenda and not fiscal.eh_post_comercial(post):
        for midia in posts_reais_ig:
            leg_ig = str(midia.get("caption") or "").strip()
            ts_ig = str(midia.get("timestamp") or "").strip()
            if not leg_ig or not ts_ig:
                continue
            # Ignora posts comerciais da loja ("KIT APROVAÇÃO", "Simulados: R$", etc.) e Questões do Dia
            leg_norm = fiscal.normalizar(leg_ig[:200])
            if leg_norm.startswith("questao do dia") or "kit aprovacao" in leg_norm or "materiais novos" in leg_norm:
                continue
            try:
                # Formato ISO da Meta: 2026-12-22T16:41:04+0000
                ts_limpo = ts_ig.replace("+0000", "+00:00")
                dt_ig = datetime.datetime.fromisoformat(ts_limpo).astimezone(TZ).date()
            except ValueError:
                continue
            dias_ig = (hoje - dt_ig).days
            if dias_ig < 0 or dias_ig >= fiscal.JANELA_ANTISPAM_DIAS:
                continue

            chaves_ig = fiscal.chaves_topico({"legenda_texto": leg_ig})
            comum_ig = chaves_cand & chaves_ig
            if comum_ig:
                resumo = ", ".join(sorted(comum_ig))
                motivo = (
                    f"Trava anti-spam ao vivo no Instagram: tópico ({resumo}) já apareceu no feed real "
                    f"em {dt_ig} (há {dias_ig}d, media {midia.get('id')})."
                )
                fiscal.registrar_log(NOME_GUARDIAO, "bloquear_antispam_instagram", pid, False, motivo)
                return False, motivo

    fiscal.registrar_log(NOME_GUARDIAO, "autorizar_publicacao", pid, True, f"Liberado para publicação em {hoje}")
    return True, "OK"
