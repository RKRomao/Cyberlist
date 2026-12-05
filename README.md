# CyberSec.feed — Plataforma de Notícias de Cibersegurança em Microsserviços

Plataforma de notícias de cibersegurança com **design clean em fundo preto**, **crawler multi-fonte**, **classificação automática por domínio técnico**, **contador diário de notícias**, **leitura completa do artigo dentro da aplicação**, **imagem garantida para todas as notícias** e **marcador explícito de fim do feed**.

## Arquitetura de Microsserviços

| Serviço | Porta Interna | Responsabilidade |
|---|---|---|
| `frontend` | `80` (exp. `8080` Docker / `30080` K8s) | React + Tailwind CSS servido por Nginx, que também faz proxy de `/api/*` para `api` |
| `api` | `8000` | Gateway REST (`/api/articles`, `/api/stats/daily`, `/api/crawl`) e Proxy/Gerador SVG de imagens (`/api/image`) |
| `crawler` | `8002` | Crawler assíncrono para `cybersecuritynews.com` (WP-JSON + RSS) e fontes adicionais |
| `classifier` | `8001` | Classificação automática: **Frontend**, **Backend**, **Hardware**, **Software**, **Cloud & DevSecOps**, **Rede & Infra**, **Malware & Ameaças**, **IA & Criptografia** + CVEs/Severidade |
| `postgres` | `5432` | Armazenamento persistente de artigos e execuções de crawl |
| `redis` | `6379` | Cache de imagens e sinalização entre serviços |

## Fontes Recolhidas pelo Crawler

- **Cyber Security News** (`https://cybersecuritynews.com`)
- **The Hacker News** (`https://thehackernews.com`)
- **Dark Reading** (`https://www.darkreading.com`)
- **Krebs on Security** (`https://krebsonsecurity.com`)
- **SecurityWeek** (`https://www.securityweek.com`)
- **Schneier on Security** (`https://www.schneier.com`)
- **CISA Advisories** (`https://www.cisa.gov`)

## Executar com Docker Compose (acesso na rede local)

```bash
docker compose up -d --build
```

A aplicação fica acessível em `0.0.0.0:8080`:
- Local: `http://localhost:8080`
- Outros dispositivos na rede local: `http://<IP-DO-SERVIDOR>:8080`

## Executar com Kubernetes (`k8s/`)

Os manifestos completos encontram-se em [`k8s/`](./k8s) (Namespace `cybernews`, ConfigMap, Secret, PVC, Deployments, Services, `NodePort 30080` e Ingress):

```bash
chmod +x scripts/deploy-k8s.sh
./scripts/deploy-k8s.sh
```

Ou manualmente:

```bash
docker compose build
kubectl apply -k k8s/
```

Aceder a partir de qualquer dispositivo na rede em `http://<IP-DO-NÓ>:30080`.

## Publicar no GitHub Pages (Automático)

O workflow [`.github/workflows/pages.yml`](./.github/workflows/pages.yml) corre automaticamente em cada `push` para `main`/`master` e de **hora a hora** (`schedule`) para atualizar as notícias no GitHub Pages:

1. Inicializa o repositório e faz push para o GitHub:
   ```bash
   git init -b main
   git add .
   git commit -m "CyberSec.feed"
   git remote add origin https://github.com/<TEU-USER>/<TEU-REPO>.git
   git push -u origin main
   ```
2. No repositório GitHub, vai a **Settings → Pages → Build and deployment → Source** e escolhe **GitHub Actions**.
3. O workflow executa `scripts/generate_static_feed.py`, gera o JSON completo dos artigos, imagens fallback e estatísticas, compila o frontend com `VITE_STATIC_MODE=true` e publica em `https://<TEU-USER>.github.io/<TEU-REPO>/`.

