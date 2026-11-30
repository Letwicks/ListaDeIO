# -*- coding: utf-8 -*-
"""
Traduz o "AliasFor" de uma tag para o endereço físico real do módulo.

Ponto central: em Logix, endereço de módulo usa DOIS-PONTOS
("_005T02BM01:I1.Data[0].1"). Um caminho com PONTO ("_005T02BM01.DI01.1") é
uma tag de programa — mesmo quando ela tem exatamente o mesmo nome do módulo.
Essas tags são "espelhos" do módulo, preenchidas por uma instrução COP/CPS/MOV
dentro das rotinas de atualização de entrada/saída.

A conversão é feita por BYTES (FCA-903), porque a cópia liga tipos de tamanhos
diferentes. Exemplo real (ilha Festo CPX-FB36: Data é SINT[4]; o espelho é o UDT
P_FESTO_VI_4832 com Status INT, DI01..DI25 INT, Out DINT, ModuleStatus DINT):

    CPS(_005T02BM01:I1.Data[0], _005T02BM01.DI01, 2)   ; 2 INT  = 4 bytes
    CPS(_005T02BM01.Out,        _005T02BM01:O1.Data[0], 4)   ; 4 SINT = 4 bytes

    _005T02BM01.DI01.1   ->  _005T02BM01:I1.Data[0].1
    _005T02BM01.DI01.9   ->  _005T02BM01:I1.Data[1].1   (bit 9 do INT = 2º byte)
    _005T02BM01.DI02.1   ->  _005T02BM01:I1.Data[2].1
    _005T02BM01.Out.15   ->  _005T02BM01:O1.Data[1].7
    _005T02BM01.DI03.0   ->  None (a cópia de 2 INT só cobre DI01 e DI02)

ArmorBlock 1732E-IB16M12 (I.Data é um INT escalar):
    CPS(_150TT01MB01:I.Data, _150TT01MB01.DI01, 1)
    _150TT01MB01.DI01.2  ->  _150TT01MB01:I.Data.2   (escalar sai sem índice)

Regras:
  - byte do sinal no espelho = offset do membro no UDT (com alinhamento natural:
    INT em múltiplo de 2, DINT/REAL de 4, LINT/LREAL de 8; UDT aninhado em 4)
    + índice * tamanho do elemento + bit // 8;
  - COP/CPS: o comprimento é em elementos do DESTINO; MOV copia um valor, então só
    os bytes comuns aos dois tipos (o menor) têm correspondência bit a bit;
  - no módulo: k = byte // tamanho do elemento do Data, bit = resto*8 + bit % 8;
  - bit fora do tamanho do elemento, byte fora da cópia ou k fora do Data -> None;
  - tipo do Data do módulo desconhecido (L5X sem bloco Decorated) -> None.

O deslocamento vem da POSIÇÃO do membro dentro do UDT (não do número no nome):
P_FESTO_VI_4832 tem DI01..DI05 e pula para DI11..DI15, então contar pelo número
do nome daria errado.

Formas de espelho tratadas (mesmo cálculo para todas):
  A) índice por colchete   -> "_010TT01.I[0].0"   (membro array do UDT, ou tag array)
  B) membro nomeado do UDT -> "_005T02BM01.DI02.1"
  Sem bit ("PAW02BM01.DI01", palavra inteira) só resolve quando o elemento do
  módulo tem o mesmo tamanho e cai alinhado; senão None (não arrisca).
"""
import re

INSTR_RE = re.compile(r'\b(COP|CPS|MOV)\(([^()]*)\)')
# caminho de tag: Raiz, depois ".Membro" ou "[n]" quantas vezes houver
PATH_ROOT_RE = re.compile(r'^(?P<root>[A-Za-z_]\w*)(?P<rest>(?:\.[A-Za-z_]\w*|\[\d+\])*)$')
PATH_STEP_RE = re.compile(r'\.([A-Za-z_]\w*)|\[(\d+)\]')
TRAILING_BIT_RE = re.compile(r'^(?P<path>.+)\.(?P<bit>\d+)$')
# operando de módulo: "Mod:I1.Data[0]", "Mod:I.Data", "Mod:O" (tag inteira)
MODULE_OPERAND_RE = re.compile(
    r'^(?P<mod>[^:\s]+):(?P<suffix>[A-Za-z]+\d*)'
    r'(?:\.(?P<member>[A-Za-z_]\w*)(?:\[(?P<idx>\d+)\])?)?$')

ATOMIC_SIZES = {
    "SINT": 1, "USINT": 1, "BYTE": 1,
    "INT": 2, "UINT": 2, "WORD": 2,
    "DINT": 4, "UDINT": 4, "DWORD": 4, "REAL": 4,
    "LINT": 8, "ULINT": 8, "LWORD": 8, "LREAL": 8,
}
UDT_ALIGN = 4


def is_module_address(operand):
    """Endereço de módulo em Logix sempre usa ':' (ex.: 'Mod:I1.Data[0]')."""
    return ":" in operand


class _Layouts:
    """Layout em bytes dos UDTs, calculado sob demanda (com cache)."""

    def __init__(self, datatypes):
        self.datatypes = datatypes or {}
        self._cache = {}

    def type_info(self, type_name):
        """(tamanho, alinhamento) de um tipo; None se desconhecido, tamanho None
        se o UDT tem algum membro de tipo desconhecido."""
        if type_name in ATOMIC_SIZES:
            sz = ATOMIC_SIZES[type_name]
            return sz, sz
        lay = self.udt(type_name)
        if lay is None:
            return None
        return lay["size"], lay["align"]

    def udt(self, type_name):
        """{"members": {nome: (offset, tipo, dimensão)}, "size", "align"} ou None.
        Membros depois de um tipo desconhecido ficam sem offset (não resolve)."""
        if type_name in self._cache:
            return self._cache[type_name]
        members = self.datatypes.get(type_name)
        if members is None:
            return None
        self._cache[type_name] = None  # proteção contra recursão
        off, align, out, completo = 0, UDT_ALIGN, {}, True
        for m in members:
            tipo = m.get("DataType", "")
            dim = m.get("Dimension", 0) or 0
            if tipo == "BOOL":
                # BOOL[n] num UDT ocupa DINTs (32 bits cada); índice é de bit, não suportado
                sz, al, n = 4, 4, max(1, -(-dim // 32))
                elem = None
            else:
                info = self.type_info(tipo)
                if info is None or info[0] is None:
                    completo = False
                    break
                sz, al = info
                n, elem = max(1, dim), tipo
            off = -(-off // al) * al
            if elem is not None:
                out[m["Name"]] = (off, elem, dim)
            off += sz * n
            align = max(align, al)
        # tamanho total só é conhecido se todos os membros forem; sem ele o UDT serve
        # para achar membros, mas não para ser aninhado nem indexado como array
        lay = {"members": out, "size": -(-off // align) * align if completo else None,
               "align": align}
        self._cache[type_name] = lay
        return lay


def _buffer_position(operand, base_tags, layouts):
    """
    'Tag.Membro[2]' -> (raiz, byte inicial dentro da tag, tipo do elemento, tamanho).
    None se o caminho não puder ser posicionado com segurança.
    """
    m = PATH_ROOT_RE.match(operand)
    if not m:
        return None
    root = m.group("root")
    tipo = base_tags.get(root)
    if not tipo:
        return None
    off = 0
    dim_pendente = 0  # dimensão do membro atual (para checar o índice)
    for membro, idx in PATH_STEP_RE.findall(m.group("rest")):
        if membro:
            lay = layouts.udt(tipo)
            if lay is None or membro not in lay["members"]:
                return None
            moff, tipo, dim_pendente = lay["members"][membro]
            off += moff
        else:
            i = int(idx)
            if dim_pendente and i >= dim_pendente:
                return None
            info = layouts.type_info(tipo)
            if info is None or info[0] is None:
                return None
            off += i * info[0]
            dim_pendente = 0
    info = layouts.type_info(tipo)
    if info is None or info[0] is None:
        return None
    return root, off, tipo, info[0]


def _module_operand(operand, modules):
    """
    'Mod:I1.Data[2]' -> dict com o prefixo de endereço, tamanho do elemento,
    dimensão (None = escalar) e byte inicial. 'Mod:O' (tag inteira) vale como
    'Mod:O.Data[0]' quando Data é o 1º membro. None se o tipo do membro do
    módulo não for conhecido.
    """
    m = MODULE_OPERAND_RE.match(operand)
    if not m:
        return None
    membros = ((modules or {}).get(m.group("mod")) or {}).get("IOTags", {}).get(m.group("suffix"), {})
    member = m.group("member")
    if member is None:
        # tag de E/S inteira ("Mod:O"): só quando "Data" é o 1º membro, ou seja,
        # começa no byte 0 da estrutura
        if not membros or next(iter(membros)) != "Data":
            return None
        member = "Data"
    info = membros.get(member)
    if not info:
        return None
    tipo, dim = info
    sz = ATOMIC_SIZES.get(tipo)
    if sz is None:
        return None
    idx = int(m.group("idx") or 0)
    if dim is None and m.group("idx") is not None:
        return None
    if dim is not None and idx >= dim:
        return None
    return {
        "prefix": f'{m.group("mod")}:{m.group("suffix")}.{member}',
        "elem_size": sz,
        "dim": dim,
        "start_byte": idx * sz,
    }


def build_copy_ranges(update_routines_text, tags, base_tags, datatypes=None, modules=None):
    """Monta as faixas de cópia espelho<->módulo (em bytes) a partir das rotinas de atualização."""
    layouts = _Layouts(datatypes)
    ranges = []
    for routine_name, text in update_routines_text.items():
        for instr, args_text in INSTR_RE.findall(text):
            args = [a.strip() for a in args_text.split(",")]

            if instr in ("COP", "CPS"):
                if len(args) != 3 or not args[2].isdigit():
                    continue
                src, dest, length = args[0], args[1], int(args[2])
            elif len(args) == 2:  # MOV
                src, dest, length = args[0], args[1], 1
            else:
                continue

            if not src or not dest:
                continue

            # um operando pode ser o NOME de um alias; nesse caso vale o que ele aponta
            src = tags.get(src, {}).get("AliasFor") or src
            dest = tags.get(dest, {}).get("AliasFor") or dest

            src_is_mod = is_module_address(src)
            if src_is_mod == is_module_address(dest):
                # os dois (ou nenhum) são endereço de módulo -> sentido indefinido, pula
                continue

            mod_op, buf_op = (src, dest) if src_is_mod else (dest, src)
            mod = _module_operand(mod_op, modules)
            buf = _buffer_position(buf_op, base_tags, layouts)
            if mod is None or buf is None:
                continue
            buf_root, buf_start, _buf_tipo, buf_elem = buf

            if instr == "MOV":
                nbytes = min(buf_elem, mod["elem_size"])
            else:
                # COP/CPS: comprimento em elementos do DESTINO
                nbytes = length * (buf_elem if src_is_mod else mod["elem_size"])

            ranges.append({
                "buffer_tag": buf_root,
                "buffer_start": buf_start,
                "nbytes": nbytes,
                "module_prefix": mod["prefix"],
                "module_start": mod["start_byte"],
                "module_elem_size": mod["elem_size"],
                "module_dim": mod["dim"],
                "routine": routine_name,
            })
    return ranges


def resolve_physical(alias_for, copy_ranges, datatypes=None, base_tags=None):
    """Devolve o endereço de módulo por trás de um AliasFor de tag, ou None."""
    if not alias_for or is_module_address(alias_for):
        return None

    layouts = _Layouts(datatypes)
    base_tags = base_tags or {}

    bit = None
    m = TRAILING_BIT_RE.match(alias_for)
    path = alias_for
    if m:
        path, bit = m.group("path"), int(m.group("bit"))

    pos = _buffer_position(path, base_tags, layouts)
    if pos is None:
        return None
    root, start, _tipo, elem = pos

    if bit is not None:
        if bit >= elem * 8:
            return None
        byte = start + bit // 8
        for r in copy_ranges:
            if r["buffer_tag"] != root:
                continue
            if not (r["buffer_start"] <= byte < r["buffer_start"] + r["nbytes"]):
                continue
            mbyte = r["module_start"] + byte - r["buffer_start"]
            k, resto = divmod(mbyte, r["module_elem_size"])
            return _formatar(r, k, resto * 8 + bit % 8)
        return None

    # palavra inteira: só quando o elemento do módulo é do mesmo tamanho e alinhado
    for r in copy_ranges:
        if r["buffer_tag"] != root or r["module_elem_size"] != elem:
            continue
        if not (r["buffer_start"] <= start and start + elem <= r["buffer_start"] + r["nbytes"]):
            continue
        mbyte = r["module_start"] + start - r["buffer_start"]
        k, resto = divmod(mbyte, elem)
        if resto:
            return None
        return _formatar(r, k, None)
    return None


def _formatar(r, k, bit):
    if r["module_dim"] is None:
        if k != 0:
            return None
        endereco = r["module_prefix"]
    else:
        if k >= r["module_dim"]:
            return None
        endereco = f'{r["module_prefix"]}[{k}]'
    if bit is not None:
        endereco += f".{bit}"
    return endereco
