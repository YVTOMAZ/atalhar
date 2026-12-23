# Changelog

Todas as mudancas notaveis deste projeto serao documentadas neste arquivo.

O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

## [Unreleased]

## [0.1.0] - 2026-12-23

### Added
- Esqueleto inicial do pacote `atalhar` (CLI, livro-caixa SQLite, impressao digital, adaptador OpenCode).
- `atalhar detect`: lista tarefas repetidas e caras do livro-caixa (somente leitura), com `docs/calibracao.md`.
- `atalhar estimate`: estimativa de economia em tokens (cenarios de quebra, retorno, dinheiro opcional via `precos.toml`) e `precos.example.toml`.
- `atalhar route inventariar`: inventario declarativo de hardware/modelos com sonda minima (base do plano por fase).
- `atalhar check`: escada ferramenta existente -> dado estruturado -> robots.txt -> script -> IA, sem rede nos testes.
- `atalhar propose` e `atalhar decide`: proposta no modelo 5.3 com vantagem estimada e origem dos numeros, registro de decisoes e lista 'nunca' por alvo; sem 'sim' nada e criado.
- `atalhar scaffold`: cria `atalhos/<slug>/` (`atalho.py`, `atalho.yaml`, `test_atalho.py` e `.env.example` com placeholders) somente com 'sim' registrado, sem sobrescrever arquivos; `test_atalho.py` e o `scaffold` nao fazem rede; o `atalho.py` busca o alvo e so roda pelo `verify` ou pelo usuario.
- `atalhar verify`: confere a paridade do atalho contra as referencias locais (comparacao estrita, limiar padrao 1.0, taxa global = menor taxa), atualiza os estados `ativo`/`reprovado`/`quebrado` no livro-caixa e no contrato sem tocar no script; sem 'sim' recusa.
- `atalhar report`: antes x depois medidos por atalho, economia medida, erro da estimativa, taxas de paridade/quebra/'sim' e custo proprio do atalhar, somente leitura e sem rede; `--md` exporta tabela so com numeros medidos (`sem dados` onde falta medicao) e `--sem-nomes` oculta os slugs.
### Fixed
- Saida de texto do `estimate` exibe percentual do cenario corretamente (10%, 30%) e tokens inteiros.
- `estimate` retorna codigo 2 quando `--precos` aponta para arquivo invalido ou modelo inexistente.

[Unreleased]: https://github.com/YVTOMAZ/atalhar/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/YVTOMAZ/atalhar/releases/tag/v0.1.0
