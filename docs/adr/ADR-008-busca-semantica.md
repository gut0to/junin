# ADR-008 — Busca semântica (R19): modelo local pequeno, provedor externo opcional

- **Status:** aceito (v0.1.0-rc.2)
- **Data:** 2026-12-03
- **Substitui:** o item de ADR-004 que mantinha a busca semântica (pgvector) sempre desligada.

## Contexto
O R19 pede busca híbrida quando houver embeddings configurados. O docs/05 pede busca textual primeiro, vetores só com provedor configurado e consentimento, e trata embeddings como dado pessoal que deve sair junto com a origem. O titular pediu duas coisas: um modelo local fraco, porque não é preciso um modelo forte pago para isso, e a opção da API gratuita do Gemini.

## Decisão
1. **Três modos** (`EMBEDDINGS_MODE`):
   - `disabled` (padrão): busca só por texto, e a interface diz isso.
   - `local` (recomendado): serviço `embedder` no perfil `semantic`, com fastembed/ONNX em CPU e o modelo `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (≈220 MB, 384 dimensões, Apache-2.0, multilíngue com pt-BR).
     - O modelo é baixado uma vez (`embedder-model`). Depois o serviço roda offline, com sistema de arquivos somente leitura, só na rede `backend` e com o token interno.
     - **Nada sai do servidor.** Custo zero.
   - `provider`: qualquer API externa compatível com o formato `/embeddings` da OpenAI, por exemplo o Gemini (`https://generativelanguage.googleapis.com/v1beta/openai`, modelo `gemini-embedding-001`, `EMBEDDINGS_DIMENSIONS=768`).
     - Exige HTTPS e o host em `EMBEDDINGS_ALLOWED_HOSTS`.
     - Entra no mesmo orçamento diário e mensal da IA (`UsageDaily`): com o orçamento estourado, nada é enviado.
     - A interface avisa que os textos saem do servidor.
2. **Por que o local é o padrão recomendado:** para "achar pelo significado" num acervo pessoal, um modelo pequeno basta. O ganho de um modelo grande não compensa enviar mensagens de terceiros para fora. Os termos do **plano gratuito** do Gemini, até onde verificamos, permitem que o Google use o conteúdo enviado para melhorar produtos, inclusive com revisão humana. Isso conflita com mensagens de contatos (LGPD). Por isso o modo `provider` é decisão explícita do titular, que deve conferir os termos vigentes e, se usar, preferir o plano pago.
3. **O que é indexado:** só o que a busca textual já pode mostrar.
   - Tarefas, notas fora da lixeira e eventos: até 2000 mais recentes de cada tipo.
   - Mensagens de contatos **autorizados e não bloqueados**: até 3000 mais recentes, o mesmo limite do ADR-004.
4. **Armazenamento sem pgvector:**
   - Tabela `embeddings` com o vetor normalizado **cifrado por linha** (AES-GCM; o AAD amarra workspace, tipo e id) e um hash com chave do conteúdo, para detectar mudanças sem guardar texto.
   - O ranking é uma varredura de cosseno em processo. Com um único titular, isso leva milissegundos a poucas centenas de ms.
   - O pgvector guardaria vetores em claro e exigiria trocar a imagem do Postgres.
5. **Ciclo de vida:**
   - Cada vetor tem FK com `ON DELETE CASCADE` para a origem (tarefa, nota, evento, mensagem). Exclusão, purge de contato, retenção e restore com tombstones levam os vetores junto.
   - Revogar ou bloquear um contato apaga **na hora** os vetores das mensagens dele.
   - Nota na lixeira, conteúdo fora do limite e troca de modelo são resolvidos na próxima passada do indexador.
   - Desligar a busca apaga todos os vetores.
6. **Indexação fora do tick do scheduler:** uma tarefa Celery `junin.semantic_index` a cada 120 s, com advisory lock de sessão. Chamadas ao modelo nunca atrasam lembretes. Falhas ficam registradas e são refeitas na passada seguinte.
7. **Ranking híbrido:** a busca textual continua igual. Quando há modelo, os resultados são fundidos por *Reciprocal Rank Fusion* (k = 60), com corte mínimo de similaridade 0,30 e corte relativo: só entra quem fica a até 0,06 do melhor resultado (o modelo pequeno dá notas parecidas a textos sem relação). Cada resultado traz `match` (`text`, `semantic` ou `both`) e a resposta traz `semantic_status` (`disabled`, `active` ou `unavailable`). Se o modelo cair, a busca responde só por texto e diz isso.

## Consequências
- O perfil `semantic` acrescenta cerca de 1 GB de RAM no limite e ≈220 MB de disco para o modelo.
- A qualidade da busca local deve ser medida no piloto. Os limiares (0,30 e margem 0,06) são ponto de partida, não garantia.
- A exportação de dados não inclui os vetores: são derivados e recalculáveis.

## Comparação de modelos locais (2026-12-03)
Usamos 20 consultas pt-BR fictícias com a resposta esperada (paráfrases, sinônimos, contexto do dia a dia), CPU, fastembed.

| Modelo | Acertos no 1º lugar | MRR | Folga média sobre o 2º | Latência/consulta | Dimensões |
|---|---|---|---|---|---|
| paraphrase-multilingual-MiniLM-L12-v2 (padrão) | 16/20 | 0,85 | +0,16 | 13 ms | 384 |
| paraphrase-multilingual-mpnet-base-v2 | 16/20 | 0,89 | +0,17 | 53 ms | 768 |
| intfloat/multilingual-e5-large | 16/20 | 0,87 | +0,01 | 240 ms | 1024 |

Os modelos maiores não acertaram mais. O e5-large separou pior o certo do errado. O MiniLM continua como padrão. Quem quiser o mpnet, um pouco melhor na ordem e quatro vezes mais lento, define `EMBEDDINGS_LOCAL_MODEL=sentence-transformers/paraphrase-multilingual-mpnet-base-v2` e o mesmo valor em `EMBEDDINGS_MODEL`, e roda `make up`. Os vetores são refeitos sozinhos na próxima passada porque o modelo mudou.
