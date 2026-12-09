"""Extrai a posologia de RCMs em PDF com IA e grava em posologias-extraidas/.

Uso:
    python extrair_posologia.py rcms/originais/brufen-sem-acucar-20mg-ml.pdf
    python extrair_posologia.py --todos          # todos os PDFs de rcms/originais
    python extrair_posologia.py --todos --comparar  # mede contra posologias/ revistas

Precisa de credenciais da API do Claude: `ant auth login` ou ANTHROPIC_API_KEY.
As extrações ficam fora de posologias/ até alguém as rever e mover.
"""
import argparse
import json
from pathlib import Path

from posologia.extracao import comparar, extrair
from posologia.fontes import PastaLocal

RAIZ = Path(__file__).parent
SAIDA = RAIZ / 'posologias-extraidas'


def revistas_por_documento():
    revistas = {}
    for caminho in (RAIZ / 'posologias').glob('*.json'):
        dados = json.loads(caminho.read_text(encoding='utf-8'))
        revistas[dados['fonte']['documento']] = dados
    return revistas


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('pdfs', nargs='*', type=Path)
    parser.add_argument('--todos', action='store_true')
    parser.add_argument('--comparar', action='store_true')
    args = parser.parse_args()

    documentos = list(PastaLocal(RAIZ / 'rcms' / 'originais').documentos()) if args.todos else \
        [(p.name, p.read_bytes()) for p in args.pdfs]
    if not documentos:
        parser.error('Indica um PDF ou --todos.')
    SAIDA.mkdir(exist_ok=True)
    revistas = revistas_por_documento() if args.comparar else {}
    for nome, conteudo in documentos:
        try:
            posologia = extrair(conteudo, nome)
        except Exception as erro:  # um PDF problemático não pára o lote
            print(f'✗ {nome}: {erro}')
            continue
        destino = SAIDA / f'{posologia["id"]}.json'
        destino.write_text(json.dumps(posologia, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        estado = 'BLOQUEADA' if posologia.get('bloqueada') else 'ok'
        print(f'{"✓" if estado == "ok" else "!"} {nome} → {destino.relative_to(RAIZ)} [{estado}]')
        for problema in posologia.get('problemas', []):
            print('    ·', problema)
        if nome in revistas:
            for diferenca in comparar(posologia, revistas[nome]) or ['igual à versão revista']:
                print('    ≈', diferenca)


if __name__ == '__main__':
    main()
