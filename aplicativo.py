from dotenv import load_dotenv
load_dotenv()
import os
import uvicorn
import httpx
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, BackgroundTasks, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from apscheduler.schedulers.asyncio import AsyncIOScheduler
import vendas
import AI

os.makedirs("temp_reels", exist_ok=True)

async def rotina_autonoma_marketplaces():
    await vendas.sincronizar_tudo()

async def rotina_postar_reels_diario():
    vendas.add_log("🎬 [AGENTE REELS] Criando e postando vídeo de alto giro...")
    try:
        if hasattr(AI, "executar_postagem_reels_autonoma"):
            resultado = await AI.executar_postagem_reels_autonoma()
            vendas.add_log(f"✅ [AGENTE REELS] Vídeo pronto: {resultado['produto'][:40]}")
    except Exception as e:
        vendas.add_log(f"❌ [AGENTE REELS] Falha: {e}", "error")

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
    scheduler.add_job(rotina_postar_reels_diario, "cron", hour="9,14,19", minute=0)
    scheduler.start()
    vendas.add_log("🚀 Agente Autônomo Gemini + Fábrica de Reels ligados!")
    yield
    scheduler.shutdown()

app = FastAPI(title="Agente Autonomo de Vendas e Afiliados", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/videos", StaticFiles(directory="temp_reels"), name="videos")

app.include_router(vendas.router)
app.include_router(AI.router)

@app.get("/")
async def raiz():
    return {
        "status": "online",
        "robo": "Agente Autonomo Gemini + Vendas + Afiliados + Reels ligado",
        "horarios_reels": ["09:00", "14:00", "19:00"]
    }

@app.get("/webhook/{plataforma}")
async def verificar_webhook_meta(
    plataforma: str,
    hub_mode: str = Query(None, alias="hub.mode"),
    hub_verify_token: str = Query(None, alias="hub.verify_token"),
    hub_challenge: str = Query(None, alias="hub.challenge")
):
    token_esperado = os.environ.get("WHATSAPP_VERIFY_TOKEN", "meu_token_secreto_123")
    if hub_mode == "subscribe" and hub_verify_token == token_esperado:
        vendas.add_log(f"✅ Webhook oficial da Meta ({plataforma}) verificado!")
        return Response(content=hub_challenge, media_type="text/plain")
    return Response(content="Token inválido", status_code=403)

@app.post("/webhook/{plataforma}")
async def receber_evento_marketplace(plataforma: str, request: Request, background_tasks: BackgroundTasks):
    dados = await request.json()
    vendas.add_log(f"📩 Evento recebido de {plataforma.upper()}")
    background_tasks.add_task(vendas.processar_evento_externo, plataforma, dados)
    return {"recebido": True, "plataforma": plataforma}

if __name__ == "__main__":
    porta = int(os.environ.get("PORT", 8000))
    uvicorn.run("aplicativo:app", host="0.0.0.0", port=porta)





