"""Testes automáticos de todas as posologias em posologias/.

Cada medicamento novo fica coberto sem escrever código:
1. o ficheiro tem de ser válido e cada número tem de estar no RCM;
2. os casos em tests/casos/<id>.json têm de dar o resultado esperado;
3. uma varredura de idades e pesos não pode rebentar nem ultrapassar limites.
"""
import json
import unittest
from functools import lru_cache
from pathlib import Path

from posologia.calculo import calcular
from posologia.esquema import validar, verificar_fonte
from posologia.leitura import preparar

RAIZ = Path(__file__).resolve().parent.parent
POSOLOGIAS = sorted((RAIZ / 'posologias').glob('*.json'))
CASOS = RAIZ / 'tests' / 'casos'


def carregar(caminho):
    return json.loads(caminho.read_text(encoding='utf-8'))


@lru_cache(maxsize=None)
def rcm(documento):
    return preparar((RAIZ / 'rcms' / 'originais' / documento).read_bytes())


class FicheirosDePosologia(unittest.TestCase):
    def test_ha_posologias(self):
        self.assertGreaterEqual(len(POSOLOGIAS), 9)

    def test_estrutura_valida(self):
        for caminho in POSOLOGIAS:
            with self.subTest(caminho.name):
                posologia = carregar(caminho)
                self.assertEqual(posologia['id'], caminho.stem)
                self.assertEqual(validar(posologia), [])

    def test_valores_estao_no_rcm(self):
        for caminho in POSOLOGIAS:
            with self.subTest(caminho.name):
                posologia = carregar(caminho)
                leitura = rcm(posologia['fonte']['documento'])
                self.assertEqual(leitura['sha256'], posologia['fonte']['sha256'], 'O PDF mudou.')
                identificacao = leitura['nome']['texto'] + leitura['composicao']['texto']
                self.assertEqual(verificar_fonte(posologia, leitura['posologia']['texto'], identificacao), [])

    def test_cada_posologia_tem_casos(self):
        for caminho in POSOLOGIAS:
            with self.subTest(caminho.name):
                self.assertTrue((CASOS / caminho.name).exists(), f'Falta tests/casos/{caminho.name}')


class CasosPorMedicamento(unittest.TestCase):
    def test_casos(self):
        for ficheiro in sorted(CASOS.glob('*.json')):
            posologia = carregar(RAIZ / 'posologias' / ficheiro.name)
            for caso in carregar(ficheiro):
                with self.subTest(medicamento=ficheiro.stem, caso=caso['caso']):
                    self.verificar(posologia, caso)

    def verificar(self, posologia, caso):
        resultado = calcular(posologia, caso['idade'], caso['unidade'], caso['peso'])
        self.assertEqual(resultado['estado'], caso['estado'], resultado.get('mensagem'))
        if 'mensagem_contem' in caso:
            self.assertIn(caso['mensagem_contem'], resultado['mensagem'])
        if 'aviso_contem' in caso:
            self.assertTrue(any(caso['aviso_contem'] in a for a in resultado['avisos']), resultado['avisos'])
        if 'esquemas' in caso:
            self.assertEqual([r['esquema'] for r in resultado['resultados']], caso['esquemas'])
        if 'esquema' not in caso:
            return
        esquema = next((r for r in resultado['resultados'] if r['esquema'] == caso['esquema']), None)
        self.assertIsNotNone(esquema, f'Esquema {caso["esquema"]} não aplicado.')
        opcao = next(o for o in esquema['opcoes'] if o['tomas_dia'] == caso['tomas_dia'])
        for campo in ('mg_toma', 'quantidade_toma'):
            if campo in caso:
                for obtido, esperado in zip(opcao[campo], caso[campo]):
                    self.assertAlmostEqual(obtido, esperado, places=2, msg=campo)
        if 'limitado' in caso:
            self.assertEqual(bool(opcao['limitado_por']), caso['limitado'])


class Varredura(unittest.TestCase):
    """Idades de 0 dias a 80 anos e pesos de 1 a 150 kg em todos os medicamentos."""

    IDADES = [(d, 'dias') for d in (0, 7, 27)] + [(m, 'meses') for m in (1, 2, 3, 4, 6, 9, 12, 18, 23)] + \
             [(a, 'anos') for a in (2, 3, 5, 7, 8, 10, 11, 12, 13, 15, 17, 18, 40, 80)]
    PESOS = (1, 2.5, 3.4, 4.9, 5, 5.1, 8, 12, 20, 30, 39.9, 40, 45, 45.1, 60, 90, 150)

    def test_nunca_rebenta_e_respeita_limites(self):
        estados_validos = {'calculado', 'sem_dose'}
        for caminho in POSOLOGIAS:
            posologia = carregar(caminho)
            esquemas = {e['id']: e for e in posologia['esquemas']}
            for idade, unidade in self.IDADES:
                for peso in self.PESOS:
                    with self.subTest(medicamento=caminho.stem, idade=f'{idade} {unidade}', peso=peso):
                        resultado = calcular(posologia, idade, unidade, peso)
                        self.assertIn(resultado['estado'], estados_validos)
                        self.assertTrue(resultado['resultados'] or resultado['mensagem'])
                        for r in resultado['resultados']:
                            limites = esquemas[r['esquema']]['limites']
                            for o in r['opcoes']:
                                minimo, maximo = o['mg_toma']
                                self.assertGreater(minimo, 0)
                                self.assertLessEqual(minimo, maximo)
                                if limites.get('max_mg_toma'):
                                    self.assertLessEqual(maximo, limites['max_mg_toma'] + 1e-6)
                                if limites.get('max_mg_dia'):
                                    self.assertLessEqual(o['mg_dia'][1], limites['max_mg_dia'] + 1e-3)
                                if limites.get('max_mg_kg_dia'):
                                    self.assertLessEqual(o['mg_dia'][1], limites['max_mg_kg_dia'] * peso + 1e-3)


if __name__ == '__main__':
    unittest.main()
