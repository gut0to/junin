# 11 — Versionamento Git e entrega

O proprietário vai subir o código para GitHub/Git depois que o Claude desenvolver e testar. Claude deve versionar localmente desde o primeiro arquivo, sem remoto/push e sem alterar configurações globais de Git. Se identidade não configurada, usar identidade local de desenvolvimento claramente registrada ou pedir somente se ambiente impedir commit; não inventar identidade do proprietário.

## Fluxo
1. `git status`; se não houver repositório, `git init -b main`. Se houver, preservar histórico, não resetar nem excluir trabalho do usuário. Criar branch `feat/junin-v1` se apropriado; documentar branch de entrega.
2. Antes de adicionar arquivos, criar `.gitignore`, `.env.example`, scanner e revisão. Ignorar `.env*` exceto `.env.example`, chaves, sessões `.wwebjs_auth`, `.wwebjs_cache`, QR, spool, mídia, backups, volumes, DB dumps, logs, exports, imports reais, `.next`, node_modules, venv, cache, coverage, artefatos de teste e credenciais de IDE. Nunca usar git add indiscriminado antes de revisar staged. Não excluir lockfiles.
3. Commit inicial `docs: add Junin product and architecture context`. Depois marcos pequenos, cada um com verificação relevante:
   - `chore: bootstrap monorepo and local infrastructure`
   - `feat: implement authentication and workspace persistence`
   - `feat: add task note and calendar workflows`
   - `feat: implement authorized message ingestion and outbox`
   - `feat: add contextual analysis and alert reconciliation`
   - `feat: implement reminder scheduler and notification delivery`
   - `feat: build responsive Junin PWA`
   - `feat: add import flow and experimental WhatsApp adapter`
   - `feat: integrate MCP and Grok routines`
   - `test: cover security and end-to-end scenarios`
   - `docs: record validation and deployment handoff`
   Ajustar sequência ao trabalho real; não fabricar commits vazios ou resultados. Conventional Commits, sem squash de histórico útil, sem force push.
4. CI `.github/workflows/ci.yml` em pull_request/push, permissões mínimas contents:read, serviços de teste, lockfile install, lint/typecheck/unit/integration/build/e2e, secret scan, sem credenciais de terceiros. Dependências/actions pinadas de modo reproduzível; CI local equivalente. Dependabot opcional.
5. Changelog SemVer. Se código completo e testes internos verdes, mas live pendente, `v0.1.0-rc.1` local (se tag livre). Release final `v0.1.0` somente após aceite real pelo proprietário. Se incompleto, sem tag que implique completo. Nunca alterar tag existente sem autorização.
6. Entrega: branch final, `git log --oneline`, `git status --short`, `git diff --check`, SHA final, comandos e resultados reais em `docs/VALIDATION.md`, `PROGRESS.md` concluído ou checkpoint explícito. Working tree limpo salvo arquivos ignorados. Sem dados reais.

## Publicação manual pelo proprietário
Após revisão e criação de repositório PRIVADO vazio, executar (ajustar URL e branch reais):
```bash
git status
git log --oneline -15
git remote -v
# Somente se não existir origin:
git remote add origin <URL-DO-REPOSITORIO-PRIVADO>
git push -u origin HEAD
# Enviar tag específica somente após revisar:
# git push origin v0.1.0-rc.1
```
Se repositório remoto não vazio, inspecionar e integrar, nunca force push. Claude não executa estes comandos de publicação. Não publicar arquivos do titular, tokens, QR, screenshots de conversa ou dumps. Se segredo entrou em histórico, revogar/rotacionar e tratar histórico antes de publicar, não basta apagar arquivo.

## Entrega ao proprietário
README de execução, changelog, env example, código e migrations, lockfiles, documentação API, testes e fixtures, CI, scripts, arquitetura e ADRs, manual de migração, checklist de piloto, runbook, lista de licenças/dependências, relatório dos bloqueios reais. Instruções de uso em iPhone e desktop. Não afirmar que o app está sem erros; listar evidência verificável e o que falta validar.
