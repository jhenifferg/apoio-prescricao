"""Lê os PDFs novos ou alterados e adiciona apresentações identificadas ao catálogo."""

from hashlib import sha256
from pathlib import Path
import re
from unicodedata import normalize

from exportar_leitura_rcm import formatar_leitura
from propor_regras_rcm import VERSAO_PROPOSTAS, propor_regras
from rcm import ler_rcm
from sincronizar_catalogo import CATALOGO, bloquear, guardar, indice, ler_json


CONCENTRACAO = re.compile(r'\b\d+(?:[,.]\d+)?\s*(?:mg|g|microgramas?|UI)\b', re.I)
SUBSTANCIA = re.compile(
    r'\b\d+(?:[,.]\d+)?\s*(?:mg|g|microgramas?|UI)\s+de\s+'
    r'([a-zà-ÿ][a-zà-ÿ-]*(?:\s+[a-zà-ÿ-]+){0,4}?)'
    r'(?=\s+como\s+substância|\s*\(|\s+e\s+|[.;,]|$)', re.I,
)


def normalizar(texto):
    return re.sub(r'[^a-z0-9]', '', normalize('NFKD', texto).casefold())


def extrair_apresentacoes(pdf, leitura):
    secoes = leitura['identificacao']
    composicao = ' '.join(secoes.get('composicao', []))
    composicao = re.split(r'excipientes?', composicao, maxsplit=1, flags=re.I)[0]
    substancias = list(dict.fromkeys(s.lower() for s in SUBSTANCIA.findall(composicao)))
    if not substancias:
        return []

    apresentacoes = []
    for linha in secoes.get('nome', []):
        dose = CONCENTRACAO.search(linha)
        if dose is None or re.search(r'\d\s+$', linha[:dose.start()]):
            # Texto com algarismos partidos, como «4 0 mg», exige revisão.
            continue
        nome = linha[:dose.start()].strip(' ,')
        forma = linha[dose.start():].strip()
        chave = normalizar(nome + forma)
        if not nome or not chave:
            continue
        apresentacoes.append({
            'id': 'rcm-' + sha256(chave.encode()).hexdigest()[:20],
            'nome': nome,
            'substancia_ativa': ' + '.join(substancias),
            'apresentacao': forma,
            'fonte_catalogo': f'RCM · {pdf.name}',
        })
    return apresentacoes


def importar(pasta, catalogo):
    origem = pasta / 'rcms' / 'originais'
    leituras = pasta / 'leituras-rcm' / 'automaticas'
    propostas = pasta / 'propostas-rcm' / 'automaticas'
    leituras.mkdir(parents=True, exist_ok=True)
    propostas.mkdir(parents=True, exist_ok=True)
    com_pendencias = False
    with bloquear(catalogo):
        dados = ler_json(catalogo) if catalogo.exists() else {'apresentacoes': []}
        if isinstance(dados, list):
            dados = {'apresentacoes': dados}
        registos = indice(dados['apresentacoes'])
        vistos = dados.setdefault('rcms_processados', {})
        for pdf in sorted(origem.iterdir()):
            if not pdf.is_file() or pdf.suffix.lower() != '.pdf':
                continue
            leitura_path = leituras / (pdf.name + '.txt')
            proposta_path = propostas / (pdf.name + '.json')
            try:
                conteudo = pdf.read_bytes()
                assinatura = sha256(conteudo).hexdigest()
                assinatura_importacao = f'{VERSAO_PROPOSTAS}:{assinatura}'
                if vistos.get(pdf.name) == assinatura_importacao and leitura_path.exists() and proposta_path.exists():
                    print(f'{pdf.name}: já processado')
                    continue
                leitura = ler_rcm(conteudo)
                candidatos = propor_regras(leitura)
                apresentacoes = extrair_apresentacoes(pdf, leitura)
                leitura_path.write_text(formatar_leitura(pdf.name, leitura), encoding='utf-8')
                guardar(proposta_path, {
                    'documento': pdf.name,
                    'sha256': assinatura,
                    'apresentacoes_extraidas': apresentacoes,
                    **candidatos,
                })
            except Exception as erro:
                print(f'{pdf.name}: falha de processamento ({erro})')
                com_pendencias = True
                continue
            adicionadas = 0
            for registo in apresentacoes:
                if registo['id'] not in registos:
                    registos[registo['id']] = registo
                    adicionadas += 1
            if apresentacoes:
                vistos[pdf.name] = assinatura_importacao
                print(f'{pdf.name}: {adicionadas} apresentação(ões) nova(s)')
            else:
                print(f'{pdf.name}: identificação incompleta, verificar o texto extraído')
                com_pendencias = True
            dados['apresentacoes'] = list(registos.values())
            guardar(catalogo, dados)
    return com_pendencias


if __name__ == '__main__':
    raise SystemExit(importar(CATALOGO.parent, CATALOGO))
