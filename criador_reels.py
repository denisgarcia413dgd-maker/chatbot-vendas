import os
import textwrap
import requests
import edge_tts
from PIL import Image, ImageDraw, ImageFont
from moviepy.editor import ImageClip, AudioFileClip, concatenate_videoclips

# Tokens das redes sociais (Configure nas variáveis de ambiente do Render)
META_ACCESS_TOKEN = os.environ.get("META_ACCESS_TOKEN", "")
IG_USER_ID = os.environ.get("IG_USER_ID", "")
FB_PAGE_ID = os.environ.get("FB_PAGE_ID", "")
TIKTOK_ACCESS_TOKEN = os.environ.get("TIKTOK_ACCESS_TOKEN", "")

def baixar_imagem(url: str, caminho: str) -> bool:
    try:
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            with open(caminho, "wb") as f:
                f.write(r.content)
            return True
    except Exception:
        pass
    return False

def criar_slide_reels(img_path: str, titulo: str, preco: float, frase_destaque: str, saida_path: str):
    """Monta um frame vertical 1080x1920 estilo Reels/TikTok bem ilustrado."""
    largura, altura = 1080, 1920
    canvas = Image.new("RGB", (largura, altura), color=(18, 18, 28))
    draw = ImageDraw.Draw(canvas)

    # Faixa superior de alerta
    draw.rectangle([0, 0, largura, 160], fill=(255, 215, 0))
    draw.text((140, 55), "🔥 ACHADO DO DIA • MERCADO LIVRE", fill=(15, 15, 15))

    # Insere a foto do produto centralizada em card branco arredondado
    draw.rounded_rectangle([90, 220, 990, 1120], radius=40, fill=(255, 255, 255))
    if os.path.exists(img_path):
        prod_img = Image.open(img_path).convert("RGBA")
        prod_img.thumbnail((820, 820))
        pos_x = (largura - prod_img.width) // 2
        pos_y = 260 + (820 - prod_img.height) // 2
        canvas.paste(prod_img, (pos_x, pos_y), prod_img)

    # Texto da legenda/gancho
    linhas = textwrap.wrap(frase_destaque.upper(), width=28)
    y_texto = 1180
    for linha in linhas[:3]:
        draw.text((110, y_texto), linha, fill=(255, 255, 255))
        y_texto += 65

    # Caixa de Preço + Chamada para Ação
    draw.rounded_rectangle([90, 1450, 990, 1630], radius=30, fill=(0, 200, 83))
    draw.text((150, 1500), f"POR APENAS R$ {preco:.2f}", fill=(255, 255, 255))

    draw.rounded_rectangle([140, 1680, 940, 1800], radius=25, fill=(255, 61, 0))
    draw.text((210, 1715), "👇 LINK NOS COMENTÁRIOS / BIO!", fill=(255, 255, 255))

    canvas.save(saida_path)

async def gerar_video_reels(produto: dict, roteiro_audio: str) -> str:
    """Gera o vídeo .mp4 completo com imagens do produto e locução neural."""
    os.makedirs("temp_reels", exist_ok=True)
    audio_path = "temp_reels/voz.mp3"
    video_final = f"temp_reels/reels_{produto['id']}.mp4"

    # 1. Gera narração realista em PT-BR
    comunicador = edge_tts.Communicate(roteiro_audio, "pt-BR-AntonioNeural", rate="+10%")
    await comunicador.save(audio_path)
    audio_clip = AudioFileClip(audio_path)
    duracao_total = max(audio_clip.duration, 6.0)

    # 2. Cria slides ilustrados com as fotos do produto
    fotos = produto.get("fotos") or [produto.get("foto")]
    fotos = [f for f in fotos if f][:3]
    frases = [
        "Olha o que acabou de entrar em oferta!",
        produto["titulo"][:55],
        "Corre antes que acabe o estoque!"
    ]

    clips = []
    tempo_por_slide = duracao_total / max(len(fotos), 1)
    for idx, url_foto in enumerate(fotos):
        raw_img = f"temp_reels/raw_{idx}.jpg"
        slide_img = f"temp_reels/slide_{idx}.png"
        if baixar_imagem(url_foto, raw_img):
            criar_slide_reels(raw_img, produto["titulo"], produto["preco"], frases[idx % 3], slide_img)
            clip = ImageClip(slide_img).set_duration(tempo_por_slide)
            clips.append(clip)

    if not clips:
        return ""

    video = concatenate_videoclips(clips, method="compose").set_audio(audio_clip)
    video.write_videofile(video_final, fps=24, codec="libx264", audio_codec="aac", logger=None)
    return video_final

def publicar_instagram_reels(video_url_publica: str, legenda: str) -> dict:
    """Publica o Reels no Instagram via Meta Graph API oficial."""
    if not META_ACCESS_TOKEN or not IG_USER_ID:
        return {"status": "pendente_token_meta"}
    
    url_container = f"https://facebook.com{IG_USER_ID}/media"
    res = requests.post(url_container, data={
        "media_type": "REELS",
        "video_url": video_url_publica,
        "caption": legenda,
        "access_token": META_ACCESS_TOKEN
    }, timeout=20)
    
    if res.status_code == 200:
        creation_id = res.json().get("id")
        url_pub = f"https://facebook.com{IG_USER_ID}/media_publish"
        pub = requests.post(url_pub, data={"creation_id": creation_id, "access_token": META_ACCESS_TOKEN}, timeout=20)
        return pub.json()
    return {"erro": res.text}
