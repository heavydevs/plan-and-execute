# TODO.md — controle de passagem ChatGPT → Dot (PAE)

> **Índice operacional, não manifesto de execução.** Estado oficial, dependências e subtasks: `.ai-work/20261028-skill-study-provider-switch/manifest.json` e TODO gerado. Não editar manualmente. Regras: `docs/operations/PAE_DUAL_AGENT_HANDOFF.md` e `DOT.md`.

## Task 018 — implementação/publicação ainda sob ChatGPT

- [ ] **018 — Leases, retomada, cancelamento, reset e limpeza protegida**
  - **Fase operacional:** `chatgpt_implementando`; dono ChatGPT. Ainda não há handoff para Dot.
  - **Manifesto:** `pending`. Baseline do checkpoint: `3cc455905f83a965e3a4ad7c04b1b2fbd9334071`.
  - **Checkpoint anterior:** a sessão ChatGPT relatou 7/7 e gates P1_TESTS_018/P1_018 aprovados localmente, mas a publicação do conjunto de código/evidências foi interrompida. Não considerar esses resultados prova da entrega remota; recuperar/reconciliar o patch e validar arquivos e hashes efetivos antes do handoff.
  - **Checkpoint parcial (2026-12-02):** proteção de ownership no carregamento/cleanup (`planctl.py`), testes negativos novos em `test/optimization/lifecycle_self_test.py` e atualização de `LIFECYCLE.md`. O ZIP anterior não foi recuperado; código reconstruído a partir do HEAD remoto. Os testes novos e os gates originais ainda não foram executados neste HEAD (terminal sem checkout/acesso de rede ao GitHub); não há recibo final. Retomar leases/fencing, efeitos incertos e validação integral, sem antecipar handoff.
  - **Segundo checkpoint parcial (2026-12-02):** validade dos recibos passa a observar entradas declaradas da task e das dependências transitivas no disco, usando o digest existente (sem hash paralelo); alterações não relacionadas não invalidam o recibo. Acrescentados quatro casos de regressão. A execução real dos testes ainda está pendente.
  - **Terceiro checkpoint parcial (2026-12-02):** leases com identidade de início/host/geração, fencing no controlador sob writer lock, revogação antes de cancelar, sinalização por pidfd/handle Windows, recusa de leases remotos/legados incertos e testes novos. Não há comprovação de execução dos gates neste SHA. O teste legado `test_live_runner_is_stopped_by_cancel` cria lease somente por PID; precisa ser reconciliado com o novo contrato sem afrouxar segurança nem ampliar unilateralmente o write_scope. Fontes primárias: https://docs.python.org/3/library/os.html#os.pidfd_open e https://learn.microsoft.com/windows/win32/api/processthreadsapi/nf-processthreadsapi-getprocesstimes.
  - **Próximo passo:** ChatGPT retoma exclusivamente a 018, publica automaticamente implementação/testes/evidências e confirma checks aplicáveis. Somente então publica `aguardando_validacao_dot`. Dot não revisa nem corrige antes disso. A 019 permanece bloqueada até a conclusão da 018.
  - **Mudança operacional (2026-12-02):** Dot substitui Claude, sem alteração de gates, manifesto ou dependências. Configuração/acesso/monitoramento do Dot ainda precisam de confirmação na interface; este commit documental não inicia tarefa de validação.

## Task 015 — concluída (registro histórico)

- [x] **015 — Review and correct assigned context, learned facts and token budgets**
  - **Fase:** `concluida`; manifesto `completed`.
  - Evidência histórica registrada: revisão Claude Opus 5.5, effort xhigh, tier max, sessão `8ccd6a6a-1f45-4ac6-bf83-a3fb2f2a8c4e`, dispatch-4 aprovado sem achados bloqueantes. `015-receipt.json`, P1_TESTS_015 (7/7), P1_015 e check_delivery passaram. O workflow posterior de finalização falhou por caminho de Windows em Linux, não pelos gates.
  - Não reabrir nem alterar recibos históricos por mudança de orquestrador.

## Regra para próximo

ChatGPT inicia/retoma a primeira task elegível somente se não houver outra ativa. Publica handoff e para. Dot somente assume task em `aguardando_validacao_dot`; em `dot_validando_corrigindo` ou bloqueio sob Dot, ChatGPT não avança. Dot conclui via controlador apenas após gates e evidências reais, publica e para. Uma task pendente por dependência não impede seleção de outra elegível quando nenhuma ativa; validação pendente de task ativa bloqueia a fila.
