# volb3

Superfície de volatilidade de opções da B3, a partir de dados públicos.

Pergunta do projeto: no Brasil, a volatilidade implícita prevê a realizada, ou o mercado
cobra um prêmio sistemático?

## Estado

- [x] Importador do COTAHIST (download, validação, Parquet) e cadeia de opções em SQL
- [x] Curva DI x pré e dias úteis em base 252
- [x] Termo por paridade put-call e filtro de spread
- [x] Motor em C++ (pybind11): Black-76 e volatilidade implícita
- [ ] Opção americana
- [ ] Superfície SVI com testes de arbitragem
- [ ] Estudo implícita x realizada, fora da amostra

## Como rodar

Requer `uv` e um compilador C++20.

```bash
uv sync
uv run volb3 import 2025 2026   # --refresh baixa de novo o ano corrente
uv run volb3 summary
uv run volb3 rates 2025 2026    # curva DI de cada pregão; demora, a B3 limita os pedidos
uv run volb3 smile 2026-12-23
uv run volb3 dashboard          # painel no navegador, só neste computador
uv run pytest
```

## Decisões sobre os dados

- **Associação por ISIN.** PETR3 e PETR4 têm a mesma raiz de ticker; o ISIN da opção é o do ativo.
- **Estilo de exercício.** Inferido do sufixo `E` no nome resumido (`BOVAE` = europeia).
  É uma inferência a partir dos dados: em nov/2026, todas as puts de BOVA, PETR e VALE têm o sufixo.
- **Fatiamento por caractere.** O arquivo de 2026 tem um acento em UTF-8 que desloca os bytes da linha.
- **Dias úteis bancários.** 24 e 31/12 contam, mesmo sem pregão, como na taxa DI. O calendário bate com os dias
  úteis publicados pela B3 em todos os 133.668 vértices de 2025 e 2026.
- **Nada é descartado em silêncio.** Os critérios de liquidez são colunas (`is_traded`, `has_quote`).

## Limitações

- Só 435 de 4.913 pares dia-vencimento têm liquidez para um termo confiável.
- O último negócio da opção e o do ativo podem ter horários diferentes.
