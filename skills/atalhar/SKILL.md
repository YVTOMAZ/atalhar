---
name: atalhar
description: Use quando repetir a mesma consulta/navegacao/raspagem/comando caro; registra, detecta, pergunta com economia estimada e so cria script com sim.
---

# atalhar — regra de ouro: pergunte antes

Nunca crie atalho, script, bot ou chamada de API nova para uma tarefa
repetida sem perguntar. A pergunta sai de `atalhar propose` (traz economia
estimada, custo de criacao, retorno e riscos) e a resposta do usuario vai
para `atalhar decide <id> sim|nao|depois|nunca`. Voce nunca decide pelo
usuario; `scaffold` so roda apos um "sim" registrado.

## Antes de gastar

`atalhar check <alvo> --tipo <tipo> --json` e siga o `proximo_passo`.
Ferramenta existente primeiro (degrau `ferramenta`).

## As 4 etapas

1. **Registrar**: apos tarefa cara, `atalhar log --tipo <tipo> --alvo <alvo>
   --tokens-entrada N --tokens-saida N --agente <agente> --modelo <modelo>`;
   execucao via atalho com `--origem atalho`; custo do proprio atalhar com
   `--origem atalhar` (custo proprio: a regra conta nele).
2. **Detectar**: `atalhar detect --json` (opcional: `atalhar estimate`).
3. **Perguntar com economia estimada**: `atalhar propose --stdin --check
   <alvo>`; mostre a economia estimada ao usuario; responda com
   `atalhar decide <id> sim|nao|depois|nunca`.
4. **Criar e verificar (so com "sim")**: `atalhar scaffold <id>
   --referencia <arquivo>` e `atalhar verify <slug>`.

## Limites (nunca contornar)

- Login, CAPTCHA, paywall, robots.txt ou termos de uso: nunca contornar.
  Se `check` ou `scaffold` recusarem, pare e avise o usuario.
- Segredo nunca em arquivo versionado ou argumento (so `.env` local,
  fora do git).
- Paridade nao e economia medida: estimativa fica sempre rotulada como
  estimativa.

## Opcional

Se `atalhar report` existir na sua versao (`atalhar --help`), use
`atalhar report --md` para numeros medidos.
