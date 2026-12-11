# -*- coding: utf-8 -*-
"""
Rastreio de rotinas (coluna de rotinas da Lista de I/O): uma tag citada só em
comentário de rung ou em descrição não conta como usada na rotina.
L5X sintético em tests/fixtures/comentarios.L5X (sem dado de cliente).

Rodar:  ~/Programas/.venv/bin/python -m unittest discover -s tests -v
"""
import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

from core.extractor import _code_part, extract_l5x  # noqa: E402

FIXTURE = os.path.join(AQUI, "fixtures", "comentarios.L5X")


class TestRotinasIgnoramComentario(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _mods, cls.tags, cls.tag_routines, *_ = extract_l5x(FIXTURE)

    def test_comentario_de_varias_linhas_nao_conta(self):
        self.assertEqual(self.tag_routines.get("TAG_USO"), ["R_USO"])

    def test_comentario_de_uma_linha_nao_conta(self):
        self.assertNotIn("TAG_COMENT_1L", self.tag_routines)

    def test_descricao_de_rotina_e_de_rung_nao_conta(self):
        self.assertNotIn("TAG_DESC", self.tag_routines)

    def test_texto_depois_do_comentario_na_mesma_linha_conta(self):
        self.assertEqual(self.tag_routines.get("TAG_APOS"), ["R_COMENTARIO"])

    def test_comments_de_tag_fora_de_rotina_nao_atrapalha(self):
        self.assertEqual(self.tag_routines.get("TAG_MEMBRO"), ["R_USO"])

    def test_descricao_da_tag_continua_lida(self):
        self.assertEqual(self.tags["TAG_USO"]["Description"], "RESET EMERGENCIA")


class TestCodePart(unittest.TestCase):
    def test_linha_sem_comentario_passa_inteira(self):
        self.assertEqual(_code_part("<![CDATA[XIC(A)OTE(B);]]>\n", None),
                         ("<![CDATA[XIC(A)OTE(B);]]>\n", None))

    def test_abre_e_continua_aberto(self):
        self.assertEqual(_code_part("<Comment>\n", None), ("", "Comment"))
        self.assertEqual(_code_part("texto A B\n", "Comment"), ("", "Comment"))
        self.assertEqual(_code_part("fim]]></Comment> depois\n", "Comment"), (" depois\n", None))

    def test_comments_plural_nao_e_comentario_de_rung(self):
        self.assertEqual(_code_part("<Comments>\n", None), ("<Comments>\n", None))

    def test_autofechado(self):
        self.assertEqual(_code_part("<Comment/>XIC(A)\n", None), ("XIC(A)\n", None))


if __name__ == "__main__":
    unittest.main()
