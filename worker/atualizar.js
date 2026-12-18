/**
 * Intermediário entre o botão "Atualizar dados" e o GitHub Actions (Cloudflare Worker).
 *
 * Existe para que o token do GitHub NUNCA vá para o navegador. O token fica só aqui, como secret.
 *   GET  -> estado da última execução do workflow
 *   POST -> dispara o workflow (recusa se já há execução em andamento ou se a última começou há < COOLDOWN_S)
 *
 * Variáveis (ver worker/README.md): GITHUB_TOKEN (secret), REPO, WORKFLOW, BRANCH, ORIGEM_PERMITIDA.
 */
const COOLDOWN_S = 300;
const EM_ANDAMENTO = new Set(["queued", "in_progress", "waiting", "pending", "requested"]);

export default {
  async fetch(req, env) {
    const origem = req.headers.get("Origin") || "";
    const cors = {
      "Access-Control-Allow-Origin": origem === env.ORIGEM_PERMITIDA ? origem : "null",
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type",
      "Vary": "Origin",
    };
    const resp = (corpo, status = 200) =>
      new Response(JSON.stringify(corpo), { status, headers: { ...cors, "Content-Type": "application/json" } });

    if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: cors });
    if (origem !== env.ORIGEM_PERMITIDA) return resp({ erro: "origem não permitida" }, 403);
    if (req.method !== "GET" && req.method !== "POST") return resp({ erro: "método não permitido" }, 405);

    const gh = (caminho, init = {}) =>
      fetch(`https://api.github.com/repos/${env.REPO}/actions/workflows/${env.WORKFLOW}${caminho}`, {
        ...init,
        headers: {
          Authorization: `Bearer ${env.GITHUB_TOKEN}`,
          Accept: "application/vnd.github+json",
          "X-GitHub-Api-Version": "2022-11-28",
          "User-Agent": "atualizar-dados-worker",
        },
      });

    async function ultima() {
      const r = await gh("/runs?event=workflow_dispatch&per_page=1");
      if (!r.ok) throw new Error(`GitHub respondeu ${r.status}`);
      const run = (await r.json()).workflow_runs?.[0];
      return run
        ? { id: run.id, status: run.status, conclusao: run.conclusion, criado_em: run.created_at }
        : null;
    }

    try {
      const atual = await ultima();
      if (req.method === "GET") return resp({ ultima: atual });

      if (atual && EM_ANDAMENTO.has(atual.status)) return resp({ estado: "em_andamento", ultima: atual }, 409);
      const idade = atual ? (Date.now() - Date.parse(atual.criado_em)) / 1000 : Infinity;
      if (idade < COOLDOWN_S) {
        return resp({ estado: "aguarde", espere_s: Math.ceil(COOLDOWN_S - idade), ultima: atual }, 429);
      }
      const r = await gh("/dispatches", {
        method: "POST",
        body: JSON.stringify({ ref: env.BRANCH || "main" }),
      });
      if (r.status !== 204) return resp({ erro: `GitHub respondeu ${r.status}` }, 502);
      return resp({ estado: "iniciado", anterior: atual ? atual.id : null }, 202);
    } catch (e) {
      return resp({ erro: String(e.message || e) }, 502);
    }
  },
};
