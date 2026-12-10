"""Identifica candidatos a regras de dose por peso na secção 4.2 de um RCM."""

import argparse
import json
import re
from pathlib import Path

from rcm import ler_rcm


NUMERO = r"\d+(?:[,.]\d+)?"
POR_PESO = r"mg\s*/\s*kg"
POR_DIA = r"\s*/\s*dia\b"
VETO_NUMERICO = r"(?<![\w/.,])"
PADROES = re.compile(
    rf"{VETO_NUMERICO}(?P<composto>{NUMERO}\s*mg\s*/\s*{NUMERO}\s*{POR_PESO}"
    rf"(?:{POR_DIA})?(?:\s+a\s+{NUMERO}\s*mg\s*/\s*{NUMERO}\s*{POR_PESO}(?:{POR_DIA})?)?)"
    rf"|{VETO_NUMERICO}(?P<primeiro>{NUMERO})(?:\s*[-–]\s*(?P<segundo>{NUMERO}))?"
    rf"\s*{POR_PESO}\b(?P<diaria>{POR_DIA}|\s+de\s+peso\s+corporal\s+por\s+dia\b)?",
    re.IGNORECASE,
)


VERSAO_PROPOSTAS = 2
FREQUENCIA = re.compile(
    r"dividid[oa]s?\s+(?:por|em)\s+([1-9]\d*)\s+doses?\b"
    r"|\b([1-9]\d*)\s*(?:x\s*/?\s*dia|vezes?\s+(?:ao|por)\s+dia)\b",
    re.I,
)
ALTERNATIVA = re.compile(r"\buma\s*\(preferencial\)\s*ou\s*até\s*duas\s+doses", re.I)


def estruturar_regra(tipo, intervalo, contexto, associacao_incerta):
    frequencias = []
    preferencial = None
    if not associacao_incerta:
        frequencias = sorted({int(m[1] or m[2]) for m in FREQUENCIA.finditer(contexto)})
        if ALTERNATIVA.search(contexto) and not frequencias:
            frequencias, preferencial = [1, 2], 1
    pendencias = ['Confirmar indicação, população, apresentação, limites e ajustes no RCM.']
    if intervalo is None:
        pendencias.append('Confirmar a unidade, os limites ou os componentes da dose.')
    if not frequencias:
        pendencias.append('Confirmar a frequência de administração.')
    return {
        'estado': 'pendente_revisao',
        'tipo_calculo': tipo,
        'dose': intervalo,
        'administracoes_por_dia': frequencias,
        'frequencia_preferencial': preferencial,
        'pendencias': pendencias,
    }


def blocos(trechos):
    """Preserva o contexto do parágrafo e as páginas que o sustentam."""
    bloco = []
    for trecho in trechos:
        if trecho['texto'].strip():
            bloco.append(trecho)
        elif bloco:
            yield bloco
            bloco = []
    if bloco:
        yield bloco

INTERVALO_COMPONENTES = re.compile(
    rf"({NUMERO})\s*mg\s*/\s*({NUMERO})\s*{POR_PESO}{POR_DIA}"
    rf"\s+a\s+({NUMERO})\s*mg\s*/\s*({NUMERO})\s*{POR_PESO}{POR_DIA}",
    re.IGNORECASE,
)

FREQUENCIA_APOS_INTERVALO = re.compile(
    r"\s+dividid[oa]s?\s+(?:por|em)\s+([1-9]\d*)\s+doses?\b",
    re.IGNORECASE,
)


def estruturar_intervalo_multicomponente(ocorrencia, excerto):
    intervalo = INTERVALO_COMPONENTES.fullmatch(ocorrencia.group())
    if not intervalo:
        return {}

    minimo_1, minimo_2, maximo_1, maximo_2 = (
        float(valor.replace(",", ".")) for valor in intervalo.groups()
    )
    if not (0 < minimo_1 <= maximo_1 and 0 < minimo_2 <= maximo_2):
        return {}

    frequencia = FREQUENCIA_APOS_INTERVALO.match(excerto, ocorrencia.end())
    return {
        "intervalos_por_componente": [
            {"ordem": 1, "minimo": minimo_1, "maximo": maximo_1, "unidade": "mg/kg/dia"},
            {"ordem": 2, "minimo": minimo_2, "maximo": maximo_2, "unidade": "mg/kg/dia"},
        ],
        "administracoes_por_dia": int(frequencia.group(1)) if frequencia else None,
    }


def propor_regras(leitura):
    secao = leitura['secoes'].get('4.2')
    candidatos = []
    blocos_secao = list(blocos(secao['trechos'] if secao else []))
    for indice, bloco in enumerate(blocos_secao):
        excerto = ' '.join(t['texto'].strip() for t in bloco)
        paginas = sorted({t['pagina'] for t in bloco})
        contexto_populacao = None
        trechos_anteriores = (
            trecho
            for anterior in reversed(blocos_secao[:indice])
            for trecho in reversed(anterior)
        )
        for trecho in trechos_anteriores:
            if trecho['pagina'] != paginas[0]:
                break

            titulo = trecho['texto'].strip()
            if re.fullmatch(r'Crianças\s*<\s*\d+(?:[,.]\d+)?\s*kg', titulo, re.IGNORECASE):
                contexto_populacao = {'texto': titulo, 'pagina': trecho['pagina']}
                break
        ocorrencias = list(PADROES.finditer(excerto))
        for ocorrencia in ocorrencias:
            limites = None
            if ocorrencia['composto']:
                tipo = 'dose_por_peso_multicomponente'
            elif ocorrencia['diaria']:
                tipo = 'dose_diaria_por_peso'
                primeiro = float(ocorrencia['primeiro'].replace(',', '.'))
                segundo = float((ocorrencia['segundo'] or ocorrencia['primeiro']).replace(',', '.'))
                if 0 < primeiro <= segundo:
                    limites = {'minimo': primeiro, 'maximo': segundo, 'unidade': 'mg/kg/dia'}
            else:
                    tipo = 'dose_por_peso_periodicidade_a_confirmar'
            antes = excerto[:ocorrencia.start()].rstrip()
            depois = excerto[ocorrencia.end():]
            papel_expressao = None

            if tipo == 'dose_por_peso_periodicidade_a_confirmar':
                if re.search(r'\bdose\s+única\s+habitual\s+é\s+de$', antes, re.IGNORECASE):
                    papel_expressao = 'intervalo_por_administracao'
                elif (
                    re.search(r'\baté\s+um\s+máximo\s+de$', antes, re.IGNORECASE)
                    and re.match(
                        r'\s+de\s+peso\s+corporal\s+de\s+dose\s+total\s+diária\b',
                        depois,
                        re.IGNORECASE,
                    )
                ):
                    papel_expressao = 'maximo_diario'
            intervalo_por_administracao = None
            maximo_diario = None

            if papel_expressao == 'intervalo_por_administracao':
                minimo = float(ocorrencia['primeiro'].replace(',', '.'))
                segundo = ocorrencia['segundo']
                if segundo is not None:
                    maximo = float(segundo.replace(',', '.'))
                    if 0 < minimo <= maximo:
                        intervalo_por_administracao = {
                            'minimo': minimo,
                            'maximo': maximo,
                            'unidade': 'mg/kg',
                        }
            elif papel_expressao == 'maximo_diario':
                valor = float(ocorrencia['primeiro'].replace(',', '.'))
                if valor > 0 and ocorrencia['segundo'] is None:
                    maximo_diario = {'valor': valor, 'unidade': 'mg/kg/dia'}
            candidatos.append({
                'intervalo_por_administracao': intervalo_por_administracao,
                'maximo_diario': maximo_diario,
                'tipo': tipo,
                'expressao': ocorrencia.group(),
                'papel_expressao': papel_expressao,
                'intervalo': limites,
                'contexto_populacao': contexto_populacao,
                **estruturar_intervalo_multicomponente(ocorrencia, excerto),
                'regra_proposta': estruturar_regra(
                    tipo, limites, excerto[ocorrencia.end():], len(ocorrencias) != 1,
                ),
                'fonte': {'secao': '4.2', 'paginas': paginas, 'excerto': excerto},
            })
    return {
        'versao_propostas': VERSAO_PROPOSTAS,
        'estado': 'pendente_revisao' if candidatos else 'sem_candidatos',
        'secao_4_2_encontrada': bool(secao),
        'paginas_sem_texto': leitura['paginas_sem_texto'],
        'candidatos': candidatos,
    }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pdf', type=Path)
    args = parser.parse_args()
    leitura = ler_rcm(args.pdf.read_bytes())
    saida = {'documento': args.pdf.name, 'sha256': leitura['sha256'], **propor_regras(leitura)}
    print(json.dumps(saida, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
