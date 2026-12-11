# TODO — LOTR-RAG-FLASK

| Prioridade | Criada em  | Tarefa                                                            | Contexto         |
|:----------:|:----------:|-------------------------------------------------------------------|------------------|
| **A**      | 2026-11-30 | Melhorar a precisão das respostas do chat                         | `@ia` `@backend` |
| **B**      | 2026-11-30 | Refinar o design e o layout para deixar a interface mais elegante | `@frontend`      |

## Checklist

### (A) Melhorar a precisão das respostas do chat `@ia` `@backend`

Ordem sugerida: **1 → 2 + 3 → 4 → 5 → 6 → 7 + 10**, medindo com o conjunto de avaliação a cada passo. Os itens 8 e 9 ficam para quando os anteriores não bastarem.

Cada arquitetura nova tem uma chave no `.env` (`MULTI_QUERY`, `HYBRID`, `CORRECTIVE`), para comparar com ela ligada e desligada.

- [ ] **1. Montar um conjunto de avaliação** (15–20 perguntas)
  - [ ] Para cada pergunta: resposta esperada + capítulo onde ela está
  - [ ] Incluir perguntas sobre cenas que só existem nos filmes (resposta certa: "não encontrei")
  - [ ] Incluir perguntas sobre os apêndices
  - [ ] Incluir 2 ou 3 perguntas amplas ("O que acontece em Moria?"), para decidir se o item 9 vale a pena
  - [ ] Incluir perguntas com nomes traduzidos ("Passolargo", "Valfenda", "Bolseiro")
  - [ ] Script que roda todas as perguntas e mostra, para cada uma:
    - se o capítulo certo apareceu no top-k
    - a resposta
    - a nota de confiabilidade
  - [ ] O script aceita as chaves do `.env`, para comparar as configurações
  - [ ] Exemplos para começar:
    - "Qual o nome da dama de Lothlórien?" → Galadriel
    - "Como Aragorn convence o Exército dos Mortos a lutar ao seu lado?" → *The Return of the King*, "The Passing of the Grey Company" (Pedra de Erech)
    - "Quantos orcs Gimli e Legolas mataram no Abismo de Helm?" → 42 × 41, *The Two Towers*, "Helm's Deep"
    - "O que Legolas responde quando Gimli diz que nunca pensou em morrer ao lado de um elfo?" → só existe no filme
    - "O que Aragorn disse antes do ataque no Portão Negro?" → o discurso é do filme; no livro, ver "The Black Gate Opens"
    - "Legolas e Gimli vão juntos para Valinor?" → só nos apêndices; se o dataset não os tiver, a resposta certa é "não encontrei"

- [ ] **2. Multi-Query: várias versões da pergunta** — chave `MULTI_QUERY`
  - [ ] Uma única chamada à LLM devolve, em JSON:
    - a pergunta corrigida e autossuficiente ("legolaz" → "Legolas", resolvendo referências ao histórico)
    - 2 ou 3 versões em inglês, com o vocabulário dos livros e os outros nomes do personagem (Strider / Aragorn / Elessar)
  - [ ] Uma busca no Chroma para cada versão, incluindo a original em português
  - [ ] Juntar os resultados com Reciprocal Rank Fusion (RRF), que ordena os trechos pela posição em cada lista
  - [ ] Mostrar as versões geradas no chat (debug)

- [ ] **3. Enviar o histórico da conversa**
  - [ ] Front envia as últimas **10 trocas** (pergunta + resposta) junto com a pergunta
  - [ ] Limite configurável no `.env` (`HISTORY_SIZE=10`); com Ollama pode ser preciso baixar
  - [ ] Back usa o histórico no item 2 e no prompt da resposta
  - [ ] **Aviso de limite de contexto:** um ícone ⚠ aparece quando a conversa passa do limite. Ao passar o mouse: *"O assistente considera só as últimas 10 trocas desta conversa. As mensagens anteriores não entram mais no contexto."*
  - [ ] O front lê o limite do back, para o aviso mostrar o mesmo número do `.env`

- [ ] **4. Colocar livro e capítulo dentro do texto do chunk**
  - [ ] Antes, conferir nos logs se o `split_chapters` detectou os capítulos direito
  - [ ] Prefixar o texto embedado com `"<livro> — <capítulo>: ..."` no `ingest.py` (o hash dispara a reindexação sozinho)

- [ ] **5. Ajustar o prompt da resposta**
  - [ ] Citações só literais, em inglês, com a tradução entre parênteses
  - [ ] Não usar uma palavra solta de um trecho como resposta

- [ ] **6. Busca híbrida (vetorial + BM25)** — chave `HYBRID`
  - [ ] Índice BM25 (`rank_bm25`) montado na memória ao subir, a partir dos chunks do Chroma
  - [ ] BM25 roda **só nas versões em inglês** do item 2
  - [ ] Normalizar acentos dos dois lados ("Andúril" = "Anduril")
  - [ ] Os resultados entram na mesma fusão RRF do item 2

- [ ] **7. Nota de confiabilidade e nova busca (Corrective RAG sem web)** — chave `CORRECTIVE`
  - [ ] **Como a avaliação é feita:** a mesma chamada que gera a resposta devolve um JSON com `resposta`, `nota` (0 a 10) e `justificativa` (uma frase). Não há chamada extra à LLM. O prompt pede que a LLM julgue **se os trechos recebidos sustentam a resposta**, e não se ela acha a resposta certa, seguindo esta régua:
    - **0–2:** nenhum trecho trata do assunto
    - **3–4:** os trechos tratam do assunto, mas não respondem
    - **5–7:** respondem em parte, ou exigem deduzir
    - **8–10:** um trecho responde diretamente (a justificativa cita qual)
  - [ ] **Trava pela distância:** se o melhor trecho estiver acima do limite de distância, a nota não passa de 4, mesmo que a LLM tenha dado mais
  - [ ] **Nota abaixo de 5:** o back descarta a resposta, pede ao item 2 versões diferentes das primeiras, busca e responde de novo (uma vez só)
  - [ ] **Continuou abaixo de 5:** responder só que não encontrou correspondência nos livros
  - [ ] Nunca buscar na web
  - [ ] **Calibrar com o item 1:** o limite de distância e o corte em 5 saem da comparação entre as respostas certas e as erradas. Se as erradas receberem notas altas (LLMs tendem a dar 7 a 9 para quase tudo), separar a avaliação numa chamada própria
  - [ ] Mostrar no chat se houve nova busca (debug)

- [ ] **8. Buscar mais e reordenar** (*reranking*)
  - [ ] Buscar top 20 e reordenar com um cross-encoder (ex.: `BAAI/bge-reranker-v2-m3`, pesado em CPU)
  - [ ] Enviar só os 5 melhores para a LLM

- [ ] **9. Hierarchical RAG: resumos de capítulo** *(só se as perguntas amplas do item 1 forem mal)*
  - [ ] Na ingestão, gerar com a LLM um resumo de cada capítulo (~60 chamadas, uma vez só) em outra coleção do Chroma
  - [ ] Os resumos entram como **mais uma fonte na fusão**, nunca como filtro que descarta capítulos antes da busca nos trechos

- [ ] **10. Mostrar a nota de confiabilidade na interface**
  - [ ] Nota do item 7 ao lado da resposta (ex.: **8/10**)
  - [ ] Cor por faixa: vermelho (0–4), amarelo (5–7), verde (8–10)
  - [ ] Ao passar o mouse, a justificativa (ex.: *"O trecho 2 descreve a cena na Pedra de Erech"*)
  - [ ] Com `CORRECTIVE` desligado, a nota vem só da distância, convertida para 0–10 pelos limites calibrados

- [ ] **Debug:** mostrar, para cada trecho, a `distance` e qual busca o encontrou (vetorial / BM25 / qual versão da pergunta)

### (B) Refinar o design e o layout para deixar a interface mais elegante `@frontend`

- [ ] Refinar o design e o layout da tela de chat
