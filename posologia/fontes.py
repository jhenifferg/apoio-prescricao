"""De onde vêm os PDFs dos RCM.

Hoje: uma pasta local (``PastaLocal``). Quando houver acesso ao Infomed, basta
uma classe com o mesmo método ``documentos()`` que devolva (nome, bytes do PDF);
o resto do pipeline (leitura → extração → verificação → cálculo) não muda.
"""
from pathlib import Path


class PastaLocal:
    def __init__(self, pasta):
        self.pasta = Path(pasta)

    def documentos(self):
        for caminho in sorted(self.pasta.glob('*.pdf')):
            yield caminho.name, caminho.read_bytes()


class Infomed:
    """Ponto de ligação ao Infomed (extranet.infarmed.pt/INFOMED-fo).

    O Infomed publica o RCM de cada medicamento em PDF, sem API pública
    documentada. Esta classe vai receber a lista de medicamentos a seguir e
    devolver os PDFs descarregados, exatamente como ``PastaLocal``.
    """

    def documentos(self):
        raise NotImplementedError('Ligação ao Infomed ainda não configurada.')
