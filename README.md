# Apoio à prescrição pediátrica

ideia: médico consiga ver a dose calculada, perceber de onde veio e conferir a regra no RCM.

## o ecrã

| Dados do caso | Resultado para rever |
| --- | --- |
| **Episódio** · idade e peso | **Dose por administração** e frequência |
| **Medicamento** · indicação, via e apresentação | **Como foi calculada** · dados usados, conta e limite, se aplicado |
| **Dados adicionais** · só os pedidos pela regra | **Fonte** · excerto e versão do RCM |

```mermaid
flowchart TD
    A["confirmar dados do episódio"] --> B["escolher medicamento e indicação"]
    B --> C{"dados completos e regra aplicável?"}
    C -->|sim| D["mostrar dose, conta e excerto do RCM"]
    C -->|não| E["mostrar o que impede o cálculo"]
```

 o esboço em streamlit para ver o fluxo e pegamos num dos medicamentos que já foram separados. escolhemos uma indicação e uma apresentação, revemos a regra com a equipa clínica e preparamos três casos fictícios.

- [ ] **caso completo** — a dose e a frequência batem certo com o resultado esperado.
- [ ] **falta um dado** — o ecrã diz qual é o campo em falta e suspende o cálculo.
- [ ] **caso fora da regra** — o ecrã explica porque é que aquele caso fica sem resultado.

regra definir um limite de dose, acrescentamos um caso que chegue a esse limite.

separar o cálculo da interface. A app web em React envia o caso à API em python, que aplica a regra validada e devolve o resultado. Para o primeiro teste, os dados do episódio vêm de uma simulação.

## Protótipo web

Executa `python3 web_app.py` e abre <http://127.0.0.1:8765>. Usa apenas casos fictícios.

## Propostas a partir de um RCM

Instala as dependências com `python -m pip install -r requirements.txt`. No protótipo web, abre **Extrair propostas de um RCM**, carrega um PDF até 10 MB e descarrega o JSON para revisão. Também podes usar `python propor_regras_rcm.py caminho/para/rcm.pdf`.

A extração procura expressões de dose por peso na secção 4.2 de PDFs com texto. Regista o excerto, as páginas e o SHA-256 do documento. As propostas ficam separadas do catálogo e o motor de cálculo continua a usar as regras configuradas nesse catálogo. Indicações, condições de aplicação e frequências precisam de revisão. PDFs digitalizados podem exigir OCR.
