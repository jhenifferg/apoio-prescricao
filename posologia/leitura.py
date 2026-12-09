"""Leitura de RCMs em PDF: texto por página e recorte das secções relevantes.

Usa o pypdfium2 (preserva melhor o espaçamento e a ordem das tabelas) e recorre
ao pypdf quando o primeiro não está disponível ou falha.
"""
from hashlib import sha256
from io import BytesIO
import re

# Carimbo de aprovação que o Infarmed põe em cada página.
CARIMBO = re.compile(r'^\s*(APROV\s*ADO\s+EM|\d{2}\s*-\s*\d{2}\s*-\s*\d\s*\d\s*\d\s*\d|INFARM\s*ED)\s*$', re.I)
# «4.2 Posologia…» — número com ponto seguido de palavra com maiúscula inicial.
TITULO_SECCAO = re.compile(r'^\s*(\d{1,2})\.(\d{1,2})\.?\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]')
# «2. COMPOSIÇÃO…» ou «2 - COMPOSIÇÃO…» — títulos de topo em maiúsculas.
TITULO_TOPO = re.compile(r'^\s*(\d{1,2})\s*[.\-]\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ][A-ZÁÉÍÓÚÂÊÔÃÕÇ ,]{3,}$')


def _paginas_pdfium(conteudo):
    import pypdfium2 as pdfium
    documento = pdfium.PdfDocument(conteudo)
    try:
        return [documento[i].get_textpage().get_text_range() for i in range(len(documento))]
    finally:
        documento.close()


def _paginas_pypdf(conteudo):
    from pypdf import PdfReader
    return [pagina.extract_text() or '' for pagina in PdfReader(BytesIO(conteudo)).pages]


def ler_pdf(conteudo):
    """Devolve o SHA-256 e o texto limpo de cada página."""
    if not conteudo.startswith(b'%PDF'):
        raise ValueError('O ficheiro não é um PDF.')
    try:
        brutas = _paginas_pdfium(conteudo)
    except Exception:  # pypdfium2 ausente ou PDF que só o pypdf aceita
        brutas = _paginas_pypdf(conteudo)
    paginas = []
    for numero, texto in enumerate(brutas, start=1):
        # O pdfium marca hífenes de fim de linha com U+FFFE.
        texto = texto.replace('\ufffe', '-').replace('\x02', '-').replace('\r\n', '\n').replace('\r', '\n')
        linhas = [l.rstrip() for l in texto.split('\n')]
        linhas = [l for l in linhas if not CARIMBO.match(l)]
        paginas.append({'pagina': numero, 'texto': '\n'.join(linhas)})
    return {
        'sha256': sha256(conteudo).hexdigest(),
        'paginas': paginas,
        'paginas_sem_texto': [p['pagina'] for p in paginas if not p['texto'].strip()],
    }


def _linhas(leitura):
    for pagina in leitura['paginas']:
        for linha in pagina['texto'].split('\n'):
            yield pagina['pagina'], linha


def seccao(leitura, numero):
    """Recorta a secção «numero» (ex.: '4.2' ou '2') até ao título seguinte.

    Devolve {'texto', 'paginas'} ou None quando o título não é encontrado.
    """
    maior, _, menor = numero.partition('.')
    recolha, paginas, dentro = [], set(), False
    for pagina, linha in _linhas(leitura):
        sub = TITULO_SECCAO.match(linha)
        topo = TITULO_TOPO.match(linha) if not sub else None
        if not dentro:
            if menor and sub and (sub[1], sub[2]) == (maior, menor):
                dentro = True
            elif not menor and topo and topo[1] == maior:
                dentro = True
            else:
                continue
        elif sub and (sub[1], sub[2]) != (maior, menor):
            break
        elif topo and topo[1] != maior:
            break
        recolha.append(linha)
        paginas.add(pagina)
    if not recolha:
        return None
    texto = re.sub(r'\n{3,}', '\n\n', '\n'.join(recolha)).strip()
    return {'texto': texto, 'paginas': sorted(paginas)}


def preparar(conteudo):
    """Tudo o que o extrator precisa: identificação, composição e posologia."""
    leitura = ler_pdf(conteudo)
    return {
        'sha256': leitura['sha256'],
        'paginas_sem_texto': leitura['paginas_sem_texto'],
        'nome': seccao(leitura, '1'),
        'composicao': seccao(leitura, '2'),
        'forma': seccao(leitura, '3'),
        'posologia': seccao(leitura, '4.2'),
    }
