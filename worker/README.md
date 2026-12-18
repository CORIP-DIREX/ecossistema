# Botão "Atualizar dados": passos de configuração (uma vez)

Fluxo: botão no site -> este Worker (guarda o token) -> GitHub Actions (`.github/workflows/atualizar.yml`) -> commit em `docs/dados/` -> Pages.

1. **Secret do repositório** `GOOGLE_CREDENTIALS`: GitHub > Settings > Secrets and variables > Actions > New repository secret.
   Valor = conteúdo inteiro do `src/credentials.json` (conta de serviço, somente leitura).
2. **Token do GitHub** (fine-grained) só para este repositório, permissão **Actions: Read and write**, mais nada.
3. **Worker** (conta Cloudflare gratuita), a partir desta pasta:
   ```powershell
   cd worker
   npx wrangler deploy
   npx wrangler secret put GITHUB_TOKEN   # cole o token do passo 2
   ```
   Confira em `wrangler.toml` o `REPO` e o `ORIGEM_PERMITIDA` (endereço do site, sem caminho).
4. Cole a URL do Worker (`https://atualizar-dados-ecossistema.<conta>.workers.dev`) em `URL_ATUALIZAR`, no topo de `docs/assets/app.js`. Enquanto estiver vazia, o botão fica escondido.
5. O workflow precisa estar na branch `main` para poder ser disparado.

Limites embutidos: uma execução por vez e intervalo mínimo de 5 min entre cliques (`COOLDOWN_S`).
