"""Servidor local do protótipo. Executar com: python3 web_app.py

Usa as posologias de posologias/ (revistas) e posologias-extraidas/ (extração
automática, por validar). Casos fictícios apenas.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import unquote

from posologia.calculo import calcular

RAIZ = Path(__file__).parent
WEB = RAIZ / 'web'
PASTAS = {'revista': RAIZ / 'posologias', 'automatica': RAIZ / 'posologias-extraidas'}
FICHEIROS = {'/': ('index.html', 'text/html'), '/style.css': ('style.css', 'text/css'),
             '/app.js': ('app.js', 'text/javascript')}
LIMITE_PDF = 10 * 1024 * 1024


def carregar_posologias():
    """Revistas primeiro; extrações automáticas só se passaram nas verificações."""
    posologias = {}
    for origem, pasta in PASTAS.items():
        for caminho in sorted(pasta.glob('*.json')):
            try:
                dados = json.loads(caminho.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if dados.get('bloqueada') or dados.get('id') in posologias:
                continue
            posologias[dados['id']] = dict(dados, origem_ficheiro=origem)
    return posologias


def resumo(p):
    return {'id': p['id'], 'nome': p['nome'], 'substancia': p.get('substancia', ''),
            'apresentacao': p['apresentacao'], 'validado': p.get('estado') == 'validado',
            'automatica': p['origem_ficheiro'] == 'automatica'}


class Handler(BaseHTTPRequestHandler):
    def responder(self, corpo, tipo, status=200):
        self.send_response(status)
        self.send_header('Content-Type', tipo)
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(corpo)

    def json(self, dados, status=200):
        self.responder(json.dumps(dados, ensure_ascii=False).encode(), 'application/json; charset=utf-8', status)

    def corpo(self, limite):
        tamanho = int(self.headers.get('Content-Length', 0))
        if not 0 < tamanho <= limite:
            raise ValueError('Pedido demasiado grande ou vazio.')
        return self.rfile.read(tamanho)

    def do_GET(self):
        if self.path == '/api/medicamentos':
            lista = sorted((resumo(p) for p in carregar_posologias().values()), key=lambda m: m['nome'].lower())
            self.json(lista)
        elif self.path in FICHEIROS:
            nome, tipo = FICHEIROS[self.path]
            self.responder((WEB / nome).read_bytes(), tipo + '; charset=utf-8')
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path == '/api/calcular':
            self.calcular()
        elif self.path == '/api/extrair':
            self.extrair()
        else:
            self.send_error(404)

    def calcular(self):
        try:
            pedido = json.loads(self.corpo(4096))
            posologia = carregar_posologias()[pedido['medicamento']]
        except (ValueError, KeyError, TypeError):
            self.json({'estado': 'dados_invalidos', 'mensagem': 'Pedido inválido.'}, 400)
            return
        resultado = calcular(posologia, pedido.get('idade'), pedido.get('unidade'), pedido.get('peso'))
        resultado['fonte'] = posologia.get('fonte', {})
        resultado['automatica'] = posologia['origem_ficheiro'] == 'automatica'
        self.json(resultado)

    def extrair(self):
        from posologia.extracao import extrair
        if self.headers.get_content_type() != 'application/pdf':
            self.json({'erro': 'Envia um ficheiro PDF.'}, 415)
            return
        nome = Path(unquote(self.headers.get('X-Nome-Ficheiro', 'rcm.pdf'))).name
        try:
            posologia = extrair(self.corpo(LIMITE_PDF), nome)
        except ValueError as erro:
            self.json({'erro': str(erro)}, 400)
            return
        except Exception as erro:  # credenciais em falta, rede, etc.
            self.json({'erro': f'A extração automática não está disponível: {type(erro).__name__}. '
                               'Confirma as credenciais da API do Claude (ant auth login ou ANTHROPIC_API_KEY).'}, 503)
            return
        PASTAS['automatica'].mkdir(exist_ok=True)
        destino = PASTAS['automatica'] / f'{posologia["id"]}.json'
        destino.write_text(json.dumps(posologia, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        self.json({'id': posologia['id'], 'nome': posologia.get('nome'), 'apresentacao': posologia.get('apresentacao'),
                   'bloqueada': bool(posologia.get('bloqueada')), 'problemas': posologia.get('problemas', []),
                   'esquemas': len(posologia.get('esquemas', []))})


if __name__ == '__main__':
    print('Abre http://127.0.0.1:8765', flush=True)
    ThreadingHTTPServer(('127.0.0.1', 8765), Handler).serve_forever()
