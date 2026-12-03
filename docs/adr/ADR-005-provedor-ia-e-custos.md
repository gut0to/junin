# ADR-005 — Provedor de IA opcional, regras por padrão e limites de custo

- **Status:** aceito (v0.1.0-rc.1). O teste com chave real está **pendente**.
- **Data:** 2026-12-03

## Contexto
Não se sabe se o titular terá chave de LLM. O produto precisa funcionar sem IA e **não pode inventar análises**.

## Decisão
- **`AI_MODE=rules` é o padrão.** Um classificador determinístico identifica:
  - perguntas diretas;
  - pedidos com prazo;
  - cobranças e promessas.
  As datas em pt-BR são relativas ao fuso do workspace. A confiança é conservadora, e a interface mostra "Regras" como fonte.
- **`AI_MODE=provider`:** cliente compatível com OpenAI Chat Completions, com saída estruturada por JSON Schema (`contracts/analysis.schema.json`), validada de novo no servidor.
  - O host do provedor tem de estar em `LLM_ALLOWED_HOSTS`; HTTPS é obrigatório em produção.
  - Há timeout, retry limitado e circuit breaker. Em falha, o sistema volta para as regras e não deixa alerta pendente.
  - Orçamentos diário (tokens) e mensal (USD, com preço configurável) são aplicados antes da chamada.
- O modelo e o endpoint vêm da configuração; nada fica no código.
- Prompts versionados em `prompts/`. O conteúdo das conversas vai delimitado como dado não confiável.

## Alternativas consideradas
- **IA obrigatória:** violaria o requisito de funcionar sem chave. Rejeitada.
- **Modelo local (LLM em CPU):** custo de hardware alto para o piloto. Possível no futuro atrás da mesma interface.

## Consequências
- A qualidade no modo regras é menor (menos recall), mas auditável. O avaliador `junin eval-rules` mede o desempenho em um dataset fictício.
- O custo real depende do provedor escolhido; o painel mostra o uso medido, não uma estimativa fixa.

## Reversibilidade
Alta. Basta mudar `AI_MODE`.
