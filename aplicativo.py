import os
import uvicorn
import httpx
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.asyncio import AsyncIOScheduler
import vendas

# --- TAREFAS AUTÔNOMAS (O robô executa sozinho em segundo plano) ---
async def rotina_autonoma_marketplaces():
    print("🤖 [AUTÔNOMO] Verificando estoque, preços e pedidos na Shopee/ML...")
    # Aqui chamaremos as funções do vendas.py para sincronizar tudo sozinho
    if hasattr(vendas, "sincronizar_tudo"):
        await vendas.sincronizar_tudo()

async def manter_servidor_acordado():
    url_app = os.environ.get("RENDER_EXTERNAL_URL")
    if url_app:
        try:
            async with httpx.AsyncClient() as client:
                await client.get(url_app)
        except Exception:
            pass

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Liga o motor autônomo quando o servidor inicia
    scheduler = AsyncIOScheduler()
    scheduler.add_job(rotina_autonoma_marketplaces, "interval", minutes=15)
    scheduler.add_job(manter_servidor_acordado, "interval", minutes=10)
    scheduler.start()
    print("🚀 Piloto automático ligado!")
    yield
    scheduler.shutdown()

app = FastAPI(title="Robo Inteligente de Dropshipping", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mantém suas rotas atuais de vendas funcionando
app.include_router(vendas.router)

@app.get("/")
async def raiz():
    return {
        "status": "online",
        "robo": "Robo de Vendas Autonomo ligado",
        "modo": "piloto_automatico"
    }

# --- PORTA DE ENTRADA PARA SHOPEE, MERCADO LIVRE E WHATSAPP (OLX/MARKETPLACE) ---
@app.post("/webhook/{plataforma}")
async def receber_evento_marketplace(plataforma: str, request: Request, background_tasks: BackgroundTasks):
    dados = await request.json()
    print(f"📩 Novo evento recebido de: {plataforma.upper()}")
    
    # Processa em segundo plano para responder rápido ao marketplace e não dar timeout
    if hasattr(vendas, "processar_evento_externo"):
        background_tasks.add_task(vendas.processar_evento_externo, plataforma, dados)
        
    return {"recebido": True, "plataforma": plataforma}

if __name__ == "__main__":
    porta = int(os.environ.get("PORT", 8000))
    uvicorn.run("aplicativo:app", host="0.0.0.0", port=porta)
scheduler.add_job(rotina_postar_3_reels_dia, "cron", hour="9,14,19", minute=0)



