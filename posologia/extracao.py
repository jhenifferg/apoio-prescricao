"""Extração automática: texto do RCM → posologia estruturada, com a API do Claude.

O modelo devolve JSON no formato de ``esquema.JSON_SCHEMA`` (structured outputs).
Depois, sem confiar no modelo, o código:

1. valida a estrutura (``validar``);
2. confirma que cada excerto e cada número de dose estão no PDF (``verificar_fonte``).

Se alguma verificação falhar, a posologia fica marcada como ``bloqueada`` e o
motor não a usa até alguém a rever.
"""
import json
import re
import unicodedata

from .esquema import JSON_SCHEMA, validar, verificar_fonte
from .leitura import preparar

MODELO = 'claude-opus-5-5'

INSTRUCOES = """\
És farmacêutico(a) e vais transcrever a posologia de um RCM português para um formato estruturado.
O resultado alimenta uma calculadora de dose pediátrica com base na idade e no peso, por isso:

- Transcreve só o que o texto diz. Não acrescentes doses de outras fontes nem do teu conhecimento.
- Cria um esquema por população/indicação com dose calculável: por peso (mg_kg_toma, mg_kg_dia) ou fixa (mg_toma, mg_dia).
  As doses referem-se sempre à substância indicada em «componente_dose», em mg.
  Converte g em mg. Se o texto dá ml ou número de unidades, usa os mg que o texto indica entre parênteses.
- «Dose única habitual», «por toma», «x vezes por dia» → por toma. «Dose diária», «/dia», «dividida em N doses» → por dia.
- tomas_dia: lista das frequências admitidas, a preferencial primeiro («de 6 em 6 horas» = 4; «1 a 2 vezes» = [1, 2]).
- Quando o texto diz «até X» sem mínimo, usa min = null e max = X.
- Limites: max_mg_toma, max_mg_dia ou max_mg_kg_dia só quando o texto os declara para essa população.
- População: idade em meses, peso em kg, null quando não há limite. «Dos 3 aos 6 meses» → min 3 (inclusivo), max 6 (exclusivo).
  «De 1 a 2 anos» seguido de «de 3 a 7 anos» → 12 a 36 meses, para não deixar buracos; regista a interpretação em «notas».
  «< 40 kg» → peso_kg_max 40 exclusivo; «≤ 45 kg» → inclusivo; «mais de 3 meses» → mínimo 3 exclusivo.
  Usa várias alternativas na lista «populacao» quando o texto diz «ou» (ex.: ≥ 12 anos, ou 8–12 anos com > 45 kg).
- Esquemas de uma indicação específica levam essa indicação em «indicacao»; os gerais levam null.
- Uma dose de carga ou do 1.º dia é um esquema à parte, com «indicacao» = "Dose inicial (1.º dia)".
- «exclusoes»: populações para as quais o texto diz que não há recomendação, não se deve usar, ou que devem usar outra formulação.
- «excerto»: cópia literal e contínua do texto (pode juntar linhas), suficiente para conferir os números.
- «avisos»: frases curtas que o prescritor deve ver junto ao resultado.
- Ajustes renais e hepáticos: por agora não os estruturas; menciona-os em «notas».
- Se algo for ambíguo, escolhe a leitura mais conservadora e explica em «notas».
"""


def _identificador(nome, apresentacao):
    texto = unicodedata.normalize('NFKD', f'{nome} {apresentacao}')
    texto = ''.join(c for c in texto if not unicodedata.combining(c)).lower()
    return re.sub(r'[^a-z0-9]+', '-', texto).strip('-')[:60]


def _mensagem(rcm):
    partes = []
    for titulo, chave in (('Secção 1 — Nome', 'nome'), ('Secção 2 — Composição', 'composicao'),
                          ('Secção 3 — Forma farmacêutica', 'forma'), ('Secção 4.2 — Posologia', 'posologia')):
        if rcm.get(chave):
            partes.append(f'<{chave} paginas="{rcm[chave]["paginas"]}">\n{rcm[chave]["texto"]}\n</{chave}>')
    return f'Transcreve a posologia deste RCM.\n\n' + '\n\n'.join(partes)


def pedir_ao_claude(rcm, cliente=None):
    """Chama a API e devolve o JSON da posologia (sem id nem fonte)."""
    import anthropic
    cliente = cliente or anthropic.Anthropic()
    resposta = cliente.beta.messages.create(
        model=MODELO,
        max_tokens=16000,
        betas=['server-side-fallback-2026-07-01'],
        fallbacks='default',
        thinking={'type': 'adaptive'},
        output_config={'effort': 'high', 'format': {'type': 'json_schema', 'schema': JSON_SCHEMA}},
        system=INSTRUCOES,
        messages=[{'role': 'user', 'content': _mensagem(rcm)}],
    )
    if resposta.stop_reason == 'refusal':
        raise RuntimeError('O modelo recusou o pedido.')
    if resposta.stop_reason == 'max_tokens':
        raise RuntimeError('A resposta foi cortada (max_tokens).')
    texto = next(b.text for b in resposta.content if b.type == 'text')
    return json.loads(texto)


def extrair(conteudo_pdf, documento, cliente=None):
    """PDF (bytes) → posologia pronta a gravar, já verificada contra o próprio PDF."""
    rcm = preparar(conteudo_pdf)
    if not rcm['posologia']:
        raise ValueError('Não encontrei a secção 4.2 neste PDF. Pode ser digitalizado (sem texto).')
    dados = pedir_ao_claude(rcm, cliente)
    for i, esquema in enumerate(dados.get('esquemas', [])):
        esquema.setdefault('id', f'esquema-{i + 1}')
    posologia = {
        'id': _identificador(dados.get('nome', ''), dados.get('apresentacao', '')),
        **dados,
        'estado': 'por_validar',
        'origem': f'Extração automática ({MODELO}); revisão clínica pendente.',
        'fonte': {'documento': documento, 'sha256': rcm['sha256'], 'secao': '4.2'},
    }
    identificacao = ''.join((rcm[c] or {}).get('texto', '') for c in ('nome', 'composicao'))
    problemas = validar(posologia) + verificar_fonte(posologia, rcm['posologia']['texto'], identificacao)
    if problemas:
        posologia['bloqueada'] = True
        posologia['problemas'] = problemas
    return posologia


def comparar(extraida, referencia):
    """Diferenças entre uma extração e a posologia revista (para medir a qualidade)."""
    diferencas = []
    por_dose = lambda p: {(e['dose']['tipo'], e['dose'].get('min'), e['dose']['max'], tuple(e['tomas_dia']))
                          for e in p.get('esquemas', [])}
    em_falta = por_dose(referencia) - por_dose(extraida)
    a_mais = por_dose(extraida) - por_dose(referencia)
    diferencas += [f'Falta o esquema {d}' for d in sorted(em_falta, key=str)]
    diferencas += [f'Esquema a mais {d}' for d in sorted(a_mais, key=str)]
    if extraida.get('concentracao') != referencia.get('concentracao'):
        diferencas.append(f'Concentração {extraida.get("concentracao")} ≠ {referencia.get("concentracao")}')
    return diferencas
