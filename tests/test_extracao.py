"""Pipeline de extração com um cliente falso (não usa a API nem a rede)."""
import copy
import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from posologia.extracao import comparar, extrair

RAIZ = Path(__file__).resolve().parent.parent


class ClienteFalso:
    """Imita client.beta.messages.create devolvendo um JSON preparado."""

    def __init__(self, dados):
        self.pedidos = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self.dados = dados

    def _create(self, **pedido):
        self.pedidos.append(pedido)
        bloco = SimpleNamespace(type='text', text=json.dumps(self.dados, ensure_ascii=False))
        return SimpleNamespace(stop_reason='end_turn', content=[bloco])


def resposta_modelo(referencia):
    dados = copy.deepcopy(referencia)
    for campo in ('id', 'estado', 'origem', 'fonte'):
        dados.pop(campo)
    return dados


class Extracao(unittest.TestCase):
    def setUp(self):
        self.referencia = json.loads((RAIZ / 'posologias' / 'ben-u-ron-xarope-40.json').read_text(encoding='utf-8'))
        self.pdf = (RAIZ / 'rcms' / 'originais' / self.referencia['fonte']['documento']).read_bytes()

    def test_extracao_fiel_passa_as_verificacoes(self):
        cliente = ClienteFalso(resposta_modelo(self.referencia))
        posologia = extrair(self.pdf, 'ben-u-ron.pdf', cliente)
        self.assertNotIn('bloqueada', posologia)
        self.assertEqual(posologia['fonte']['sha256'], self.referencia['fonte']['sha256'])
        self.assertEqual(comparar(posologia, self.referencia), [])
        pedido = cliente.pedidos[0]
        self.assertEqual(pedido['model'], 'claude-opus-5-5')
        self.assertIn('4.2 Posologia', pedido['messages'][0]['content'])
        self.assertEqual(pedido['output_config']['format']['type'], 'json_schema')

    def test_numero_inventado_bloqueia(self):
        dados = resposta_modelo(self.referencia)
        dados['esquemas'][0]['dose']['max'] = 25  # não está no RCM
        posologia = extrair(self.pdf, 'ben-u-ron.pdf', ClienteFalso(dados))
        self.assertTrue(posologia['bloqueada'])
        self.assertTrue(any('25' in p for p in posologia['problemas']))
        self.assertTrue(comparar(posologia, self.referencia))

    def test_excerto_inventado_bloqueia(self):
        dados = resposta_modelo(self.referencia)
        dados['esquemas'][0]['excerto'] = 'Dar 10 mg/kg a qualquer idade.'
        posologia = extrair(self.pdf, 'ben-u-ron.pdf', ClienteFalso(dados))
        self.assertTrue(posologia['bloqueada'])

    def test_estrutura_invalida_bloqueia(self):
        dados = resposta_modelo(self.referencia)
        dados['esquemas'][0]['tomas_dia'] = []
        posologia = extrair(self.pdf, 'ben-u-ron.pdf', ClienteFalso(dados))
        self.assertTrue(posologia['bloqueada'])

    def test_pdf_invalido(self):
        with self.assertRaises(ValueError):
            extrair(b'nao sou um pdf', 'x.pdf', ClienteFalso({}))


if __name__ == '__main__':
    unittest.main()
