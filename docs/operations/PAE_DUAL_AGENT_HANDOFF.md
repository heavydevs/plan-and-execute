# PAE — protocolo operacional ChatGPT → Dot

**Vigência:** decisão do proprietário em 2026-12-02. Repositório `heavydevs/plan-and-execute`; branch `checkpoint/plano1-estudo-provider-switch-20261028`. Substitui integralmente o roteamento operacional ChatGPT → Claude de 2026-11-23 e os roteamentos históricos por GitHub Actions, outro ChatGPT ou Antigravity. O arquivo mantém o nome para compatibilidade de links. Claude não será acionado neste fluxo; não remover suporte a provedores do produto nem alterar gates por esta decisão operacional.

## 1. Autoridade e sincronização

- Fonte oficial: `.ai-work/20261028-skill-study-provider-switch/manifest.json`; alterar status/subtasks somente via controlador oficial `planctl`. O TODO gerado é espelho. O `TODO.md` da raiz registra fase operacional, dono e handoff. Não editar manualmente manifesto, TODO gerado ou checklist.
- Sincronizar antes de agir, identificar branch/HEAD, checkout, alterações locais, lease e task ativa. Em terminal autenticado e árvore limpa: `git status --short`, `git fetch origin checkpoint/plano1-estudo-provider-switch-20261028`, confirmar branch, `git pull --ff-only origin checkpoint/plano1-estudo-provider-switch-20261028`, `git rev-parse HEAD`. Sem terminal: ler HEAD e arquivos pelo conector GitHub; publicar por commit com parent exato e CAS, sem alegar ter executado Git local.
- Ler AGENTS, TODO raiz, protocolo, DOT.md, manifesto, TODO gerado, definição/checklist e entradas da task. Resolver discrepâncias antes de atuar. Escopo de escrita, aceites e dependências são os do plano; não ampliar por conveniência.

## 2. Máquina de estados

| Fase operacional | Dono | Ação |
| --- | --- | --- |
| chatgpt_implementando | ChatGPT | Retomar só a task ativa; Dot somente observa |
| aguardando_validacao_dot | Dot | Validar handoff, adquirir responsabilidade; ChatGPT para |
| dot_validando_corrigindo | Dot | Revisar/corrigir/validar a mesma task; ChatGPT para |
| bloqueada | dono registrado | Resolver impedimento na mesma task; ninguém inicia sucessora |
| concluida | ninguém | Manifesto completed e gates reais confirmados; próximo ChatGPT só após novo gatilho |

Fases operacionais não são novos valores do status do manifesto. Fases antigas `aguardando_validacao_claude` e `claude_validando_corrigindo` são legadas e exigem reconciliação explícita e confirmação de ausência de processo ativo antes de migrar; não acionam Claude nem Dot automaticamente. Neste ponto, a 018 pertence ao ChatGPT e não há validação transferida.

## 3. ChatGPT: seleção e implementação

Somente o ChatGPT inicia task, após um novo `próximo`. Retoma task que já possui; sem task ativa, seleciona a primeira pendente elegível, não necessariamente o menor ID. Não avança enquanto houver handoff, correção ou bloqueio de task ativa. Reaproveita pesquisa verificável, implementa no escopo, executa casos positivos/negativos e resolve falhas conhecidas.

Publica automaticamente código/testes e checkpoints duráveis, preservando hashes, comandos, exit codes, logs, ambiente e limitações. Nunca deixa patch apenas em ZIP como substituto do commit remoto. Ao completar os checks de implementação, publica handoff `aguardando_validacao_dot`, com task_id, dono, baseline, code SHA, digests, critérios, arquivos, resultados e pendências; mantém status oficial não concluído e para. Se publicação falhar, permanece com ChatGPT e documenta impedimento, sem handoff falso.

## 4. Dot: validação independente

Aplicar `DOT.md` e a skill versionada. O Dot é dono da validação, não depende de Claude. Pode coordenar Codex Cloud em ambiente previamente publicado, ou ambiente local autorizado. Uma nova task isolada de revisão (não reutilizar implementação nem sessão corretora) deve examinar critérios, arquitetura, código, testes e entradas primárias antes de conclusões anteriores. Registrar identificador real, modelo/esforço quando observáveis, SHA/hash, findings com gravidade/arquivo/linha e reproduções. Não confundir memória separada, tarefa agendada ou identidade do Dot com evidência formal de revisor max-tier.

Dot primeiro verifica HEAD, handoff, estado, dependências, escopo e ausência de outro executor. Reserva a mesma task publicando `dot_validando_corrigindo` com CAS/fast-forward; não inicia revisão/correção concorrente. Uma sessão corretora separada pode reparar a mesma task; após qualquer patch, nova revisão independente dos hashes finais. Não reutilizar aprovação de código anterior.

Executar todos os gates originais, resource watcher, check_delivery e aceites aplicáveis à task. O Dot não substitui o dispatcher formal por parecer informal. Quando o catálogo exigir revisão independente formal, usar dispatcher original em provedor compatível e autorizado sem Claude. Não relaxar verificação de sessão, modelo, effort, tier, hashes, findings, testes ou recibos. Se o ambiente não puder produzir evidência exigida, bloquear e relatar.

Somente após revisão, testes, gates e recibos realmente aceitos, concluir via `planctl`, publicar fase concluida, manifesto/TODO gerado e evidências, verificar HEAD e parar. Se falha reparável, corrigir exclusivamente a mesma task; se bloqueio externo, gravar motivo/evidência/dono e parar. Dot nunca inicia sucessora, inclusive quando acionado automaticamente.

## 5. Publicação e exclusividade

Commit/push automático autorizado para ChatGPT e Dot no escopo da task. Usar git add seletivo, commit, push fast-forward ou criação de commit com parent exato e update-ref condicionado ao HEAD esperado. Nunca force-push, sobrescrever alterações alheias, descartar trabalho local, divulgar credenciais ou contornar aprovações da plataforma. Se houver conflito ou efeito incerto de ação interrompida, reconciliar antes de repetir. Verificar remoto e conteúdo após cada publicação relevante.

Agendamento de monitoramento é opcional e depende de configuração real no Dot; não equivale a uma reserva ou revisão. Um monitor deve ser idempotente: apenas observa enquanto ChatGPT implementa, aciona uma única task de validação por handoff, acompanha reserva existente, não relança processo com estado incerto e informa bloqueios. Pausar o Dot não cancela necessariamente tasks delegadas: conferir e parar separadamente se necessário.

## 6. Gates históricos e escopo

A 015 está completed no manifesto, com recibos históricos preservados. A 018 tem contrato de implementação (`requires_independent_review=false` no catálogo), mas este handoff acrescenta revisão independente operacional. A 019 é outra task, dependente da 018, com `requires_independent_review=true` e gate formal; não executar nem consumir seus recibos durante a 018. As regras atuais não dispensam nenhum gate original nem autorizam alterar TASK_INPUTS, dispatcher, validador, status ou dependências. Documentos antigos que mandam acionar Claude, `agy`, ou fazer autorrevisão não governam este fluxo.

## 7. Referências

- `DOT.md`: instruções do validador, configuração e condições de despacho.
- `.ai-work/chatgpt-executor/INSTRUCOES_PROJETO_CHATGPT.md`: texto copiável de configuração do projeto.
- OpenAI: https://help.openai.com/en/articles/20001530-getting-started-with-your-dot
- OpenAI: https://help.openai.com/en/articles/20001545-using-codex-cloud
- OpenAI: https://help.openai.com/en/articles/20001529-dots-privacy-security-and-safety-faqs

Documentação consultada em 2026-12-02; capacidade documentada não comprova acesso, configuração, execução ou aprovação no ambiente do proprietário.
