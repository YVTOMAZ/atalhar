# atalhar
A IA para de repetir o caminho caro: detecta tarefas repetidas, pergunta a voce e troca por ferramenta, script ou API que custa menos token, com teste e economia medida.

## Instalação

Requer Python 3.10+, sem dependências externas.

```bash
pip install "git+https://github.com/YVTOMAZ/atalhar@v0.1.0"
atalhar --help
```

## Detectar repeticoes

`atalhar detect` le o livro-caixa local e lista impressoes digitais com N ou mais ocorrencias em J dias e custo medio acima de um minimo (em tokens). Somente leitura: nao cria nem altera o banco.

```bash
atalhar detect --min-ocorrencias 3 --dias 14 --json
```

Saida (exemplo sintetico):

```
impressao     tipo        alvo                  n  dias  tokens/exec   total
a1b2c3d4e5f6  consultar   https://api/x/items   3     1         15.0      45
```

## Inventario de hardware

`atalhar route inventariar` le um inventario declarativo (ou sonda a maquina) e mostra RAM/VRAM/CPU/GPU e modelos instalados.

```bash
atalhar route inventariar --inventario inventario.example.toml --json
```

## Verificar antes de gastar

`atalhar check <alvo>` percorre a escada "existe caminho mais barato?" (ferramenta existente -> dado estruturado -> robots.txt -> gerar script -> IA) e para no primeiro degrau que resolve. Nunca contorna bloqueio.

```bash
atalhar check https://exemplo.test/produtos --json
```

Degraus: `ferramenta`, `dado_estruturado`, `gerar_script`, `ia`. O `check` nao escreve no livro-caixa.

## Perguntar antes de criar

`atalhar propose` transforma um candidato repetido (do `detect`/`estimate`) e, se houver, o resultado do `check` em uma proposta em portugues (modelo 5.3) com vantagem estimada e origem dos numeros. `atalhar decide <id> sim|nao|depois|nunca` grava a resposta do usuario. Sem "sim", nada e criado. O agente nunca decide por voce.

```bash
atalhar propose --stdin --tokens-atalho 150 --tokens-criacao 4000 --json < candidato.json
atalhar decide p-3f9a1c2b7d4e sim --json
```

Exemplo de texto (modelo 5.3, sem emojis):

```
Percebi que repeti esta acao 5 vezes em 14 dias: consultar em api.exemplo.test.
Cada vez a IA gasta cerca de 1240 tokens.
Caminho mais barato: script novo.
Economia estimada: ~12345 tokens por semana (cenarios de quebra: 0%: 12345, 10%: 11000).
Custo unico para criar: ~4000 tokens. Retorno em ~4 execucoes.
Riscos: o site pode mudar; robots.txt: permitido; vou comparar com 3 resultados que a IA ja entregou.
Posso seguir? (sim / nao / depois / nunca para este alvo)
```

Decisoes: `sim` (aprova, proximo passo `atalhar scaffold <id>`), `nao` (bloqueia 30 dias), `depois` (repropoe apos 7 dias), `nunca` (bloqueia o alvo para sempre, revogavel com `--revogar-nunca`). `pode_criar(id)` e True apenas com `sim`. A lista `nunca` e por alvo sanitizado. Nenhuma rede e nenhum arquivo alem do `atalhar.db` e criado pelo `decide`; o `atalhar scaffold` so cria arquivos depois do `sim`.

## Criar o atalho e provar a paridade

`atalhar scaffold <id>` cria `atalhos/<slug>/` apenas quando a proposta recebeu `decide <id> sim`; sem sim, o scaffold nao cria nada: proposta `pendente`, `recusada`, `adiada` ou `nunca` sai com codigo 1 e o diretorio fica intacto. Tambem recusa quando o alvo esta na lista `nunca`, quando o robots.txt proibe, quando o caminho mais barato ja e uma ferramenta existente ou quando o alvo nao e uma URL http(s) publica.

```bash
atalhar scaffold p-3f9a1c2b7d4e --referencia ref.json --json
```

Arquivos gerados:

| Arquivo | Conteudo |
|---|---|
| `atalho.py` | script so com stdlib: le o contrato e busca o alvo |
| `atalho.yaml` | contrato: alvo, entradas, saida esperada, limite de taxa, robots |
| `test_atalho.py` | teste offline do contrato e da extracao |
| `.env.example` | so comentarios e placeholders vazios |
| `referencias/ref-N.json` | copias das referencias que a IA entregou |

Estados do atalho: `rascunho` (criado, ainda nao verificado), `ativo`, `reprovado` e `quebrado`. Nunca sobrescreve: a segunda execucao com o mesmo slug sai com `ja_existe` e nenhum byte muda. O `scaffold` nao faz rede. A paridade e medida contra referencias locais; paridade nao e economia medida.

`atalhar verify <slug>` executa o `atalho.py` gerado com as entradas de cada `referencias/ref-N.json` e compara a saida campo a campo com a referencia. A comparacao e estrita: mesmo tipo e mesmo valor. O limiar padrao e `1.0` (pode ser ajustado no contrato ou com `--limiar`), e a taxa global e a menor taxa entre as referencias. A execucao e um subprocesso sem shell, com ambiente minimo e `--timeout`.

```bash
atalhar verify consultar-api-exemplo-test-3f9a1c --json
```

Resultados: `ativo` (taxa >= limiar, codigo 0), `reprovado` (codigo 1) e `quebrado` apos 3 verificacoes seguidas abaixo do limiar. Sem `sim` registrado ou com o alvo na lista `nunca`, recusa sem executar nada e sai com codigo 1; contrato, referencias ou limiar invalidos saem com codigo 2. O comando atualiza apenas o estado do atalho no livro-caixa e no contrato (escrita atomica), sem tocar em `atalho.py` ou nas referencias. `--mostrar-valores` inclui os valores divergentes na saida. Paridade nao e economia medida.

## Medir a economia

`atalhar report` le o livro-caixa (somente leitura, sem rede) e mostra, por atalho, o **antes** (media das execucoes `origem=ia` da mesma impressao digital) contra o **depois** (execucoes `origem=atalho` mais tokens de `origem=reparo`), a economia medida, o erro da estimativa da proposta e o custo proprio do atalhar. Sem medicao, o campo mostra `sem dados`; nunca um zero inventado.

```bash
atalhar report --ate 2026-12-08T00:00:00Z --md
atalhar report --slug consultar-exemplo-test --json
```

Exemplo com o livro-caixa **sintetico** dos testes (nao e economia real):

| Atalho | Execuções IA | Execuções atalho | Antes (tokens/exec) | Depois (tokens/exec) | Economia medida (tokens) | Paridade |
|---|---|---|---|---|---|---|
| consultar-exemplo-test | 4 | 5 | 1200 | 180 | 5100 | 1.0 |
| raspar-outro-test | 0 | 0 | sem dados | sem dados | sem dados | sem dados |

Convencoes de `origem` lidas pelo relatorio (registre com `atalhar log --origem ...`): `ia`, `atalho`, `reparo`, `criacao` (tokens gastos para criar o atalho) e `atalhar` (custo proprio). O `--json` traz tambem `erro_estimativa` (estimado menos medido); o `--md` traz so numeros medidos, sem estimativa, alvo, impressao digital ou caminho. O slug pode conter o host: use `--sem-nomes` antes de publicar. Sem `atalhar.db`, sai com codigo 2 sem criar arquivos.
