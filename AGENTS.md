# AGENTS.md — ChatGPT implementa; Dot valida

**Roteamento vigente (2026-12-02):** ler primeiro `docs/operations/PAE_DUAL_AGENT_HANDOFF.md`, `TODO.md` e `DOT.md`. A skill versionada `skill/plan-and-execute/SKILL.md`, o manifesto, o TODO gerado e a definição/checklist da task preservam autoridade sobre implementação, aceites, gates e status. Instruções antigas em guias, playbooks, CLAUDE.md ou workflows que mandam acionar Claude/agy, revisar a própria implementação, ou avançar sem o gate são superadas pelo protocolo atual. Não desinstalar nem modificar provedores do produto por essa regra operacional.

Repositório: `heavydevs/plan-and-execute`; branch `checkpoint/plano1-estudo-provider-switch-20261028`.

1. Sincronizar antes de agir; checkout limpo e git fetch/pull --ff-only ou conector GitHub com HEAD/CAS. Não simular Git.
2. Manifesto é autoridade de status/dependências; TODO raiz informa fase/dono. Uma task ativa por vez.
3. Somente ChatGPT inicia nova task após `próximo`; retoma a sua ou seleciona primeira elegível. Implementa, testa, publica automaticamente checkpoints e código/evidências. Handoff `aguardando_validacao_dot`, sem status completed, e PARA.
4. Dot é o único responsável pela validação após handoff; seguir DOT.md, sessão revisora isolada, correção separada e nova revisão dos hashes finais. Executar skill PAE e gates originais. Não usar Claude nem agy. Não iniciar outra task.
5. Em fases aguardando Dot, Dot validando/corrigindo ou bloqueada com Dot, ChatGPT só verifica/relata e PARA. Fases Claude legadas não autorizam ação automática.
6. Somente evidências reais e aprovação de todos os gates permitem concluir via planctl, commit/push automático, HEAD confirmado e parada do Dot. Sem force-push, simulação, afrouxamento de gates ou alteração manual de manifesto/checklist.

Estado atual é lido no TODO/manifesto, nunca inferido de ID histórico. A 018 permanece com ChatGPT até handoff publicado.
