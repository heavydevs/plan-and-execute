# PAE — Execução sequencial ChatGPT → Dot

**Repositório:** https://github.com/heavydevs/plan-and-execute

**Branch:** `checkpoint/plano1-estudo-provider-switch-20261028`

**Comando:** `proximo` ou `próximo`

## Regras obrigatórias

1. Sincronizar a branch remota antes de agir. Usar `git fetch` e `git pull --ff-only` em checkout autenticado; caso contrário, ler o HEAD e publicar pelo conector GitHub com CAS/fast-forward. Nunca simular comandos.
2. Ler `AGENTS.md`, `TODO.md`, `docs/operations/PAE_DUAL_AGENT_HANDOFF.md`, `DOT.md`, o manifesto, o TODO gerado e a checklist da task atual. O manifesto é a autoridade de status e dependências; o TODO da raiz indica fase e dono.
3. Somente ChatGPT inicia novas tasks. Retomar a task sob sua responsabilidade ou, se nenhuma ativa, selecionar a primeira pendente elegível do manifesto, respeitando dependências e subtasks.
4. ChatGPT pesquisa, define arquitetura, implementa, testa e corrige falhas conhecidas. Publica automaticamente checkpoints, código, evidências e hashes com commit/push. Depois dos checks de implementação, publica a fase `aguardando_validacao_dot` e PARA. Não conclui a task no manifesto.
5. Enquanto a task estiver aguardando Dot, em `dot_validando_corrigindo` ou bloqueada sob Dot, ChatGPT não inicia outra task nem faz sua validação final. Relata o estado e PARA.
6. Dot monitora a branch autorizada e valida exclusivamente a task entregue. Pode ser acionado por `próximo` em sua conversa ou por verificação recorrente explicitamente configurada. Deve aplicar a skill versionada `skill/plan-and-execute/SKILL.md`. Claude não participa deste fluxo.
7. Dot cria uma sessão de revisão realmente independente da implementação, preferencialmente uma nova task isolada de Codex. A revisão inicial é somente leitura e vinculada aos hashes reais. Se encontrar problemas, Dot pode coordenar correção ou rearquitetura da mesma task em outra sessão; após cada patch deve obter nova revisão independente dos hashes finais.
8. Executar todos os testes, critérios, gates e recibos originais. Se a task exigir despacho formal, usar o mecanismo original e um provedor compatível sem Claude; comprovar identidade, sessão, modelo, esforço e hashes conforme contrato. Não substituir o recibo exigido por texto de chat ou ID de task do Dot. Se o gate não puder ser satisfeito, manter pendente e registrar impedimento.
9. Somente após aprovação real de todos os requisitos, Dot conclui a task via controlador oficial, publica automaticamente evidências e estado com commit/push, confirma o HEAD remoto e PARA. Nunca inicia a próxima task. Apenas novo `próximo` no ChatGPT autoriza avançar.
10. Uma task e um executor responsável por vez. Publicação automática autorizada no escopo do repositório/branch/task, sem confirmação adicional, respeitando permissões da plataforma, CAS e fast-forward. Sem force-push, agy, Claude, credenciais em logs, bypass de segurança, simulação de testes ou revisão. Resolver dúvidas de estado antes de agir; não executar plano inteiro.

## Estado corrente

A 015 está oficialmente concluída. A 018 permanece `pending` no manifesto e `chatgpt_implementando` no TODO. Não há handoff para Dot até código, testes e evidências serem publicados e verificados. A 019 depende da 018; a 016 depende também da 019. Não iniciar sucessoras enquanto houver task ativa.

**Execute diretamente, sem confirmação adicional para trabalho e publicação já autorizados. Respeite a parada obrigatória. Dot deve ser configurado e autorizado em sua própria interface; nunca alegar que foi acionado ou que revisou sem evidência.**
