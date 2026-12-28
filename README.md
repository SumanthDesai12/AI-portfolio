# AI-Assisted Portfolio — "Ask Atlas"

A portfolio website for **Sumanth Desai** with an AI agent that answers
questions about him — experience, projects, hackathons, skills,
certificates — grounded **only** in a public knowledge file. Built as a DevOps
practice project.

> Example: *"What was Sumanth's first hackathon project?"* →
> OTT Anti-Piracy Software, which won Smart India Hackathon 2022.
> RED, his menstruation-education game, won the Social Impact award in 2023.

## AI architecture (RAG with LangChain)

`backend/rag.py` implements real Retrieval-Augmented Generation:

1. **Chunking** — `knowledge/sumanth.md` split by
   `RecursiveCharacterTextSplitter` (800 chars, 120 overlap, heading-aware).
2. **Embeddings** — each chunk embedded with Google
   `text-embedding-004` via `langchain-google-genai`.
3. **Vector store** — FAISS local index (`langchain-community`), no DB server.
4. **Retrieval** — question embedded, FAISS returns top-4 closest chunks
   (semantic search, not keywords).
5. **Prompt** — chunks stuffed into a `ChatPromptTemplate`: answer only
   from context, never invent, never reveal private details.
6. **Generation** — Gemini via `ChatGoogleGenerativeAI`, chained with LCEL:
   `{"context": retriever | format_docs, "question": RunnablePassthrough()} | prompt | llm | StrOutputParser()`

No `GEMINI_API_KEY` (or deps missing) → keyword fallback in `backend/app.py`,
so the site and tests run free with zero keys.

Run with AI:
```bash
pip install -r backend/requirements.txt
GEMINI_API_KEY=your_key python backend/app.py   # http://localhost:8000
curl localhost:8000/health   # {"mode":"rag-gemini","rag_chunks":...}
```

## Project layout

```
ai-portfolio/
├── knowledge/sumanth.md        # public knowledge file (source of truth)
├── backend/
│   ├── app.py                  # FastAPI: /ask, /health, serves frontend
│   ├── rag.py                  # LangChain RAG: chunk/embed/FAISS/retrieve
│   └── requirements.txt
├── frontend/                   # static chat UI (index.html, styles.css, app.js)
├── tests/test_app.py           # pytest, fallback mode
└── .env.example                # copy to .env locally; never commit secrets
```

## Run locally

**Option A — Python (fallback mode, no key needed)**
```bash
pip install -r backend/requirements.txt
python backend/app.py
# open http://localhost:8000
```

**Option B — Docker**
```bash
docker build -t ai-portfolio .
docker run -p 8000:8000 ai-portfolio
# or: docker compose up --build
```

**Enable Gemini answers (free)**
1. Get a free key at https://aistudio.google.com/apikey (no card).
2. `cp .env.example .env` and set `GEMINI_API_KEY=...`, then
   `docker compose up --build` — or export it before `python backend/app.py`.

Check mode: `curl http://localhost:8000/health`
Ask: `curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question":"What are his AWS skills?"}'`

**Tests**
```bash
pip install pytest httpx
pytest tests/ -q
```

## Deploy to AWS (Terraform + ECS Fargate)

> ⚠️ ALB + Fargate cost money (not free tier). Apply to learn, then
> `terraform destroy`. Set a billing alarm first.

```bash
cd terraform
terraform init
terraform plan
terraform apply            # creates ECR, ALB, ECS service, secret, log group

# build & push the image
aws ecr get-login-password --region ap-south-1 | \
  docker login --username AWS --password-stdin <acct>.dkr.ecr.ap-south-1.amazonaws.com
docker build -t ai-portfolio ..
docker tag ai-portfolio:latest <acct>.dkr.ecr.ap-south-1.amazonaws.com/ai-portfolio:latest
docker push <acct>.dkr.ecr.ap-south-1.amazonaws.com/ai-portfolio:latest
aws ecs update-service --cluster ai-portfolio --service ai-portfolio --force-new-deployment
# open http://<alb_dns_name from terraform output>
```

Set the Gemini key via `TF_VAR_gemini_api_key` so it lands in Secrets
Manager, or leave empty for fallback mode. Next learning steps: custom VPC
with private subnets + NAT, ACM HTTPS on the ALB, Route 53 domain, remote
Terraform state (S3 + DynamoDB), GitHub Actions OIDC deploy (no long-lived
AWS keys — see comments in `ci.yml`).

## Deploy to Kubernetes (local kind/minikube or EKS)

```bash
docker build -t ai-portfolio:latest .
# kind: kind load docker-image ai-portfolio:latest
kubectl create secret generic ai-portfolio-secrets \
  --from-literal=GEMINI_API_KEY='<your-free-key>'   # optional; omit for fallback
kubectl apply -k k8s/
kubectl get pods,svc
```

## Updating Sumanth's info

Edit `knowledge/sumanth.md` (public facts only), rebuild/redeploy. The
assistant can only answer from that file — if it is not there, it says the
detail is not shared publicly.

## Links

- LinkedIn: https://www.linkedin.com/in/sumanth-desai-82401524b/
- GitHub: https://github.com/SumanthDesai12
- DevOps Learning Dashboard: https://sumanthdesai12.github.io/Devops-dashboard/

## GitHub Pages (static version)
Root `index.html` + `styles.css` + `app.js` is the static Pages version matching the Muse portfolio, with Ask Atlas fallback answers for suggested questions (no backend/API key on Pages). Enable Settings → Pages → Deploy from branch `main` / root. Expected link: https://sumanthdesai12.github.io/ai-portfolio/
