# volb3

Superfície de volatilidade de opções da B3, a partir de dados públicos.

Pergunta do projeto: no Brasil, a volatilidade implícita prevê a realizada, ou o mercado
cobra um prêmio sistemático?

Teoria e justificativa das decisões: [docs/teoria.md](docs/teoria.md).

## Estado

- [x] Importador do COTAHIST (download, validação, Parquet) e cadeia de opções em SQL
- [ ] Curva de juros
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
uv run volb3 smile 2026-12-23 --rate 0.14   # taxa contínua anual
uv run pytest
```

## Decisões sobre os dados

- **Associação por ISIN.** PETR3 e PETR4 têm a mesma raiz de ticker; o ISIN da opção é o do ativo.
- **Estilo de exercício.** Inferido do sufixo `E` no nome resumido (`BOVAE` = europeia).
  É uma inferência a partir dos dados: em nov/2026, todas as puts de BOVA, PETR e VALE têm o sufixo.
- **Fatiamento por caractere.** O arquivo de 2026 tem um acento em UTF-8 que desloca os bytes da linha.
- **Nada é descartado em silêncio.** Os critérios de liquidez são colunas (`is_traded`, `has_quote`).

## Limitações

- Só 435 de 4.913 pares dia-vencimento têm liquidez para um termo confiável.
- A taxa de juros é informada à mão; ainda não há curva.
- O último negócio da opção e o do ativo podem ter horários diferentes.
- `calendar_days` são dias corridos; a convenção brasileira de 252 dias úteis ainda não foi aplicada.
