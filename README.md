# SciPulse AI — Veille Scientifique & Prédiction de Tendances (Architecture Microservices & MLOps)

Application Python / Next.js de veille scientifique structurée en **microservices** derrière **Traefik v3**, avec résilience inter-services (`httpx.AsyncClient` + `aiobreaker`), authentification **JWT (Bearer)**, suivi d'expériences **MLflow Tracking**, observabilité **Prometheus + Grafana** et configuration externalisée (`pydantic-settings`).

### Fonctionnalités principales
- **Collecte multi-sources** : `arXiv`, `OpenAlex`, `Semantic Scholar` et `IEEE Xplore` (avec dédoublonnage DOI / titre normalisé et rate limiting).
- **Résumés structurés par LLM + cache SQLite** : abstraction multi-provider (Gemini, OpenAI, Anthropic, Ollama) + prompts séparés.
- **Embeddings & Clustering thématique** : `sentence-transformers` (MiniLM multilingue) → **ChromaDB** → **KMeans** (score de Silhouette) + synthèses fusionnées.
- **Analyse de tendances & RAG prédictif sourcé** : statistiques quantitatives par année (émergent / stable / en déclin), prédictions à 1–3 ans avec filtrage anti-hallucination des citations `[id]`, export **Markdown** et **PDF**.
- **Microservices, MLOps & Observabilité** : 4 services FastAPI (`gestion`, `auth`, `collecte` x2, `analyse`), **Traefik v3**, **MLflow Tracking** (`:5000`), **Prometheus** (`:9090`) et **Grafana** (`:3001`).

---

## 1. Schéma d'architecture globale

![Architecture Microservices — SciPulse AI](docs/architecture.jpg)

### Version Mermaid interactive

```mermaid
flowchart TD
    User["Navigateur / Client"]

    subgraph Gateway["Passerelle HTTP — Traefik v3"]
        Tr["Traefik :8080 - Routage, Rate Limiting, Load Balancing"]
        Dash["Dashboard Traefik :8090"]
    end

    subgraph DockerNet["Réseau interne Docker Compose (scipulse-net · DNS interne)"]
        FE["Frontend Next.js :3000 - Articles, Base SQLite, Microservices, Thèmes & ChromaDB, Tendances & RAG"]

        subgraph GestionBox["Service Gestion :8000"]
            Gestion["Orchestrateur FastAPI - HTTPX + aiobreaker + KMeans + Tendances"]
            DB[("SQLite data/veille.db - articles, summaries, clusters, reports")]
            Chroma[("ChromaDB data/chroma - Embeddings MiniLM + RAG cosinus")]
            Gestion --> DB
            Gestion --> Chroma
        end

        subgraph CollecteBox["Service Collecte :8001 (Load Balanced x2)"]
            Col1["collecte-1 - arXiv + OpenAlex"]
            Col2["collecte-2 - arXiv + OpenAlex"]
        end

        subgraph AnalyseBox["Service Analyse :8002"]
            Analyse["Inférence LLM - Résumés JSON, Synthèses Clusters, RAG Prédictif"]
        end

        Env[("Configuration .env - pydantic-settings")]
        Env -.-> Gestion
        Env -.-> Col1
        Env -.-> Col2
        Env -.-> Analyse
    end

    subgraph External["APIs Externes"]
        Arxiv["API arXiv (Atom XML)"]
        OpenAlex["API OpenAlex (REST JSON)"]
        LLM["API LLM (Gemini / OpenAI / Anthropic / Ollama)"]
    end

    User -->|"HTTP :8080"| Tr
    User -.->|"Monitoring :8090"| Dash

    Tr -->|"/"| FE
    Tr -->|"/api (rate-limit)"| Gestion
    Tr -->|"/collecte (round-robin)"| Col1
    Tr -->|"/collecte (round-robin)"| Col2
    Tr -->|"/analyse (rate-limit)"| Analyse

    Gestion -->|"DNS http://collecte:8001 (HTTPX + CB)"| Col1
    Gestion -->|"DNS http://collecte:8001 (HTTPX + CB)"| Col2
    Gestion -->|"DNS http://analyse:8002 (HTTPX + CB)"| Analyse

    Col1 --> Arxiv
    Col1 --> OpenAlex
    Col2 --> Arxiv
    Col2 --> OpenAlex
    Analyse --> LLM
```

---

## 2. Vue ASCII (lisible en texte brut)

```text
                       ┌────────────────────────────┐
                       │    Navigateur / Client     │
                       └─────────────┬──────────────┘
                                     │ HTTP :8080 (Dashboard :8090)
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                    TRAEFIK v3 (API Gateway)                             │
│    Routage par chemin · Rate Limiting (api-ratelimit) · Load Balancing  │
└───────┬──────────────────────────┬───────────────────────┬──────────────┘
        │ /                        │ /api                  │ /collecte & /analyse
        ▼                          ▼                       ▼
┌───────────────┐       ┌─────────────────────┐     ┌────────────────────────────┐
│  Next.js UI   │       │  Service GESTION    │     │  Service COLLECTE (x2)     │
│  (port 3000)  │       │  (port 8000)        │     │  collecte-1 & collecte-2   │
└───────────────┘       │  • Orchestrateur    │     │  (port 8001 · stateless)   │
                        │  • httpx.AsyncClient│────▶│  • arXiv (Atom XML)        │
                        │  • aiobreaker (CB)  │DNS  │  • OpenAlex (REST JSON)    │
                        │  • pydantic-settings│     └────────────────────────────┘
                        └──────┬───────┬──────┘
                               │       │ DNS http://analyse:8002
                               ▼       ▼ (HTTPX + Circuit Breaker)
                    ┌──────────────┐  ┌────────────────────────────┐
                    │   SQLite     │  │  Service ANALYSE           │
                    │  veille.db   │  │  (port 8002)               │
                    │  • articles  │  │  • Prompts séparés         │
                    │  • summaries │  │  • Gemini / OpenAI /       │
                    │    (cache)   │  │    Anthropic / Ollama      │
                    └──────────────┘  └────────────────────────────┘
```

---

## 3. Flux complet « Collecter + Résumer » (Diagramme de séquence)

```mermaid
sequenceDiagram
    actor U as Utilisateur (Next.js)
    participant T as Traefik (:8080)
    participant G as Service Gestion (:8000)
    participant C as Service Collecte x2 (:8001)
    participant DB as SQLite (veille.db)
    participant A as Service Analyse (:8002)
    participant L as API LLM (Gemini)

    U->>T: POST /api/collect
    Note over T: Vérifie api-ratelimit
    T->>G: Route /api -> gestion
    G->>C: POST http://collecte:8001/internal/search (HTTPX + aiobreaker)
    C-->>G: Articles dédoublonnés (arXiv + OpenAlex)
    G->>DB: Dédoublonnage DOI/titre + INSERT articles
    G-->>U: Bilan collecte (récupérés, insérés, doublons)

    U->>T: POST /api/summarize
    T->>G: Route /api -> gestion
    G->>DB: Vérifie le cache article_summaries
    alt Déjà en cache
        DB-->>G: Retourne le résumé (0 appel LLM)
    else Absent du cache
        G->>A: POST http://analyse:8002/internal/summarize (HTTPX + aiobreaker)
        A->>L: Appel API LLM (JSON structuré 6 champs)
        L-->>A: Résumé JSON validé
        A-->>G: ArticleSummary + X-Service-Instance
        G->>DB: Sauvegarde en cache SQLite
    end
    G-->>U: Résumés structurés + compteurs cache/générés
```

---

## 4. Concepts microservices mis en œuvre

| Concept | Implémentation |
| :--- | :--- |
| **Passerelle HTTP & Rate Limiting** | [traefik/traefik.yml](traefik/traefik.yml) + labels `api-ratelimit` dans [docker-compose.yml](docker-compose.yml) |
| **DNS interne Docker Compose** | Réseau `scipulse-net` : `gestion` appelle `http://collecte:8001` et `http://analyse:8002` par nom |
| **Load Balancing (multi-instances)** | `collecte` déployé avec `deploy.replicas: 2` derrière Traefik + en-tête `X-Service-Instance` |
| **Client HTTP asynchrone** | `httpx.AsyncClient` dans [app/microservices/http_client.py](app/microservices/http_client.py) |
| **Circuit Breaker & Timeouts** | `aiobreaker.CircuitBreaker` + `httpx.Timeout` dans [app/microservices/http_client.py](app/microservices/http_client.py) |
| **Authentification (Microservice `auth`)** | Microservice dédié `:8003` ([app/microservices/auth/main.py](app/microservices/auth/main.py)), base isolée `data/auth.db`, `bcrypt` + **JWT** (`PyJWT`), routé par Traefik (`/api/auth`) |
| **Configuration externalisée** | Variables d'environnement injectées au démarrage via `pydantic-settings` ([app/config.py](app/config.py)) |
| **Suivi d'expériences (MLOps)** | **MLflow Tracking** ([app/services/mlflow_tracker.py](app/services/mlflow_tracker.py)) — runs Clustering & RAG sur `:5000` |
| **Observabilité & Monitoring** | **Prometheus** (`:9090`) + **Grafana** (`:3001`) + endpoints `/metrics` ([app/services/metrics.py](app/services/metrics.py)) |

---

## 5. Lancement avec Docker Compose

```powershell
copy .env.example .env
# Renseignez GEMINI_API_KEY dans .env
docker compose up --build -d
```

- **Application complète (via Traefik)** : http://localhost:8080
- **Dashboard Traefik** : http://localhost:8090
- **MLflow Tracking UI** : http://localhost:5000
- **Prometheus** : http://localhost:9090 *(targets `/metrics` sur `gestion`, `collecte`, `analyse`, `traefik`)*
- **Grafana** : http://localhost:3001 *(identifiants par défaut : `admin` / `admin`, dashboard **SciPulse AI — Observabilité Microservices & Pipeline IA** pré-provisionné)*
- **Test Load Balancing en direct** : appelez plusieurs fois http://localhost:8080/collecte/health pour voir `instance` alterner entre les 2 conteneurs `collecte`.
- **Arrêter la stack** : `docker compose down`

## 6. Lancer les tests automatisés (`pytest`)

```powershell
.\.venv\Scripts\python.exe -m pytest
```
