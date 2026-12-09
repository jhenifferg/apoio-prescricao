"""Motor único de cálculo: recebe uma posologia estruturada, a idade e o peso.

Não tem nenhuma regra própria de medicamento. Tudo o que muda de um fármaco para
outro vem do ficheiro de posologia (ver ``esquema.py``).
"""
import math

from .esquema import TIPOS_DOSE, normalizar_populacao, validar

MESES_POR_UNIDADE = {'anos': 12, 'meses': 1, 'dias': 12 / 365.25}
IDADE_MAXIMA_MESES = 130 * 12
PESO_MINIMO, PESO_MAXIMO = 0.3, 300


def formatar(valor, casas=2):
    """Número em português, sem zeros desnecessários: 2.5 → «2,5»."""
    texto = f'{valor:,.{casas}f}'.rstrip('0').rstrip('.')
    return texto.replace(',', ' ').replace('.', ',')


def formatar_intervalo(par, casas=2):
    a, b = (formatar(v, casas) for v in par)
    return a if a == b else f'{a}–{b}'


def idade_em_meses(idade, unidade):
    unidade = (unidade or '').strip().lower()
    if unidade not in MESES_POR_UNIDADE:
        raise ValueError('Unidade de idade desconhecida.')
    return idade * MESES_POR_UNIDADE[unidade]


def _dentro(valor, minimo, min_incl, maximo, max_incl):
    if minimo is not None and (valor < minimo or (valor == minimo and not min_incl)):
        return False
    if maximo is not None and (valor > maximo or (valor == maximo and not max_incl)):
        return False
    return True


def corresponde(populacao, idade_meses, peso_kg):
    """True se alguma alternativa da população abrange o doente."""
    for alternativa in populacao:
        p = normalizar_populacao(alternativa)
        if (_dentro(idade_meses, p['idade_meses_min'], p['idade_min_inclusivo'],
                    p['idade_meses_max'], p['idade_max_inclusivo'])
                and _dentro(peso_kg, p['peso_kg_min'], p['peso_min_inclusivo'],
                            p['peso_kg_max'], p['peso_max_inclusivo'])):
            return True
    return False


def descrever_populacao(populacao):
    partes = []
    for alternativa in populacao:
        p = normalizar_populacao(alternativa)
        texto = []
        for nome, unidade, a, ai, b, bi in (
                ('idade', 'meses', p['idade_meses_min'], p['idade_min_inclusivo'],
                 p['idade_meses_max'], p['idade_max_inclusivo']),
                ('peso', 'kg', p['peso_kg_min'], p['peso_min_inclusivo'],
                 p['peso_kg_max'], p['peso_max_inclusivo'])):
            if a is not None:
                texto.append(f'{nome} {"≥" if ai else ">"} {formatar(a)} {unidade}')
            if b is not None:
                texto.append(f'{nome} {"≤" if bi else "<"} {formatar(b)} {unidade}')
        partes.append(' e '.join(texto) or 'todas as idades')
    return ' ou '.join(partes)


def _opcao(posologia, esquema, peso, tomas):
    dose = esquema['dose']
    tipo = dose['tipo']
    maximo = dose['max']
    minimo = dose['min'] if dose.get('min') is not None else maximo
    por_kg = tipo in ('mg_kg_toma', 'mg_kg_dia')
    fator = peso if por_kg else 1
    base = [minimo * fator, maximo * fator]
    diaria = tipo in ('mg_kg_dia', 'mg_dia')
    toma = [v / tomas for v in base] if diaria else base[:]

    unidade = TIPOS_DOSE[tipo]
    conta = [f'{formatar_intervalo((minimo, maximo), 3)} {unidade}']
    if por_kg:
        conta.append(f'× {formatar(peso)} kg = {formatar_intervalo(base, 1)} mg{"/dia" if diaria else " por toma"}')
    if diaria:
        divisao = 'em toma única' if tomas == 1 else f'÷ {tomas} tomas'
        conta.append(f'{divisao} = {formatar_intervalo(toma, 1)} mg por toma')

    limites = esquema.get('limites') or {}
    tetos = []
    if limites.get('max_mg_toma'):
        tetos.append((limites['max_mg_toma'], f'máximo de {formatar(limites["max_mg_toma"])} mg por toma'))
    if limites.get('max_mg_dia'):
        tetos.append((limites['max_mg_dia'] / tomas, f'máximo de {formatar(limites["max_mg_dia"])} mg/dia'))
    if limites.get('max_mg_kg_dia'):
        teto_dia = limites['max_mg_kg_dia'] * peso
        tetos.append((teto_dia / tomas, f'máximo de {formatar(limites["max_mg_kg_dia"])} mg/kg/dia '
                                         f'({formatar(teto_dia, 1)} mg/dia)'))
    limitado_por = []
    for teto, texto in sorted(tetos):
        if toma[1] > teto + 1e-9:
            toma[1] = teto
            limitado_por.append(texto)
        if toma[0] > toma[1]:
            toma[0] = toma[1]
    if limitado_por:
        conta.append(f'limitado pelo {limitado_por[0]} → {formatar_intervalo(toma, 1)} mg por toma')

    concentracao = posologia['concentracao']
    volume = [v / concentracao['mg'] for v in toma]
    por = concentracao['por']
    plural = por if por == 'mL' or volume[1] <= 1 else por + 's'
    conta.append(f'÷ {formatar(concentracao["mg"])} mg/{por} = {formatar_intervalo(volume)} {plural}')
    return {
        'tomas_dia': tomas,
        'intervalo_horas': round(24 / tomas, 2),
        'mg_toma': [round(v, 3) for v in toma],
        'mg_dia': [round(v * tomas, 3) for v in toma],
        'quantidade_toma': [round(v, 3) for v in volume],
        'unidade_quantidade': por,
        'limitado_por': limitado_por,
        'conta': ' '.join(conta),
    }


def calcular(posologia, idade, unidade_idade, peso_kg):
    """Escolhe os esquemas aplicáveis e calcula a dose para cada um.

    Devolve sempre um dicionário com ``estado``:
    ``calculado`` | ``sem_dose`` | ``dados_em_falta`` | ``dados_invalidos`` | ``posologia_invalida``.
    """
    resposta = {
        'medicamento': posologia.get('nome'),
        'apresentacao': posologia.get('apresentacao'),
        'validado': posologia.get('estado') == 'validado',
        'resultados': [],
        'avisos': [],
    }
    erros = validar(posologia)
    if erros:
        return dict(resposta, estado='posologia_invalida',
                    mensagem='A posologia deste medicamento tem erros e não pode ser usada.', erros=erros)

    em_falta = [nome for nome, valor in (('idade', idade), ('peso', peso_kg)) if valor is None]
    if em_falta:
        return dict(resposta, estado='dados_em_falta',
                    mensagem='Indica ' + ' e '.join(f'o {c}' if c == 'peso' else f'a {c}' for c in em_falta) + '.')
    for valor in (idade, peso_kg):
        if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
            return dict(resposta, estado='dados_invalidos', mensagem='A idade e o peso têm de ser números.')
    try:
        idade_meses = idade_em_meses(idade, unidade_idade)
    except ValueError as erro:
        return dict(resposta, estado='dados_invalidos', mensagem=str(erro))
    if not 0 <= idade_meses <= IDADE_MAXIMA_MESES:
        return dict(resposta, estado='dados_invalidos', mensagem='Confirma a idade.')
    if not PESO_MINIMO <= peso_kg <= PESO_MAXIMO:
        return dict(resposta, estado='dados_invalidos', mensagem='Confirma o peso (em kg).')

    exclusoes = [e for e in posologia.get('exclusoes', [])
                 if corresponde(e['populacao'], idade_meses, peso_kg)]
    aplicaveis = [e for e in posologia['esquemas'] if corresponde(e['populacao'], idade_meses, peso_kg)]

    if not aplicaveis:
        if exclusoes:
            mensagem = exclusoes[0]['motivo']
        else:
            faixas = '; '.join(descrever_populacao(e['populacao']) for e in posologia['esquemas'])
            mensagem = 'O RCM não indica dose para esta idade e peso.'
            resposta['faixas_do_rcm'] = faixas
        return dict(resposta, estado='sem_dose', mensagem=mensagem,
                    excerto=exclusoes[0].get('excerto') if exclusoes else None)

    resposta['avisos'] = [e['motivo'] for e in exclusoes]
    for esquema in aplicaveis:
        resposta['resultados'].append({
            'esquema': esquema['id'],
            'descricao': esquema['descricao'],
            'indicacao': esquema.get('indicacao'),
            'ate': esquema['dose'].get('min') is None,
            'avisos': esquema.get('avisos', []),
            'pagina': esquema.get('pagina'),
            'excerto': esquema['excerto'],
            'opcoes': [_opcao(posologia, esquema, peso_kg, t) for t in esquema['tomas_dia']],
        })
    # Esquemas gerais primeiro; os de uma indicação específica ficam como alternativas.
    resposta['resultados'].sort(key=lambda r: r['indicacao'] is not None)
    return dict(resposta, estado='calculado')
