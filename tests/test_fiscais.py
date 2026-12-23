"""Testes automatizados do Fiscal da Fila e do Guardião Anti-Spam (@diretonaquestao).

Valida:
  1) Bloqueio do caso real N57..N61 (5 posts seguidos do IPREC Cachoeirinha com nomes diferentes).
  2) Detecção de título/órgão truncado no meio de preposição ("Instituto de Previdência dos:").
  3) Bloqueio de autoaprovação sem passagem pelo Fiscal.
  4) Bloqueio pelo Guardião ao detectar repetição no feed real do Instagram (Graph API).
  5) Liberação normal de concursos inéditos (ex.: Câmara de Porto Alegre - FCC e PRF/PF - MP 1.405/2026).
  6) Auditoria de sintaxe e segurança de todos os arquivos do repositório.
"""
from __future__ import annotations

import datetime
import os
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

from modelo import fiscal, guardiao, piloto_automatico

TZ = ZoneInfo("America/Sao_Paulo")


class TestFiscaisAntiSpam(unittest.TestCase):
    def setUp(self) -> None:
        self._orig_hist = fiscal.ARQ_HISTORICO
        self._tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".jsonl")
        self._tmp.close()
        fiscal.ARQ_HISTORICO = self._tmp.name

    def tearDown(self) -> None:
        fiscal.ARQ_HISTORICO = self._orig_hist
        if os.path.exists(self._tmp.name):
            os.remove(self._tmp.name)

    def test_chaves_topico_unifica_iprec_cachoeirinha(self) -> None:
        n57 = {
            "id": "N57",
            "titulo": "IPREC Cachoeirinha/RS: concurso de nível médio com inicial de R$ 3.348,51 + auxílio",
            "orgao": "IPREC • CACHOEIRINHA",
            "local": "Cachoeirinha • RS (Grande POA)",
            "legenda": "INSCRIÇÕES ABERTAS: o IPREC de Cachoeirinha/RS está com concurso aberto! " + ("x" * 90),
        }
        n58 = {
            "id": "N58",
            "titulo": "Instituto de Previdência dos: concurso aberto com salários de R$ 3.348,51",
            "orgao": "INSTITUTO DE PREVIDÊNCIA DOS SERVIDO",
            "local": "Instituto de Previdência dos • Sul",
            "legenda": (
                "INSCRIÇÕES ABERTAS: Instituto de Previdência dos Servidores Públicos Municipais de Cachoeirinha "
                "abriu concurso público (portal.institutolegalle.org.br/edital/ver/271)!"
            ),
        }
        ch57 = fiscal.chaves_topico(n57)
        ch58 = fiscal.chaves_topico(n58)
        self.assertIn("concurso:previdencia-cachoeirinha", ch57)
        self.assertIn("concurso:previdencia-cachoeirinha", ch58)
        self.assertTrue(bool(ch57 & ch58), f"Deveriam compartilhar chave: {ch57} vs {ch58}")

    def test_camara_porto_alegre_nao_colide_com_prefeitura_porto_alegre(self) -> None:
        pref = {
            "id": "N38",
            "data": "2026-12-12",
            "hora": "12:15",
            "status": "publicado",
            "publicado_em": "2026-12-12T12:20:00-03:00",
            "titulo": "Residência em Porto Alegre: inscrições terminam na segunda (14/12)",
            "orgao": "PREFEITURA DE PORTO ALEGRE",
            "local": "Porto Alegre • RS",
            "legenda": "ÚLTIMOS DIAS: inscrições para a Residência Técnico-Superior da Prefeitura de Porto Alegre terminam segunda!",
        }
        camara = {
            "id": "N62",
            "modelo": "noticia",
            "data": "2026-12-23",
            "hora": "12:15",
            "selo": "previsto",
            "titulo": "Câmara de Porto Alegre/RS: banca FCC definida para novo concurso em 14 cargos",
            "orgao": "CÂMARA DE PORTO ALEGRE",
            "local": "Porto Alegre • RS",
            "legenda": "BANCA DEFINIDA EM PORTO ALEGRE: a Câmara Municipal de Porto Alegre oficializou a FCC como banca do novo edital!",
        }
        ok, motivos = fiscal.avaliar_post(camara, [pref], datetime.date(2026, 12, 23))
        self.assertTrue(ok, f"Câmara de POA não deveria colidir com Prefeitura de POA (11d antes): {motivos}")

    def test_fiscal_barra_repeticao_5_dias_e_titulo_truncado(self) -> None:
        historico = [
            {
                "id": "N57",
                "data": "2026-12-18",
                "hora": "12:15",
                "status": "publicado",
                "publicado_em": "2026-12-18T12:43:46-03:00",
                "selo": "abertas",
                "titulo": "IPREC Cachoeirinha/RS: concurso de nível médio com inicial de R$ 3.348,51",
                "orgao": "IPREC • CACHOEIRINHA",
                "local": "Cachoeirinha • RS",
                "legenda": "INSCRIÇÕES ABERTAS: o IPREC de Cachoeirinha/RS abriu edital oficial completo para nível médio!",
            },
            {
                "id": "N60",
                "data": "2026-12-22",
                "hora": "12:15",
                "status": "publicado",
                "publicado_em": "2026-12-22T13:41:04-03:00",
                "selo": "ultimos",
                "titulo": "Cachoeirinha: inscrições terminam sexta (25/12)",
                "orgao": "IPREC • CACHOEIRINHA",
                "local": "Cachoeirinha • RS",
                "legenda": "ÚLTIMOS DIAS: inscrições do IPREC de Cachoeirinha/RS terminam sexta-feira no site da Legalle!",
            },
        ]
        # N61 em 23/12 (1 dia após N60 e alerta duplicado) DEVE ser vetado
        n61 = {
            "id": "N61",
            "modelo": "noticia",
            "data": "2026-12-23",
            "hora": "12:15",
            "selo": "ultimos",
            "titulo": "Cachoeirinha: inscrições terminam sexta (25/12)",
            "orgao": "IPREC • CACHOEIRINHA",
            "local": "Cachoeirinha • RS",
            "legenda": "ÚLTIMOS DIAS: inscrições do concurso IPREC de Cachoeirinha/RS encerram nesta sexta-feira 25/12!",
        }
        ok, motivos = fiscal.avaliar_post(n61, historico, datetime.date(2026, 12, 23))
        self.assertFalse(ok)
        self.assertTrue(any("Anti-spam 5 dias" in m for m in motivos), motivos)

        # Título cortado em preposição DEVE ser vetado mesmo para cidade inédita
        truncado = {
            "id": "N99",
            "modelo": "noticia",
            "data": "2026-12-23",
            "hora": "12:15",
            "selo": "abertas",
            "titulo": "Instituto de Previdência dos: concurso aberto com salários de R$ 4.000,00",
            "orgao": "INSTITUTO DE PREVIDÊNCIA DOS SERVIDO",
            "local": "Instituto de Previdência dos • Sul",
            "legenda": "INSCRIÇÕES ABERTAS para concurso público municipal com diversas vagas efetivas e cadastro reserva!",
        }
        ok_t, motivos_t = fiscal.avaliar_post(truncado, [], datetime.date(2026, 12, 23))
        self.assertFalse(ok_t)
        self.assertGreaterEqual(len(motivos_t), 1)

    def test_formatar_entidade_limpa_nao_corta_preposicao(self) -> None:
        orgao, curto = piloto_automatico.formatar_entidade_limpa(
            "Instituto de Previdência dos Servidores Públicos Municipais de Cachoeirinha", "RS"
        )
        self.assertLessEqual(len(orgao), 36)
        self.assertIn("CACHOEIRINHA", orgao)
        self.assertIn("Cachoeirinha", curto)
        self.assertIsNone(fiscal.PREPOSICOES_FINAIS_TRUNCADAS.search(orgao))

    def test_guardiao_barra_autoaprovacao_e_spam_ig_ao_vivo(self) -> None:
        agora = datetime.datetime(2026, 12, 23, 12, 15, tzinfo=TZ)
        auto = {
            "id": "N70",
            "data": "2026-12-23",
            "hora": "12:15",
            "titulo": "Câmara de Porto Alegre/RS: banca FCC contratada para novo concurso",
            "aprovado": True,
            "aprovado_por": "Piloto automático na nuvem (GitHub)",
            "legenda_texto": "BANCA DEFINIDA: a Fundação Carlos Chagas (FCC) foi contratada pela Câmara Municipal de Porto Alegre!",
        }
        ok_auto, mot_auto = guardiao.autorizar_publicacao(auto, [], agora, [])
        self.assertFalse(ok_auto)
        self.assertIn("Autoaprovação bloqueada", mot_auto)

        # Mesmo aprovado pelo Fiscal, se já saiu ontem no feed real do Instagram, o Guardião barra!
        aprovado_fiscal = dict(auto)
        aprovado_fiscal["aprovado_por"] = fiscal.NOME_AGENTE_FISCAL
        aprovado_fiscal["fiscalizado_em"] = "2026-12-23T10:00:00-03:00"
        feed_ig = [
            {
                "id": "1799999999",
                "timestamp": "2026-12-22T15:20:00+0000",
                "caption": "URGENTE: Câmara Municipal de Porto Alegre/RS define banca FCC para novo edital!",
            }
        ]
        ok_ig, mot_ig = guardiao.autorizar_publicacao(aprovado_fiscal, [], agora, feed_ig)
        self.assertFalse(ok_ig)
        self.assertIn("Instagram", mot_ig)

        # Sem repetição no feed nem na fila -> Guardião autoriza!
        ok_limpo, _ = guardiao.autorizar_publicacao(aprovado_fiscal, [], agora, [])
        self.assertTrue(ok_limpo)

    def test_formato_fila_json_legenda_caminho_vs_legenda_texto(self) -> None:
        item_fila = {
            "id": "Q31",
            "tipo": "Questão do dia",
            "materia": "Português",
            "data": "2026-12-23",
            "hora": "19:00",
            "titulo": "Questão do dia: meio ou meia?",
            "legenda": "posts/Q31/legenda.txt",
            "legenda_texto": "QUESTÃO DO DIA 🧠 Meio nervosa ou meia nervosa? Responda nos comentários antes de arrastar para o lado e conferir o gabarito comentado!",
        }
        ok, motivos = fiscal.avaliar_post(item_fila, [], datetime.date(2026, 12, 23))
        self.assertTrue(ok, f"Post válido da fila não deveria ser vetado: {motivos}")

    def test_auditoria_codigo_e_seguranca_repositorio(self) -> None:
        ok, problemas = fiscal.auditar_codigo_e_seguranca(RAIZ)
        self.assertTrue(ok, f"Problemas de código/segurança encontrados: {problemas}")


if __name__ == "__main__":
    unittest.main()
