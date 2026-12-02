# Roteador — do estudo à entrega da task

**Vigente (2026-12-02):** ler AGENTS.md, TODO.md, protocolo `docs/operations/PAE_DUAL_AGENT_HANDOFF.md`, DOT.md, manifesto/TODO gerado e definição/checklist da task. O fluxo é ChatGPT → Dot; não acionar Claude ou agy, nem fazer a própria revisão final. Instruções históricas de PLAYBOOK.md e guia de pesquisa são subordinadas ao protocolo vigente.

1. Confirmar HEAD, dono, fase e primeira task elegível; retomar somente a ativa. Se Dot for dono, relatar e parar.
2. Usar pesquisa/arquitetura já verificadas; implementar no escopo. Para checks, usar taskctl e resource watcher conforme ID atual e mapa reconciliado; investigar e corrigir falhas.
3. Publicar checkpoints automaticamente por commit/push com CAS/fast-forward; código, hashes, evidências e limitações. Handoff `aguardando_validacao_dot` somente após entrega verificada, manifesto ainda não concluído. Parar.
4. Dot assume validação segundo DOT.md; sessões isoladas, correção separada, nova revisão após patches, gates originais, conclusão via planctl e publicação. Dot para sem iniciar sucessora.

Texto copiável: `INSTRUCOES_PROJETO_CHATGPT.md`.

## Checkout fisico em ChatGPT sem rede externa

Se o container nao conseguir clonar o repositorio, usar o workflow [`.github/workflows/chatgpt-snapshot-export.yml`](../../.github/workflows/chatgpt-snapshot-export.yml): exporta um `git archive` do SHA exato como artefato. Baixar o ZIP via conector GitHub, importar em diretório temporario isolado com `python .ai-work/chatgpt-executor/import_snapshot.py --artifact /mnt/data/<zip> --destination /mnt/data/pae-checkout-<SHA> --sha <SHA>` (executando o importador de uma copia confiavel). Ver [SNAPSHOT_BRIDGE.md](SNAPSHOT_BRIDGE.md). A extracao recusa symlinks, traversal e SHA incorreto. **Snapshot e apenas copia de arquivos rastreados, sem `.git`; nao simula um clone.** Rodar testes nele e conferir reports, mas commits continuam pelo conector GitHub.
