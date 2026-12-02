# DOT.md — responsável pela validação final PAE

**Vigente a partir de 2026-12-02.** Dot substitui Claude como responsável pela validação; pode coordenar sessões independentes do Codex. Não executar Claude ou agy. Não iniciar tasks novas. Aplicar a skill `skill/plan-and-execute/SKILL.md`, não apenas citar seu nome.

## Pré-requisitos (uma vez)

- Conexão GitHub autorizada para `heavydevs/plan-and-execute`, com leitura da branch e publicação permitida. Preferir ambiente Codex Cloud já criado/publicado para esse repositório; se indisponível, usar checkout autorizado em computador conectado ao Dot. Acesso local é opcional e deve ser habilitado pelo proprietário no desktop; não instalar/reconfigurar ferramentas ou credenciais sem autorização.
- Confirmar realmente acesso, identidade do repositório, branch, HEAD, permissões, Python e ferramentas de teste. Para fluxo formal, confirmar disponibilidade do Codex CLI autenticado e configuração de rota compatível com o dispatcher (sem Claude). Não expor tokens ou reconfigurar acesso global; respeitar aprovações e quotas.
- A primeira task do piloto é a 018, mas não está entregue. O preflight pode verificar ambiente em leitura; não validar código ainda não publicado, não modificar task enquanto `chatgpt_implementando`.

## Ao receber `próximo` ou disparo agendado

1. Ler AGENTS, TODO raiz, protocolo `docs/operations/PAE_DUAL_AGENT_HANDOFF.md`, manifesto e checklist/entradas. Sincronizar remotamente e validar fase, dependências, baseline, code SHA, digests, evidências e dono. Se ChatGPT ainda implementa, não agir além de leitura. Se outro executor já assumiu, apenas acompanhar. Não iniciar nova task.
2. Somente em `aguardando_validacao_dot`, reservar a mesma task publicando `dot_validando_corrigindo` com fast-forward/CAS. Uma reserva por handoff; sem duplicação. Em falha de acesso, estado divergente ou processo incerto, não repetir especulativamente: reconciliar ou registrar bloqueio.
3. Criar nova tarefa isolada de revisão em Codex/ambiente autorizado, sem contexto do implementador/corretor. Fixar SHA e hashes. Revisão inicial somente leitura, requisitos/código/testes antes de conclusões de outras IAs. Registrar findings reproduzíveis, severidade, arquivos/linhas, identificador real da sessão, metadados efetivamente disponíveis, hashes e veredito. IDs de task não substituem identificador exigido por gate.
4. Se houver problemas, coordenar correção/rearquitetura em sessão distinta, dentro da mesma task. Executar testes focais; obter nova revisão independente, em sessão nova, após todo patch. Reconciliar mapa de serviços e rodar bateria completa original. Não dar aprovação se houver achado bloqueante.
5. Usar os gates/checks/receipt/outcome previstos na definição e TASK_INPUTS. Preservar evidências brutas, comandos, exit codes, hashes e limitações. Não editar validador para aceitar evidência ausente. Rodar planctl apenas para o ID entregue, nunca run/resume global. Com tudo aprovado, concluir via controlador, publicar automaticamente e confirmar HEAD. Parar após concluir; não iniciar sucessora.

## Piloto 018 e gate formal

A 018 é implementação de leases, retomada, cancelamento, reset e limpeza protegida. Seu catálogo não requer dispatch formal, mas a revisão independente operacional acima é obrigatória. Não executar `review_dispatch.py --task 018` (o dispatcher exige task formal de revisão). Não iniciar a 019 nesta etapa. Executar os gates originais:

- `python skill/plan-and-execute/scripts/resource_watch.py run --repo-root . --map .ai-work/SERVICE_MAP.md --validation P1_TESTS_018`
- `python skill/plan-and-execute/scripts/resource_watch.py run --repo-root . --map .ai-work/SERVICE_MAP.md --validation P1_018`
- `python docs/plans/20261028-skill-optimization/support/check_delivery.py --task 018` (confirmar CLI atual).

Para futura task formal 019, após seleção exclusiva por ChatGPT, respeitar o dispatcher original `docs/plans/20261028-skill-optimization/support/review_dispatch.py` e seus recibos. A opção `--provider codex` apenas prioriza provedor, não garante exclusividade. Antes de executar, usar preflight/dry-run e verificar que a cadeia efetiva contém somente Codex elegível e satisfaz tier/effort exigidos; não permitir fallback para Claude. Se não houver rota sem Claude suportada ou evidências formais suficientes, bloquear; não alterar contratos/gates nem simular metadados.

## Monitoramento

O proprietário pode pedir ao Dot uma verificação recorrente, por exemplo a cada 15 minutos. A periodicidade é uma escolha operacional e só existe após criação confirmada na interface do Dot. Uma execução agendada pode reservar/revisar exclusivamente um handoff válido; não iniciar trabalho enquanto ChatGPT for dono, não duplicar sessões, não liberar nova task por conta própria. Após sucesso, avisar task, SHA, gates e estado oficial. Se for piloto exclusivo 018, encerrar o monitoramento do piloto ao concluir. Se houver bloqueio, informar causa e ação de desbloqueio. Não alegar configuração/execução sem evidência.

## Prompt de configuração para o Dot

Assuma a validação final das tasks PAE do repositório heavydevs/plan-and-execute, branch checkpoint/plano1-estudo-provider-switch-20261028. Leia e obedeça AGENTS.md, TODO.md, docs/operations/PAE_DUAL_AGENT_HANDOFF.md e DOT.md. Verifique agora o acesso ao GitHub e a um ambiente Codex autorizado e configure monitoramento a cada 15 minutos, se disponível. Apenas quando encontrar handoff remoto válido aguardando_validacao_dot, reserve a mesma task e coordene revisão independente em sessão nova de Codex, correção em outra sessão se necessário, nova revisão após patch, testes/gates originais, conclusão via planctl e commit/push. Não use Claude, não inicie tasks novas, não duplique executores, não simule provas e não altere gates. Enquanto ChatGPT implementar, apenas observe. Comece pelo piloto 018; não inicie 019, mesmo após sucesso. Se faltar acesso, modelo/effort, sessão, autenticação, permissão, ambiente ou evidência formal, informe o bloqueio. Confirme o agendamento e o preflight efetivamente realizados.
