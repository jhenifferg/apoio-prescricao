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

## Como funciona agora

```mermaid
flowchart LR
    A["RCM em PDF<br/>(pasta local; Infomed no futuro)"] --> B["leitura do texto<br/>secções 1, 2 e 4.2"]
    B --> C["extração com IA<br/>→ posologia em JSON"]
    C --> D{"verificação automática<br/>números e excertos estão no PDF?"}
    D -->|sim| E["posologia por validar"]
    D -->|não| F["bloqueada para revisão"]
    E --> G["motor de cálculo único<br/>idade + peso → dose"]
```

- `posologia/leitura.py` lê o PDF e recorta as secções 1, 2 e 4.2.
- `posologia/extracao.py` pede ao Claude a posologia no formato de `posologia/esquema.py` e verifica o resultado contra o próprio PDF.
- `posologia/calculo.py` é o único motor de cálculo. Não tem regras de medicamentos: tudo vem do ficheiro de posologia.
- `posologias/` tem as 9 posologias da amostra, já conferidas contra os PDFs (estado «por validar» até revisão clínica).
- `tests/casos/` tem os casos esperados de cada medicamento.

### Acrescentar um medicamento

1. Coloca o PDF em `rcms/originais/`.
2. Corre `python3 extrair_posologia.py rcms/originais/<ficheiro>.pdf` (precisa de `ant auth login` ou `ANTHROPIC_API_KEY`). O resultado fica em `posologias-extraidas/`. No protótipo web também podes carregar o PDF em «Adicionar medicamento a partir de um RCM».
3. Revê o JSON e move-o para `posologias/`.
4. Cria `tests/casos/<id>.json` com 3 a 5 casos (idade, peso, dose esperada) tirados do RCM.
5. Corre `python3 -m pytest`. Os testes validam o ficheiro, confirmam que cada dose está no PDF, correm os casos e varrem idades de 0 dias a 80 anos e pesos de 1 a 150 kg.

`python3 extrair_posologia.py --todos --comparar` volta a extrair a amostra inteira e mostra as diferenças face às posologias revistas.

## Protótipo web

Executa `python3 web_app.py` e abre <http://127.0.0.1:8765>. Indica idade e peso, escolhe o medicamento e a dose aparece logo. «Como foi calculado» mostra a conta e o excerto do RCM. Usa apenas casos fictícios.

## Versão anterior

`app.py` (Streamlit), `motor.py`, `medicamentos.json`, `propor_regras_rcm.py` e `importar_rcms.py` são da versão com regras por expressões regulares e ficam por agora para comparação.
