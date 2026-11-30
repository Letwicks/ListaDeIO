# -*- coding: utf-8 -*-
"""
Testes do endereço físico por BYTES (FCA-903) com um L5X sintético
(tests/fixtures/sintetico.L5X, sem dado de cliente).

Rodar:  ~/Programas/.venv/bin/python -m unittest discover -s tests -v
"""
import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

from core.builder import build_rows  # noqa: E402
from core.copy_resolver import _Layouts, build_copy_ranges, resolve_physical  # noqa: E402
from core.extractor import extract_l5x  # noqa: E402

FIXTURE = os.path.join(AQUI, "fixtures", "sintetico.L5X")


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (cls.modules, cls.tags, cls.tag_routines, cls.update_text,
         cls.datatypes, cls.base_tags) = extract_l5x(FIXTURE)
        cls.ranges = build_copy_ranges(cls.update_text, cls.tags, cls.base_tags,
                                       cls.datatypes, cls.modules)

    def resolve(self, alias_for):
        return resolve_physical(alias_for, self.ranges, self.datatypes, self.base_tags)


class TestExtractor(_Base):
    def test_tipo_do_data_do_modulo(self):
        self.assertEqual(self.modules["_140T01BM01"]["IOTags"]["I1"]["Data"], ("SINT", 4))
        self.assertEqual(self.modules["_140T01BM01"]["IOTags"]["O1"]["Data"], ("SINT", 4))
        self.assertEqual(self.modules["_150TT01MB01"]["IOTags"]["I"]["Data"], ("INT", None))
        self.assertEqual(self.modules["_140GPB01"]["IOTags"]["O"]["Data"], ("SINT", 7))
        self.assertEqual(self.modules["_140GPB01_FDI01"]["IOTags"], {})

    def test_layout_do_udt_com_alinhamento(self):
        lay = _Layouts(self.datatypes).udt("P_FESTO_TESTE")
        m = lay["members"]
        self.assertEqual(m["Status"][:2], (0, "INT"))
        self.assertEqual(m["DI01"][:2], (2, "INT"))
        self.assertEqual(m["DI11"][:2], (8, "INT"))
        # 5 INT = 10 bytes; o DINT seguinte alinha em 4 -> offset 12
        self.assertEqual(m["Out"][:2], (12, "DINT"))
        self.assertEqual(m["ModuleStatus"][:2], (16, "DINT"))
        self.assertNotIn("Flag", m)  # membro BIT não ocupa posição
        self.assertEqual(lay["size"], 24)


class TestVetoresFestoArmorBlock(_Base):
    """Vetores confirmados no PLC05 da F1H (PND-0013)."""

    def test_festo_entrada(self):
        self.assertEqual(self.resolve("_140T01BM01.DI01.1"), "_140T01BM01:I1.Data[0].1")
        self.assertEqual(self.resolve("_140T01BM01.DI01.9"), "_140T01BM01:I1.Data[1].1")
        self.assertEqual(self.resolve("_140T01BM01.DI02.1"), "_140T01BM01:I1.Data[2].1")
        self.assertEqual(self.resolve("_140T01BM01.DI02.15"), "_140T01BM01:I1.Data[3].7")

    def test_festo_saida(self):
        self.assertEqual(self.resolve("_150T02BM01.Out.3"), "_150T02BM01:O1.Data[0].3")
        self.assertEqual(self.resolve("_150T02BM01.Out.15"), "_150T02BM01:O1.Data[1].7")
        self.assertEqual(self.resolve("_150T02BM01.Out.31"), "_150T02BM01:O1.Data[3].7")

    def test_festo_fora_da_copia(self):
        # a cópia de entrada é de 2 INT (DI01, DI02): DI03 não tem endereço físico
        for bit in (0, 8, 15):
            self.assertIsNone(self.resolve(f"_150T02BM01.DI03.{bit}"))
        self.assertIsNone(self.resolve("_150T02BM01.Status.0"))
        self.assertIsNone(self.resolve("_150T02BM01.ModuleStatus.0"))

    def test_bit_fora_do_membro(self):
        self.assertIsNone(self.resolve("_140T01BM01.DI01.16"))
        self.assertIsNone(self.resolve("_150T02BM01.Out.32"))

    def test_armorblock_data_escalar(self):
        self.assertEqual(self.resolve("_150TT01MB01.DI01.2"), "_150TT01MB01:I.Data.2")
        self.assertEqual(self.resolve("_150TT01MB01.DI01.15"), "_150TT01MB01:I.Data.15")
        self.assertIsNone(self.resolve("_150TT01MB01.DI02.0"))


class TestFormaA(_Base):
    def test_point_io_sint_para_sint(self):
        self.assertEqual(self.resolve("_140GPB01.I[2].0"), "_140GPB01:I.Data[2].0")
        self.assertEqual(self.resolve("_140GPB01.O[6].1"), "_140GPB01:O.Data[6].1")

    def test_point_io_fora_da_copia(self):
        self.assertIsNone(self.resolve("_140GPB01.I[7].0"))  # cópia de 7 SINT
        self.assertIsNone(self.resolve("_140GPB01.I[0].8"))  # bit além do SINT

    def test_int_para_tag_de_saida_inteira(self):
        # CPS(_005GM01_A3.O[0], _005GM01_A3:O, 2): "Mod:O" = início de O.Data
        self.assertEqual(self.resolve("_005GM01_A3.O[1].9"), "_005GM01_A3:O.Data[1].9")
        self.assertEqual(self.resolve("_005GM01_A3.I[0].15"), "_005GM01_A3:I.Data[0].15")


class TestPalavraInteira(_Base):
    def test_mesmo_tamanho(self):
        self.assertEqual(self.resolve("_005GM01_A3.O[1]"), "_005GM01_A3:O.Data[1]")

    def test_tamanho_diferente_nao_arrisca(self):
        self.assertIsNone(self.resolve("_140T01BM01.DI01"))
        self.assertIsNone(self.resolve("_150T02BM01.Out"))


class TestMovEOutros(unittest.TestCase):
    def setUp(self):
        self.datatypes = {"U": [{"Name": "W", "DataType": "INT", "Dimension": 0, "Dim": 1}]}
        self.base_tags = {"T": "U"}
        self.modules = {"M": {"IOTags": {"I": {"Data": ("SINT", 4)}}}}

    def _ranges(self, texto):
        return build_copy_ranges({"L000_ATUALIZA": texto}, {}, self.base_tags,
                                 self.datatypes, self.modules)

    def test_mov_so_bytes_comuns(self):
        r = self._ranges("MOV(M:I.Data[1],T.W);")
        self.assertEqual(resolve_physical("T.W.3", r, self.datatypes, self.base_tags), "M:I.Data[1].3")
        # MOV de SINT para INT: o byte alto do INT é extensão de sinal, não sinal físico
        self.assertIsNone(resolve_physical("T.W.9", r, self.datatypes, self.base_tags))

    def test_modulo_sem_tipo_conhecido_nao_resolve(self):
        modules = {"M": {"IOTags": {}}}
        r = build_copy_ranges({"L000_ATUALIZA": "CPS(M:I.Data[0],T.W,1);"}, {}, self.base_tags,
                              self.datatypes, modules)
        self.assertEqual(r, [])

    def test_alias_direto_de_modulo_nao_passa_pelo_resolver(self):
        self.assertIsNone(resolve_physical("M:I.Data[0].1", [], self.datatypes, self.base_tags))


class TestBuilder(_Base):
    def test_linhas(self):
        rows, n_desc = build_rows("TESTE", self.modules, self.tags, self.tag_routines,
                                  self.update_text, self.datatypes, self.base_tags)
        por_tag = {r["Tag"]: r for r in rows if r["Tag"]}
        esperado = {
            "F_DI01_B1": ("_140T01BM01", "_140T01BM01:I1.Data[0].1"),
            "F_DI01_B9": ("_140T01BM01", "_140T01BM01:I1.Data[1].1"),
            "F_DI02_B1": ("_140T01BM01", "_140T01BM01:I1.Data[2].1"),
            "F2_OUT_B3": ("_150T02BM01", "_150T02BM01:O1.Data[0].3"),
            "F2_OUT_B15": ("_150T02BM01", "_150T02BM01:O1.Data[1].7"),
            "F2_DI03_B8": ("(nao localizado)", "(nao localizado)"),
            "AB_DI01_B2": ("_150TT01MB01", "_150TT01MB01:I.Data.2"),
            "P_I2_B0": ("_140GPB01", "_140GPB01:I.Data[2].0"),
            "P_O6_B1": ("_140GPB01", "_140GPB01:O.Data[6].1"),
            "P_DIRETO": ("_140GPB01", "_140GPB01:1:I.Pt00Data"),  # Point I/O direto: igual ao AliasFor
            "G_O1_B9": ("_005GM01_A3", "_005GM01_A3:O.Data[1].9"),
        }
        self.assertEqual(n_desc, 0)
        self.assertEqual(set(por_tag), set(esperado))
        for tag, (modulo, endereco) in esperado.items():
            with self.subTest(tag=tag):
                self.assertEqual(por_tag[tag]["Modulo"], modulo)
                self.assertEqual(por_tag[tag]["EnderecoFisico"], endereco)
                self.assertEqual(por_tag[tag]["Conflito"], "")
        self.assertEqual(por_tag["F_DI01_B9"]["CatalogNumber"], "CPX-FB36")
        self.assertEqual(por_tag["F_DI01_B9"]["Descricao"], "Sensor de teste")


if __name__ == "__main__":
    unittest.main()
