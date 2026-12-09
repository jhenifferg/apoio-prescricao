"""Formato único da posologia extraída de um RCM e as verificações que o protegem.

Uma posologia descreve uma apresentação (ex.: «Brufen 20 mg/ml suspensão oral»)
e contém:

* ``esquemas`` — cada esquema diz a quem se aplica (``populacao``), a dose
  (``dose``), quantas tomas por dia (``tomas_dia``) e os limites máximos.
* ``exclusoes`` — populações para as quais o RCM diz que não há recomendação.

``populacao`` é uma lista de alternativas (basta uma corresponder). Cada
alternativa tem limites opcionais de idade (em meses) e de peso (em kg). Por
omissão, o mínimo é inclusivo e o máximo é exclusivo: «dos 3 aos 6 meses» é
``idade_meses_min=3, idade_meses_max=6``.
"""
import math
import re
import unicodedata

TIPOS_DOSE = {
    'mg_kg_toma': 'mg/kg por toma',
    'mg_kg_dia': 'mg/kg/dia',
    'mg_toma': 'mg por toma',
    'mg_dia': 'mg/dia',
}
LIMITES = ('max_mg_toma', 'max_mg_dia', 'max_mg_kg_dia')
CAMPOS_POPULACAO = {
    'idade_meses_min': ('idade_min_inclusivo', True),
    'idade_meses_max': ('idade_max_inclusivo', False),
    'peso_kg_min': ('peso_min_inclusivo', True),
    'peso_kg_max': ('peso_max_inclusivo', False),
}
ESTADOS = ('por_validar', 'validado')

_NUM = {'type': ['number', 'null']}
_POPULACAO = {
    'type': 'object',
    'description': 'Uma alternativa de população. Idade em meses, peso em kg; null = sem limite.',
    'properties': {
        'idade_meses_min': _NUM, 'idade_min_inclusivo': {'type': 'boolean'},
        'idade_meses_max': _NUM, 'idade_max_inclusivo': {'type': 'boolean'},
        'peso_kg_min': _NUM, 'peso_min_inclusivo': {'type': 'boolean'},
        'peso_kg_max': _NUM, 'peso_max_inclusivo': {'type': 'boolean'},
    },
    'required': ['idade_meses_min', 'idade_min_inclusivo', 'idade_meses_max', 'idade_max_inclusivo',
                 'peso_kg_min', 'peso_min_inclusivo', 'peso_kg_max', 'peso_max_inclusivo'],
    'additionalProperties': False,
}
_TEXTO_OU_NULO = {'type': ['string', 'null']}

# Esquema JSON entregue ao modelo (structured outputs) para garantir o formato.
JSON_SCHEMA = {
    'type': 'object',
    'properties': {
        'nome': {'type': 'string', 'description': 'Nome comercial sem a dosagem.'},
        'substancia': {'type': 'string'},
        'apresentacao': {'type': 'string', 'description': 'Dosagem e forma farmacêutica, como no RCM.'},
        'via': {'type': 'string'},
        'componente_dose': {'type': 'string', 'description': 'Substância a que as doses se referem.'},
        'concentracao': {
            'type': 'object',
            'properties': {
                'mg': {'type': 'number'},
                'por': {'type': 'string', 'description': '"mL" para líquidos; "comprimido", "cápsula", etc. para formas sólidas.'},
            },
            'required': ['mg', 'por'], 'additionalProperties': False,
        },
        'esquemas': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {
                    'descricao': {'type': 'string'},
                    'indicacao': _TEXTO_OU_NULO,
                    'populacao': {'type': 'array', 'items': _POPULACAO},
                    'dose': {
                        'type': 'object',
                        'properties': {
                            'tipo': {'type': 'string', 'enum': list(TIPOS_DOSE)},
                            'min': _NUM,
                            'max': {'type': 'number'},
                        },
                        'required': ['tipo', 'min', 'max'], 'additionalProperties': False,
                    },
                    'tomas_dia': {'type': 'array', 'items': {'type': 'integer'}},
                    'limites': {
                        'type': 'object',
                        'properties': {k: _NUM for k in LIMITES},
                        'required': list(LIMITES), 'additionalProperties': False,
                    },
                    'avisos': {'type': 'array', 'items': {'type': 'string'}},
                    'pagina': {'type': ['integer', 'null']},
                    'excerto': {'type': 'string', 'description': 'Cópia literal do texto do RCM que sustenta o esquema.'},
                },
                'required': ['descricao', 'indicacao', 'populacao', 'dose', 'tomas_dia',
                             'limites', 'avisos', 'pagina', 'excerto'],
                'additionalProperties': False,
            },
        },
        'exclusoes': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {
                    'populacao': {'type': 'array', 'items': _POPULACAO},
                    'motivo': {'type': 'string'},
                    'excerto': {'type': 'string'},
                },
                'required': ['populacao', 'motivo', 'excerto'], 'additionalProperties': False,
            },
        },
        'notas': {'type': 'array', 'items': {'type': 'string'},
                  'description': 'Ambiguidades, interpretações feitas e o que ficou de fora.'},
    },
    'required': ['nome', 'substancia', 'apresentacao', 'via', 'componente_dose', 'concentracao',
                 'esquemas', 'exclusoes', 'notas'],
    'additionalProperties': False,
}


def _numero(valor):
    return isinstance(valor, (int, float)) and not isinstance(valor, bool) and math.isfinite(valor)


def normalizar_populacao(alternativa):
    """Preenche os valores por omissão (mínimo inclusivo, máximo exclusivo)."""
    completa = {}
    for campo, (flag, omissao) in CAMPOS_POPULACAO.items():
        completa[campo] = alternativa.get(campo)
        completa[flag] = alternativa.get(flag, omissao)
    return completa


def _validar_populacao(populacao, onde, erros):
    if not isinstance(populacao, list) or not populacao:
        erros.append(f'{onde}: «populacao» deve ser uma lista com pelo menos uma alternativa.')
        return
    for i, alternativa in enumerate(populacao):
        if not isinstance(alternativa, dict):
            erros.append(f'{onde}: população {i} inválida.')
            continue
        desconhecidos = set(alternativa) - set(CAMPOS_POPULACAO) - {f for f, _ in CAMPOS_POPULACAO.values()}
        if desconhecidos:
            erros.append(f'{onde}: campos desconhecidos na população: {sorted(desconhecidos)}.')
        p = normalizar_populacao(alternativa)
        for campo in CAMPOS_POPULACAO:
            valor = p[campo]
            if valor is not None and (not _numero(valor) or valor < 0):
                erros.append(f'{onde}: {campo} deve ser um número ≥ 0.')
        for a, b in (('idade_meses_min', 'idade_meses_max'), ('peso_kg_min', 'peso_kg_max')):
            if _numero(p[a]) and _numero(p[b]) and p[a] >= p[b]:
                erros.append(f'{onde}: {a} deve ser menor do que {b}.')


def validar(posologia):
    """Lista de erros de estrutura. Lista vazia = pode ir para o motor de cálculo."""
    erros = []
    for campo in ('id', 'nome', 'apresentacao', 'componente_dose', 'concentracao', 'esquemas'):
        if campo not in posologia:
            erros.append(f'Falta o campo «{campo}».')
    if erros:
        return erros
    if posologia.get('estado', 'por_validar') not in ESTADOS:
        erros.append('«estado» deve ser por_validar ou validado.')
    concentracao = posologia['concentracao']
    if not (isinstance(concentracao, dict) and _numero(concentracao.get('mg')) and concentracao['mg'] > 0
            and isinstance(concentracao.get('por'), str) and concentracao['por'].strip()):
        erros.append('«concentracao» deve ter mg > 0 e a unidade («por»).')
    ids = set()
    for i, esquema in enumerate(posologia['esquemas']):
        onde = f'Esquema {esquema.get("id", i)}'
        if esquema.get('id') in ids:
            erros.append(f'{onde}: identificador repetido.')
        ids.add(esquema.get('id'))
        _validar_populacao(esquema.get('populacao'), onde, erros)
        dose = esquema.get('dose') or {}
        if dose.get('tipo') not in TIPOS_DOSE:
            erros.append(f'{onde}: tipo de dose desconhecido ({dose.get("tipo")}).')
        minimo, maximo = dose.get('min'), dose.get('max')
        if not _numero(maximo) or maximo <= 0:
            erros.append(f'{onde}: dose máxima inválida.')
        elif minimo is not None and (not _numero(minimo) or minimo <= 0 or minimo > maximo):
            erros.append(f'{onde}: dose mínima inválida.')
        tomas = esquema.get('tomas_dia')
        if not isinstance(tomas, list) or not tomas or any(
                isinstance(t, bool) or not isinstance(t, int) or not 1 <= t <= 24 for t in tomas):
            erros.append(f'{onde}: «tomas_dia» deve listar inteiros entre 1 e 24.')
        for chave, valor in (esquema.get('limites') or {}).items():
            if chave not in LIMITES:
                erros.append(f'{onde}: limite desconhecido ({chave}).')
            elif valor is not None and (not _numero(valor) or valor <= 0):
                erros.append(f'{onde}: {chave} deve ser > 0.')
        if not str(esquema.get('excerto', '')).strip():
            erros.append(f'{onde}: falta o excerto do RCM.')
    if not posologia['esquemas'] and not posologia.get('exclusoes'):
        erros.append('Sem esquemas nem exclusões: nada a calcular nem a explicar.')
    for i, exclusao in enumerate(posologia.get('exclusoes', [])):
        _validar_populacao(exclusao.get('populacao'), f'Exclusão {i}', erros)
        if not str(exclusao.get('motivo', '')).strip():
            erros.append(f'Exclusão {i}: falta o motivo.')
    return erros


def _compactar(texto):
    """Remove espaços e acentos para comparar texto vindo de PDFs."""
    texto = unicodedata.normalize('NFKD', texto)
    texto = ''.join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r'\s+', '', texto).casefold().replace('–', '-').replace('—', '-')


def _aparece(numero, texto_compacto):
    candidatos = set()
    for valor in (numero, numero / 1000):  # «4 g» sustenta 4000 mg
        if valor <= 0:
            continue
        if float(valor).is_integer():
            candidatos.add(str(int(valor)))
            candidatos.add(f'{int(valor):,}'.replace(',', '.'))  # «2.400 mg»
        else:
            texto = f'{valor:.4f}'.rstrip('0')
            candidatos.update({texto, texto.replace('.', ',')})
    for candidato in candidatos:
        if re.search(rf'(?<![\d,.]){re.escape(candidato)}(?![\d]|[.,]\d)', texto_compacto):
            return True
    return False


def verificar_fonte(posologia, texto_posologia, texto_identificacao=''):
    """Confirma que cada excerto e cada número de dose estão mesmo no RCM.

    Devolve avisos; uma extração automática com avisos fica bloqueada.
    """
    avisos = []
    seccao = _compactar(texto_posologia)
    for esquema in posologia.get('esquemas', []):
        nome = esquema.get('id') or esquema.get('descricao')
        excerto = _compactar(esquema.get('excerto', ''))
        if excerto and excerto not in seccao:
            avisos.append(f'Esquema {nome}: o excerto não foi encontrado na secção 4.2.')
            excerto = seccao
        # A dose tem de estar no próprio excerto; um limite pode vir de outra frase da secção.
        for numero in (esquema['dose'].get('min'), esquema['dose'].get('max')):
            if _numero(numero) and not _aparece(numero, excerto):
                avisos.append(f'Esquema {nome}: a dose {numero:g} não aparece no excerto citado.')
        for numero in (esquema.get('limites') or {}).values():
            if _numero(numero) and not _aparece(numero, seccao):
                avisos.append(f'Esquema {nome}: o limite {numero:g} não aparece na secção 4.2.')
    for exclusao in posologia.get('exclusoes', []):
        if exclusao.get('excerto') and _compactar(exclusao['excerto']) not in seccao:
            avisos.append(f'Exclusão «{exclusao.get("motivo")}»: o excerto não foi encontrado na secção 4.2.')
    concentracao = (posologia.get('concentracao') or {}).get('mg')
    if texto_identificacao and _numero(concentracao) and not _aparece(
            concentracao, _compactar(texto_identificacao)):
        avisos.append(f'A concentração {concentracao:g} mg não aparece nas secções 1 e 2 do RCM.')
    return avisos
