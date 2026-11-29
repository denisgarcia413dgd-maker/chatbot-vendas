import os
import uvicorn
import httpx
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from apscheduler.schedulers.asyncio import AsyncIOScheduler
import vendas
import AI

os.makedirs("temp_reels", exist_ok=True)

async def rotina_autonoma_marketplaces():
    await vendas.sincronizar_tudo()

async def rotina_postar_reels_diario():
    vendas.add_log("🎬 [AGENTE REELS] Iniciando criação e postagem automática de vídeo...")
    try:
        resultado = await AI.executar_postagem_reels_autonoma()
        vendas.add_log(f"✅ [AGENTE REELS] Vídeo criado: {resultado['produto'][:40]} | URL: {resultado['video_pronto_url']}")
    except Exception as e:
        vendas.add_log(f"❌ [AGENTE REELS] Falha na geração: {e}", "error")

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
    scheduler = AsyncIOScheduler(timezone="America/Sao_Paulo")
    scheduler.add_job(rotina_autonoma_marketplaces, "interval", minutes=15)
    scheduler.add_job(manter_servidor_acordado, "interval", minutes=10)
    # 3 postagens por dia nos horários de pico (09:00, 14:00 e 19:00)
    scheduler.add_job(rotina_postar_reels_diario, "cron", hour="9,14,19", minute=0)
    scheduler.start()
    vendas.add_log("🚀 Piloto automático + Fábrica de 3 Reels/dia ligados!")
    yield
    scheduler.shutdown()

app = FastAPI(title="Robo Inteligente de Vendas e Afiliados", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Disponibiliza os vídeos gerados publicamente para Instagram, Facebook e TikTok
app.mount("/videos", StaticFiles(directory="temp_reels"), name="videos")

app.include_router(vendas.router)
app.include_router(AI.router)

@app.get("/")
async def raiz():
    return {
        "status": "online",
        "robo": "Agente Autonomo de Vendas, Afiliados e Reels ligado",
        "horarios_reels": ["09:00", "14:00", "19:00"]
    }

@app.post("/webhook/{plataforma}")
async def receber_evento_marketplace(plataforma: str, request: Request, background_tasks: BackgroundTasks):
    dados = await request.json()
    vendas.add_log(f"📩 Evento recebido de {plataforma.upper()}")
    background_tasks.add_task(vendas.processar_evento_externo, plataforma, dados)
    return {"recebido": True, "plataforma": plataforma}

if __name__ == "__main__":
    porta = int(os.environ.get("PORT", 8000))
    uvicorn.run("aplicativo:app", host="0.0.0.0", port=porta)




