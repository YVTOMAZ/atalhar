# Instalando a regra do atalhar por agente

A regra vive em `skills/atalhar/SKILL.md` (≤ 60 linhas, testada por
`tests/test_skill.py`). Copie ou link o diretorio `atalhar` para onde o seu
agente descobre skills e cole o trecho correspondente no arquivo de memoria
do agente. O agente le a regra inteira quando precisar; o trecho so aponta.

## Instalacao

- Claude Code: copie para `.claude/skills/atalhar/SKILL.md`.
- OpenCode: copie para `.opencode/skills/atalhar/SKILL.md`.
- Codex/agents: copie para `.agents/skills/atalhar/SKILL.md`.
- Ollama (via shell, sem descoberta de skill): o agente roda `atalhar` no
  shell e a regra entra como parte do prompt; use o trecho abaixo no
  prompt de sistema do seu wrapper.

Instale tambem o CLI (`pip install atalhar`) e rode `atalhar init` uma vez.

## Trecho para AGENTS.md (Codex/OpenCode), 12 linhas

```text
Regra atalhar: pergunte antes.
Antes de repetir uma tarefa cara: atalhar check <alvo> --tipo <tipo> --json
e siga proximo_passo (ferramenta existente primeiro).
Depois: atalhar log --tipo <tipo> --alvo <alvo> --tokens-entrada N
--tokens-saida N --agente <agente> --modelo <modelo> (--origem atalho se
via atalho; --origem atalhar para custo do proprio atalhar).
Detectar com atalhar detect --json. Proposta com economia estimada sai de
atalhar propose; a decisao e sempre do usuario: atalhar decide <id>
sim|nao|depois|nunca. Script so com sim (atalhar scaffold <id>
--referencia <arquivo>; atalhar verify <slug>). Nunca contornar login,
CAPTCHA, paywall, robots.txt ou termos de uso; segredo so em .env local.
Regra completa: skills/atalhar/SKILL.md.
```

## Trecho para CLAUDE.md (Claude Code), 14 linhas

```text
Regra atalhar: pergunte antes de criar atalho, script, bot ou API nova.
Antes de gastar: atalhar check <alvo> --tipo <tipo> --json; siga
proximo_passo (ferramenta existente primeiro).
Apos tarefa cara: atalhar log --tipo <tipo> --alvo <alvo>
--tokens-entrada N --tokens-saida N --agente claude --modelo <modelo>
(--origem atalho quando via atalho; --origem atalhar para custo proprio).
Detecao: atalhar detect --json. Proposta com economia estimada:
atalhar propose; decisao do usuario: atalhar decide <id> sim|nao|depois|nunca.
Criacao so apos "sim": atalhar scaffold <id> --referencia <arquivo> e
atalhar verify <slug>. Nunca contornar login, CAPTCHA, paywall, robots.txt
ou termos de uso; segredo so em .env local, fora do git.
Regra completa: skills/atalhar/SKILL.md (instale em .claude/skills/atalhar/).
```

## Custo proprio

Registrar o custo do atalhar nao exige codigo novo: use
`atalhar log --origem atalhar` a cada execucao, incluindo o custo de ler
esta regra (tamanho dela e parte desse custo). Somar e comparar fica para
a ferramenta de relatorio da sua versao.
