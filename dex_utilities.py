#!/usr/bin/env python3
"""
Dex's Utilities
  1) Baixar vídeos de links (yt-dlp)
  2) Baixar galerias / GIFs / imagens (gallery-dl, ex.: Kemono)
  3) Preparar vídeo para status do WhatsApp (ffmpeg)
  4) Identificar música, estilo Shazam (shazamio)
  5) Foto de perfil / banner do Discord, com editor de zoom e recorte (Pillow)
"""
import os
import re
import shutil
import subprocess
import sys
import threading
import webbrowser
import urllib.request
import zipfile
from pathlib import Path

APP_NAME = "Dex's Utilities"
APP_VERSION = 9
IS_WIN = os.name == "nt"
NO_WINDOW = subprocess.CREATE_NO_WINDOW if IS_WIN else 0
FFMPEG_URLS = [
    "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
]
APP_DATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "DexUtilities"


# --------------------------------------------------------------------------- #
#  Utilidades gerais
# --------------------------------------------------------------------------- #
def resource(name: str) -> Path:
    """Caminho de um arquivo embutido (funciona no .exe e no Python normal)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / name


def default_dir() -> Path:
    d = Path.home() / "Downloads" / "Dex's Utilities"
    d.mkdir(parents=True, exist_ok=True)
    return d


def run_cmd(cmd, log):
    """Roda um comando e manda cada linha de saída para log()."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    for raw in p.stdout:
        line = raw.decode("utf-8", "replace").rstrip()
        if line:
            log(line)
    return p.wait()


def find_ffmpeg():
    """Procura o ffmpeg: na pasta do app, no AppData ou no PATH."""
    exe = "ffmpeg.exe" if IS_WIN else "ffmpeg"
    for folder in (Path(sys.executable).parent, APP_DATA / "ffmpeg"):
        if (folder / exe).exists():
            return str(folder / exe)
    return shutil.which("ffmpeg")


def _baixar_arquivo(url, destino, log):
    """Baixa um arquivo grande usando os certificados do certifi (evita erro de SSL)."""
    import ssl
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except Exception:
        ctx = ssl.create_default_context()
    last = -10
    with urllib.request.urlopen(url, context=ctx, timeout=60) as r, open(destino, "wb") as out:
        total = int(r.headers.get("Content-Length") or 0)
        feito = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            feito += len(chunk)
            if total:
                pct = feito * 100 // total
                if pct >= last + 10:
                    last = pct
                    log(f"  ffmpeg: {min(pct, 100)}%")


def ensure_ffmpeg(log):
    """Garante que o ffmpeg existe; no Windows baixa sozinho na primeira vez."""
    path = find_ffmpeg()
    if path:
        return path
    if not IS_WIN:
        raise RuntimeError("ffmpeg não encontrado. Instale-o (ex.: sudo apt install ffmpeg).")
    log("Primeiro uso: baixando o ffmpeg (~80 MB), isso só acontece uma vez...")
    dest = APP_DATA / "ffmpeg"
    dest.mkdir(parents=True, exist_ok=True)
    zpath = APP_DATA / "ffmpeg.zip"
    for url in FFMPEG_URLS:
        try:
            _baixar_arquivo(url, zpath, log)
            break
        except Exception as e:  # noqa: BLE001
            log(f"Falha ao baixar de {url.split('/')[2]}: {e}")
    else:
        raise RuntimeError("Não consegui baixar o ffmpeg. Abra o Prompt de Comando, rode "
                           "'winget install ffmpeg', feche e abra o programa de novo.")
    with zipfile.ZipFile(zpath) as z:
        for member in z.namelist():
            if member.endswith("bin/ffmpeg.exe"):
                with z.open(member) as src, open(dest / "ffmpeg.exe", "wb") as out:
                    shutil.copyfileobj(src, out)
                break
        else:
            raise RuntimeError("ffmpeg.exe não encontrado no arquivo baixado.")
    zpath.unlink(missing_ok=True)
    log("ffmpeg instalado.")
    return str(dest / "ffmpeg.exe")


# --------------------------------------------------------------------------- #
#  1) Baixar vídeos (yt-dlp)
# --------------------------------------------------------------------------- #
def baixar_video(link, pasta, so_audio, cookies, cookiefile, log, progress):
    import yt_dlp

    ffmpeg = ensure_ffmpeg(log)

    class L:
        def debug(self, m):
            if not m.startswith("[debug]"):
                pass
        def info(self, m): log(m)
        def warning(self, m): log("Aviso: " + m)
        def error(self, m):
            log("Erro: " + m)
            if "cookies" in m.lower() or "login" in m.lower():
                log("Dica: este site pede login. Use um arquivo cookies.txt (campo abaixo) "
                    "ou escolha o firefox em 'Login do navegador'.")

    def hook(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                progress(d["downloaded_bytes"] * 100 / total)
        elif d["status"] == "finished":
            progress(100)

    opts = {
        "outtmpl": str(Path(pasta) / "%(title).150B [%(id)s].%(ext)s"),
        "noplaylist": True,
        "retries": 10,
        "fragment_retries": 10,
        "concurrent_fragment_downloads": 4,
        "ffmpeg_location": str(Path(ffmpeg).parent),
        "logger": L(),
        "progress_hooks": [hook],
        "noprogress": True,
    }
    if so_audio:
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [{"key": "FFmpegExtractAudio",
                                   "preferredcodec": "mp3", "preferredquality": "0"}]
    else:
        opts["format"] = "bv*+ba/b"
        opts["merge_output_format"] = "mp4"
    if cookiefile:
        opts["cookiefile"] = cookiefile
    elif cookies and cookies != "nenhum":
        opts["cookiesfrombrowser"] = (cookies,)

    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([link])
    log("Pronto! Download concluído.")


# --------------------------------------------------------------------------- #
#  2) Baixar galerias / GIFs (gallery-dl, rodando como subprocesso do próprio app)
# --------------------------------------------------------------------------- #
def baixar_galeria(link, pasta, log):
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--gallery-dl"]
    else:
        exe = sys.executable
        if exe.lower().endswith("pythonw.exe"):  # usa o python com console oculto, para ler a saída
            exe = exe[:-len("pythonw.exe")] + "python.exe"
        cmd = [exe, os.path.abspath(__file__), "--gallery-dl"]
    cmd += ["-d", str(pasta), link]
    code = run_cmd(cmd, log)
    log("Pronto! Download concluído." if code == 0
        else f"O gallery-dl terminou com código {code}. Veja as mensagens acima.")


def _gallery_dl_main():
    if sys.stdout is None or sys.stderr is None:  # exe sem console
        try:
            sys.stdout = open(1, "w", encoding="utf-8", closefd=False)
            sys.stderr = open(2, "w", encoding="utf-8", closefd=False)
        except OSError:
            sys.stdout = sys.stderr = open(os.devnull, "w")
    import gallery_dl
    sys.argv = ["gallery-dl"] + sys.argv[2:]
    gallery_dl.main()


# --------------------------------------------------------------------------- #
#  3) Preparar vídeo para status do WhatsApp (ffmpeg)
# --------------------------------------------------------------------------- #
def duracao_video(ffmpeg, arquivo):
    p = subprocess.run([ffmpeg, "-i", str(arquivo)], capture_output=True,
                       stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", p.stderr.decode("utf-8", "replace"))
    if not m:
        raise RuntimeError("Não consegui ler a duração do vídeo.")
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def dimensoes_video(ffmpeg, arquivo):
    """Largura x altura como o vídeo aparece de verdade (considera a rotação do celular)."""
    p = subprocess.run([ffmpeg, "-i", str(arquivo)], capture_output=True,
                       stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    txt = p.stderr.decode("utf-8", "replace")
    linha = next((l for l in txt.splitlines() if "Video:" in l), "")
    m = re.search(r"[ ,](\d{2,5})x(\d{2,5})", linha)
    if not m:
        raise RuntimeError("Não consegui ler o tamanho do vídeo.")
    w, h = int(m.group(1)), int(m.group(2))
    rot = re.search(r"rotation of (-?[\d.]+)", txt) or re.search(r"rotate\s*:\s*(-?\d+)", txt)
    if rot and abs(round(float(rot.group(1)))) % 180 == 90:
        w, h = h, w
    return w, h


def filtro_tela_cheia(w, h, zoom, pos=50):
    """Fundo desfocado 720x1280 + vídeo por cima.
    zoom 0 = vídeo inteiro na largura da tela; zoom 100 = vídeo preenche a altura toda
    (corta as laterais). Valores no meio dão um vídeo maior cortando só um pouco.
    pos = qual parte fica visível ao cortar: 0 = lado esquerdo, 50 = centro, 100 = lado direito."""
    a = w / h
    k_max = max(1.0, (1280 * a) / 720)  # quanto crescer a largura para preencher a altura
    fw = int(round(720 * (1 + (k_max - 1) * zoom / 100.0) / 2)) * 2
    fh = int(round(fw / a / 2)) * 2
    ch = min(fh, 1280)
    x = int(round((fw - 720) * max(0, min(pos, 100)) / 100.0))
    y = (fh - ch) // 2
    return ("split=2[bg][fg];"
            "[bg]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,boxblur=30:5[b];"
            f"[fg]scale={fw}:{fh},crop=720:{ch}:{x}:{y}[f];"
            "[b][f]overlay=(W-w)/2:(H-h)/2,setsar=1")


def previsualizar_status(arquivo, zoom, pos, log):
    """Gera uma imagem de como o status vai ficar, sem processar o vídeo todo."""
    ffmpeg = ensure_ffmpeg(log)
    w, h = dimensoes_video(ffmpeg, arquivo)
    APP_DATA.mkdir(parents=True, exist_ok=True)
    destino = APP_DATA / "preview.png"
    t = min(2.0, duracao_video(ffmpeg, arquivo) / 2)
    code = run_cmd([ffmpeg, "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(arquivo),
                    "-vf", filtro_tela_cheia(w, h, zoom, pos), "-frames:v", "1", str(destino)], log)
    if code != 0 or not destino.exists():
        raise RuntimeError("Não consegui gerar a pré-visualização.")
    return destino


def preparar_status(arquivo, tela_cheia, duracao, tamanho_mb, log, zoom=0, pos=50):
    ffmpeg = ensure_ffmpeg(log)
    arquivo = Path(arquivo)
    pasta = arquivo.with_name(arquivo.stem + "_status")
    pasta.mkdir(exist_ok=True)

    seg = min(duracao, duracao_video(ffmpeg, arquivo))
    total_kbps = int(tamanho_mb * 8 * 1024 / seg * 0.95)
    video_kbps = max(total_kbps - 128, 500)

    if tela_cheia:
        w, h = dimensoes_video(ffmpeg, arquivo)
        vf = filtro_tela_cheia(w, h, zoom, pos)
        log(f"Vídeo {w}x{h}, zoom {zoom}%, posição {pos}%")
    else:
        vf = "scale=1280:1280:force_original_aspect_ratio=decrease:force_divisible_by=2"

    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(arquivo),
        "-vf", vf, "-fps_mode", "passthrough",
        "-c:v", "libx264", "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-preset", "slow", "-crf", "18",
        "-maxrate", f"{video_kbps}k", "-bufsize", f"{video_kbps * 2}k",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
        "-movflags", "+faststart",
        "-force_key_frames", f"expr:gte(t,n_forced*{duracao})",
        "-f", "segment", "-segment_time", str(duracao), "-reset_timestamps", "1",
        str(pasta / "parte_%02d.mp4"),
    ]
    log(f"Processando (partes de até {duracao}s, ~{video_kbps} kbps)... isso pode demorar.")
    code = run_cmd(cmd, log)
    if code != 0:
        raise RuntimeError("O ffmpeg falhou ao processar o vídeo.")
    for f in sorted(pasta.glob("parte_*.mp4")):
        log(f"  {f.name}  {f.stat().st_size / 1024 / 1024:.1f} MB")
    log(f"Pronto! Arquivos em: {pasta}")
    return pasta


# --------------------------------------------------------------------------- #
#  4) Identificar música (estilo Shazam)
# --------------------------------------------------------------------------- #
AVISO_LIBS = ("Esta função usa bibliotecas novas que ainda não estão no seu .exe.\n"
              "Rode o build.bat do zip mais recente (só uma vez) e abra o programa de novo.")


def _rms(x):
    import numpy as np
    x = np.asarray(x, dtype=np.float32)  # evita estouro de int16 ao elevar ao quadrado
    return float(np.sqrt(np.mean(np.square(x)))) if len(x) else 0.0


def _wav_bytes(mono_int16, rate):
    import io
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(mono_int16.tobytes())
    return buf.getvalue()


def capturar_audio(fonte, segundos, progress, log):
    """Grava o som do computador (loopback do Windows) ou do microfone."""
    import time
    import numpy as np
    import pyaudiowpatch as pyaudio

    pa = pyaudio.PyAudio()
    quadros = []
    try:
        dev = pa.get_default_wasapi_loopback() if fonte == "computador" \
            else pa.get_default_input_device_info()
        rate = int(dev["defaultSampleRate"])
        canais = max(1, min(int(dev["maxInputChannels"]), 2))
        log(f"Ouvindo por {segundos}s: {dev['name']}")

        def callback(in_data, frame_count, time_info, status):
            quadros.append(in_data)
            return (None, pyaudio.paContinue)

        stream = pa.open(format=pyaudio.paInt16, channels=canais, rate=rate, input=True,
                         input_device_index=dev["index"], frames_per_buffer=1024,
                         stream_callback=callback)
        inicio = time.time()
        while time.time() - inicio < segundos:
            progress((time.time() - inicio) * 100 / segundos)
            time.sleep(0.1)
        stream.stop_stream()
        stream.close()
    finally:
        pa.terminate()
    if not quadros:
        raise RuntimeError("Não captei nenhum som. Dê play na música e tente de novo.")
    audio = np.frombuffer(b"".join(quadros), dtype=np.int16)
    return audio.reshape(-1, canais), rate


def audio_de_arquivo(arquivo, log, max_seg=120):
    import numpy as np
    ffmpeg = ensure_ffmpeg(log)
    p = subprocess.run([ffmpeg, "-v", "error", "-i", str(arquivo), "-vn", "-t", str(max_seg),
                        "-ac", "2", "-ar", "44100", "-f", "s16le", "-"],
                       capture_output=True, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    audio = np.frombuffer(p.stdout, dtype=np.int16)
    if len(audio) < 44100 * 2:
        raise RuntimeError("Não consegui extrair áudio desse arquivo.")
    return audio[: len(audio) // 2 * 2].reshape(-1, 2), 44100


def gerar_trechos(audio, rate, janela=8, passo=3, max_janelas=8):
    """Corta em janelas que se sobrepõem. Para cada uma gera a mixagem normal e, se
    for estéreo, uma versão com o centro cancelado (onde costuma ficar a voz do meme)."""
    import numpy as np
    n, canais = audio.shape
    j, p = int(janela * rate), int(passo * rate)
    inicios = list(range(0, max(n - j, 0) + 1, p)) or [0]
    if len(inicios) > max_janelas:
        idx = np.linspace(0, len(inicios) - 1, max_janelas).astype(int)
        inicios = [inicios[i] for i in idx]

    def norm(x):
        pico = float(np.max(np.abs(x))) or 1.0
        return (x / pico * 0.9 * 32767).astype(np.int16)

    trechos = []
    for ini in inicios:
        seg = audio[ini: ini + j].astype(np.float32)
        if len(seg) < rate * 3:
            continue
        mid = seg.mean(axis=1)
        if _rms(mid) < 30:  # silêncio
            continue
        trechos.append(("mix", ini / rate, norm(mid)))
        if canais == 2:
            side = (seg[:, 0] - seg[:, 1]) / 2
            if _rms(side) > 0.15 * _rms(mid):
                trechos.append(("sem voz central", ini / rate, norm(side)))
    return trechos


# Fatores para "desfazer" slowed / sped up: tocar o áudio mais rápido (>1) recupera um slowed,
# mais devagar (<1) recupera um sped up. Ordem = as velocidades mais comuns primeiro.
FATORES = [1.25, 1.18, 1.11, 1.33, 1.05, 0.9, 0.8, 0.85, 1.5, 0.75, 0.95, 0.7]
SKEW_OK = 0.03  # acima disso, o áudio difere do que está no catálogo (velocidade/tom alterados)
MARCAS_VERSAO = ("slowed", "sped", "speed", "reverb", "nightcore", "remix", "edit", "version", "lofi", "lo-fi")


def _skew_de(r):
    m = (r.get("matches") or [{}])[0]
    return abs(m.get("frequencyskew", 0) or 0), abs(m.get("timeskew", 0) or 0)


async def _rodada(sh, trechos, rate, fator, log, rotulo):
    """Reconhece cada trecho (tocado na velocidade `fator`) e junta os votos por música."""
    votos, falhas = {}, 0
    for tipo, t0, sinal in trechos:
        try:
            r = await sh.recognize(_wav_bytes(sinal, int(rate * fator)))
        except Exception as e:  # noqa: BLE001
            falhas += 1
            log(f"  {t0:4.0f}s ({tipo}, {rotulo}): falhou ({type(e).__name__})")
            continue
        faixa = r.get("track")
        if not faixa:
            log(f"  {t0:4.0f}s ({tipo}, {rotulo}): nada")
            continue
        sf, st = _skew_de(r)
        chave = faixa.get("key") or faixa.get("title")
        log(f"  {t0:4.0f}s ({tipo}, {rotulo}): {faixa.get('subtitle', '?')} - {faixa.get('title', '?')}")
        info = votos.setdefault(chave, {"n": 0, "faixa": faixa, "skews": []})
        info["n"] += 1
        info["skews"].append(max(sf, st))
    return votos, falhas


def _melhor(votos):
    if not votos:
        return None
    m = max(votos.values(), key=lambda v: v["n"])
    m["skew"] = sorted(m["skews"])[len(m["skews"]) // 2]  # mediana
    return m


def _tokens_artista(texto):
    import re as _re
    return {t for t in _re.split(r"[^a-z0-9]+", (texto or "").lower()) if len(t) > 2}


async def _versoes_catalogo(sh, faixa, termos, log):
    """Procura no catálogo outras versões (slowed, sped up...) da mesma música."""
    achadas, vistos = [], {faixa.get("key")}
    base = _tokens_artista(faixa.get("subtitle"))
    for termo in termos:
        try:
            lista = await sh.search_tracks_via_itunes(f"{faixa.get('subtitle', '')} {faixa.get('title', '')} {termo}",
                                                      limit=10)
        except Exception as e:  # noqa: BLE001
            log(f"  busca de versões falhou ({type(e).__name__})")
            break
        for r in lista:
            t = r.get("track", r) if isinstance(r, dict) else {}
            titulo = (t.get("title") or "")
            if not t.get("key") or t["key"] in vistos:
                continue
            if any(m in titulo.lower() for m in MARCAS_VERSAO) and (base & _tokens_artista(t.get("subtitle"))):
                vistos.add(t["key"])
                achadas.append((t.get("subtitle", "?"), titulo, t.get("url", "")))
    return achadas[:5]


async def _reconhecer(trechos, rate, log, versao_exata=True):
    from shazamio import Shazam
    sh = Shazam()
    try:
        votos, falhas = await _rodada(sh, trechos, rate, 1.0, log, "normal")
        if falhas == len(trechos):
            raise RuntimeError("Não consegui falar com o serviço de reconhecimento. "
                               "Verifique a internet e tente de novo.")
        melhor, fator = _melhor(votos), 1.0
        total = len(trechos) - falhas

        if versao_exata and (not melhor or melhor["skew"] > SKEW_OK):
            log("Conferindo se o áudio está acelerado ou desacelerado (slowed / sped up)...")
            mixes = sorted([t for t in trechos if t[0] == "mix"], key=lambda t: -_rms(t[2]))[:3]
            for f in FATORES:
                if not mixes:
                    break
                v1, _ = await _rodada(sh, mixes[:1], rate, f, log, f"{1 / f:.2f}x")
                m1 = _melhor(v1)
                if not m1 or m1["skew"] > SKEW_OK:
                    continue
                v2, _ = await _rodada(sh, mixes[1:], rate, f, log, f"{1 / f:.2f}x")
                chave = next(iter(v1))
                confirmacoes = 1 + (v2[chave]["n"] if chave in v2 else 0)
                if confirmacoes >= 2 or len(mixes) == 1:
                    votos = v1
                    if chave in v2:
                        v1[chave]["n"] += v2[chave]["n"]
                        v1[chave]["skews"] += v2[chave]["skews"]
                    melhor, fator, total = _melhor(v1), f, len(mixes)
                    break

        if not melhor:
            return None
        alterada = fator != 1.0 or melhor["skew"] > SKEW_OK
        f = melhor["faixa"]
        versoes = []
        if versao_exata and alterada:
            log("Procurando versões parecidas no catálogo...")
            termos = ["slowed", "sped up"] if fator >= 1.0 else ["sped up", "slowed"]
            versoes = await _versoes_catalogo(sh, f, termos, log)
        return {"titulo": f.get("title", "?"), "artista": f.get("subtitle", "?"),
                "url": f.get("url", ""), "votos": melhor["n"], "total": max(total, melhor["n"]),
                "alterada": alterada, "velocidade": (1 / fator) if fator != 1.0 else None,
                "versoes": versoes,
                "outros": [(v["faixa"].get("subtitle", "?"), v["faixa"].get("title", "?"), v["n"])
                           for v in votos.values() if v is not melhor]}
    finally:
        try:
            await sh.close()
        except Exception:  # noqa: BLE001
            pass


def identificar_musica(fonte, arquivo, segundos, versao_exata, log, progress, mostrar):
    import asyncio
    try:
        import numpy  # noqa: F401
        import shazamio  # noqa: F401
        if fonte != "arquivo":
            import pyaudiowpatch  # noqa: F401
    except ImportError:
        raise RuntimeError(AVISO_LIBS)

    if fonte == "arquivo":
        audio, rate = audio_de_arquivo(arquivo, log)
    else:
        audio, rate = capturar_audio(fonte, segundos, progress, log)
    trechos = gerar_trechos(audio, rate)
    if not trechos:
        raise RuntimeError("Não captei som suficiente. Aumente o volume e tente de novo.")
    log(f"Analisando {len(trechos)} trechos...")
    resultado = asyncio.run(_reconhecer(trechos, rate, log, versao_exata))
    mostrar(resultado)


# --------------------------------------------------------------------------- #
#  5) Foto de perfil / banner do Discord
# --------------------------------------------------------------------------- #
# O Discord passa a imagem pelo editor de recorte dele e, ao salvar, redimensiona e
# recomprime o resultado. Aqui o recorte (zoom + posição) é feito antes, em alta
# qualidade e a partir do arquivo original; a imagem chega no tamanho exato e o
# Discord não tem mais o que mudar.
DISCORD_TIPOS = {
    # nome: (sufixo do arquivo, largura, altura, moldura redonda?)
    "Foto de perfil (avatar)": ("avatar", 1024, 1024, True),
    "Banner do perfil (5:2)": ("banner", 1200, 480, False),
    "Banner do servidor (16:9)": ("banner_servidor", 1920, 1080, False),
}
DISCORD_LIMITE_MB = 8
ZOOM_MAX = 5.0


def _para_srgb(im):
    """Converte para sRGB quando a imagem tem perfil de cor (evita cores lavadas)."""
    icc = im.info.get("icc_profile")
    saida = {"RGB": "RGB", "RGBA": "RGBA", "CMYK": "RGB"}.get(im.mode)
    if not icc or not saida:
        return im
    try:
        import io
        from PIL import ImageCms
        src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        return ImageCms.profileToProfile(im, src, ImageCms.createProfile("sRGB"), outputMode=saida)
    except Exception:  # noqa: BLE001
        return im


def abrir_imagem_discord(arquivo):
    """Abre a imagem (todos os quadros, se for animada) já girada e em sRGB/RGBA."""
    from PIL import Image, ImageOps, ImageSequence
    im = Image.open(arquivo)
    animada = getattr(im, "is_animated", False) and im.format in ("GIF", "WEBP", "PNG")
    if animada:
        quadros, duracoes = [], []
        for fr in ImageSequence.Iterator(im):
            duracoes.append(fr.info.get("duration", 100) or 100)
            quadros.append(_para_srgb(fr.convert("RGBA")).convert("RGBA"))
        return quadros, duracoes
    im = ImageOps.exif_transpose(im)
    return [_para_srgb(im).convert("RGBA")], None


def _redim(im, size, box=None):
    """Lanczos com alfa pré-multiplicado (sem borda escura em PNG transparente) e um
    pouco de nitidez quando a redução é grande."""
    from PIL import Image, ImageFilter
    bw = (box[2] - box[0]) if box else im.width
    out = im.convert("RGBa").resize(size, Image.LANCZOS, box=box, reducing_gap=3.0).convert("RGBA")
    if size[0] / max(bw, 1e-6) < 0.5:
        out = out.filter(ImageFilter.UnsharpMask(radius=0.6, percent=60, threshold=2))
    return out


def _fundo_desfocado(im, w, h):
    from PIL import ImageFilter, ImageOps
    return ImageOps.fit(im, (w, h), method=3).filter(ImageFilter.GaussianBlur(max(w, h) / 40))


def compor_discord(im, w, h, zoom, dx, dy):
    """Monta a imagem final w x h.
    zoom 1 = a imagem cobre a moldura inteira (como o Discord abre); >1 aproxima;
    <1 afasta e o que sobrar vira fundo desfocado.
    dx, dy = deslocamento do centro da imagem, em frações da moldura (0 = centralizada)."""
    from PIL import Image
    cover = max(w / im.width, h / im.height)
    s = cover * zoom                             # pixels de saída por pixel do original
    iw, ih = im.width * s, im.height * s
    left, top = (w - iw) / 2 + dx * w, (h - ih) / 2 + dy * h
    # parte da moldura coberta pela imagem
    x0, y0 = max(0.0, left), max(0.0, top)
    x1, y1 = min(float(w), left + iw), min(float(h), top + ih)
    cobre = x0 <= 0.5 and y0 <= 0.5 and x1 >= w - 0.5 and y1 >= h - 0.5
    base = Image.new("RGBA", (w, h), (0, 0, 0, 0)) if cobre else _fundo_desfocado(im, w, h)
    px0, py0, px1, py1 = round(x0), round(y0), round(x1), round(y1)
    if px1 - px0 < 1 or py1 - py0 < 1:
        return base
    box = ((px0 - left) / s, (py0 - top) / s, (px1 - left) / s, (py1 - top) / s)
    box = (max(0.0, box[0]), max(0.0, box[1]), min(im.width, box[2]), min(im.height, box[3]))
    pedaco = _redim(im, (px1 - px0, py1 - py0), box)
    base.alpha_composite(pedaco, (px0, py0))
    return base


def limites_editor(pw, ph, FW, FH, zoom):
    """Quanto a imagem pode andar (em frações da moldura) sem deixar buraco."""
    cover = max(FW / pw, FH / ph)
    return abs(pw * cover * zoom / FW - 1) / 2, abs(ph * cover * zoom / FH - 1) / 2


def sombra_editor(CW, CH, FW, FH, redondo):
    """Camada que escurece o que fica fora da moldura (borda suave no círculo)."""
    from PIL import Image, ImageDraw
    k = 4
    fx0, fy0 = (CW - FW) // 2, (CH - FH) // 2
    m = Image.new("L", (CW * k, CH * k), 160)
    dr = ImageDraw.Draw(m)
    caixa = (fx0 * k, fy0 * k, (fx0 + FW) * k - 1, (fy0 + FH) * k - 1)
    (dr.ellipse if redondo else dr.rectangle)(caixa, fill=0)
    sombra = Image.new("RGBA", (CW, CH), (0, 0, 0, 255))
    sombra.putalpha(m.resize((CW, CH), Image.LANCZOS))
    return sombra


def vista_editor(proxy, CW, CH, FW, FH, zoom, dx, dy, fundo, sombra, rapido=False):
    """Desenha o que aparece no editor: imagem com zoom/posição, moldura e o resto escurecido."""
    from PIL import Image
    cover = max(FW / proxy.width, FH / proxy.height)
    s = cover * zoom
    iw, ih = proxy.width * s, proxy.height * s
    left = CW / 2 + dx * FW - iw / 2
    top = CH / 2 + dy * FH - ih / 2
    vista = Image.new("RGBA", (CW, CH), (5, 8, 15, 255))
    if zoom < 0.999:
        vista.paste(fundo, ((CW - FW) // 2, (CH - FH) // 2))
    x0, y0 = max(0, int(left)), max(0, int(top))
    x1, y1 = min(CW, int(left + iw + 1)), min(CH, int(top + ih + 1))
    if x1 > x0 and y1 > y0:
        box = ((x0 - left) / s, (y0 - top) / s, (x1 - left) / s, (y1 - top) / s)
        box = (max(0, box[0]), max(0, box[1]), min(proxy.width, box[2]), min(proxy.height, box[3]))
        filtro = Image.BILINEAR if rapido else Image.LANCZOS
        vista.alpha_composite(proxy.resize((x1 - x0, y1 - y0), filtro, box=box), (x0, y0))
    vista.alpha_composite(sombra)
    return vista


def _salvar_estatica(im, base, log):
    """PNG sem perda; se passar do limite do Discord, cai para JPEG/WebP de alta qualidade."""
    limite = DISCORD_LIMITE_MB * 1024 * 1024
    transparente = im.getextrema()[3][0] < 255
    if not transparente:
        im = im.convert("RGB")
    png = base.with_suffix(".png")
    im.save(png, optimize=True)
    if png.stat().st_size <= limite:
        return png
    png.unlink()
    for q in (97, 95, 92, 90, 85):
        out = base.with_suffix(".webp" if transparente else ".jpg")
        if transparente:
            im.save(out, quality=q, method=6)
        else:
            im.save(out, quality=q, subsampling=0, optimize=True)
        if out.stat().st_size <= limite:
            log(f"Em PNG passaria de {DISCORD_LIMITE_MB} MB; salvei em {out.suffix[1:].upper()} qualidade {q}.")
            return out
        out.unlink()
    raise RuntimeError("Não consegui deixar a imagem abaixo do limite do Discord.")


def _salvar_gif(quadros, duracoes, base, log):
    """GIF animado (precisa de Nitro). Diminui se passar do limite do Discord."""
    limite = DISCORD_LIMITE_MB * 1024 * 1024
    out = base.with_suffix(".gif")
    escala = 1.0
    while True:
        fs = quadros if escala == 1.0 else [
            _redim(f, (round(f.width * escala), round(f.height * escala))) for f in quadros]
        fs[0].save(out, save_all=True, append_images=fs[1:], duration=duracoes, loop=0, disposal=2)
        if out.stat().st_size <= limite or escala < 0.3:
            break
        escala *= 0.8
        log(f"GIF passou de {DISCORD_LIMITE_MB} MB, tentando em {round(quadros[0].width * escala)}px...")
    return out


def salvar_discord(arquivo, quadros, duracoes, tipo, zoom, dx, dy, log):
    sufixo, w, h, _ = DISCORD_TIPOS[tipo]
    if duracoes and sufixo == "avatar":
        w = h = 512  # GIF fica pesado rápido; 512px já é nítido em qualquer lugar do Discord
    arquivo = Path(arquivo)
    base = arquivo.with_name(f"{arquivo.stem}_discord_{sufixo}")
    usado = min(quadros[0].width, quadros[0].height) / zoom
    log(f"Original {quadros[0].width}x{quadros[0].height}, zoom {zoom * 100:.0f}%. Gerando {w}x{h}...")
    if usado < min(w, h) * 0.75:
        log("Aviso: o pedaço escolhido tem menos pixels que a saída; vai ficar um pouco suave. "
            "Use menos zoom ou uma imagem maior.")
    if duracoes:
        log(f"Animação com {len(quadros)} quadros...")
        out = _salvar_gif([compor_discord(q, w, h, zoom, dx, dy) for q in quadros], duracoes, base, log)
    else:
        out = _salvar_estatica(compor_discord(quadros[0], w, h, zoom, dx, dy), base, log)
    log(f"  {out.name}  ({out.stat().st_size / 1024 / 1024:.2f} MB)")
    log(f"Pronto! Salvo em: {out.parent}")
    log("No Discord: envie esse arquivo e clique em Aplicar SEM mexer no zoom de lá.")
    return out


# --------------------------------------------------------------------------- #
#  Interface
# --------------------------------------------------------------------------- #
def run_gui():
    if sys.stdout is None:  # exe sem console
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from PIL import Image, ImageTk

    BG, CARD, FG, MUTED, ACCENT = "#0b1220", "#121b2e", "#e8f0ff", "#8ea3c7", "#2f8cff"

    root = tk.Tk()
    root.withdraw()
    root.title(APP_NAME)
    root.configure(bg=BG)
    root.geometry("780x640")
    root.minsize(700, 560)
    try:
        root.iconbitmap(str(resource("icon.ico")))
    except Exception:
        pass

    logo = Image.open(resource("icon.png")).convert("RGBA")
    logo_small = ImageTk.PhotoImage(logo.resize((40, 40), Image.LANCZOS))
    logo_big = ImageTk.PhotoImage(logo.resize((150, 150), Image.LANCZOS))

    # ---- estilo ----
    st = ttk.Style(root)
    st.theme_use("clam")
    st.configure(".", background=BG, foreground=FG, fieldbackground=CARD, font=("Segoe UI", 10))
    st.configure("TNotebook", background=BG, borderwidth=0)
    st.configure("TNotebook.Tab", background=CARD, foreground=MUTED, padding=(18, 8), borderwidth=0)
    st.map("TNotebook.Tab", background=[("selected", ACCENT)], foreground=[("selected", "#ffffff")])
    st.configure("TFrame", background=BG)
    st.configure("TLabel", background=BG, foreground=FG)
    st.configure("Muted.TLabel", foreground=MUTED)
    st.configure("TEntry", fieldbackground=CARD, foreground=FG, insertcolor=FG, bordercolor=CARD)
    st.configure("TRadiobutton", background=BG, foreground=FG)
    st.map("TRadiobutton", background=[("active", BG)])
    st.configure("TCheckbutton", background=BG, foreground=FG)
    st.map("TCheckbutton", background=[("active", BG)])
    st.configure("TButton", background=CARD, foreground=FG, padding=8, borderwidth=0)
    st.map("TButton", background=[("active", "#1b2a47")])
    st.configure("Accent.TButton", background=ACCENT, foreground="#ffffff", padding=10,
                 font=("Segoe UI", 10, "bold"))
    st.map("Accent.TButton", background=[("active", "#4aa0ff"), ("disabled", "#27406b")])
    st.configure("TCombobox", fieldbackground=CARD, background=CARD, foreground=FG)
    st.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=CARD, borderwidth=0)

    # ---- cabeçalho ----
    head = ttk.Frame(root)
    head.pack(fill="x", padx=18, pady=(14, 6))
    tk.Label(head, image=logo_small, bg=BG).pack(side="left")
    ttk.Label(head, text=APP_NAME, font=("Segoe UI", 18, "bold")).pack(side="left", padx=10)
    ttk.Label(head, text=f"v{APP_VERSION}", style="Muted.TLabel").pack(side="left", pady=(8, 0))

    nb = ttk.Notebook(root)
    nb.pack(fill="both", expand=True, padx=18, pady=(4, 6))

    # ---- log compartilhado ----
    log_box = tk.Text(root, height=9, bg=CARD, fg=FG, relief="flat", wrap="word",
                      font=("Consolas", 9), state="disabled", padx=8, pady=6)
    log_box.pack(fill="x", padx=18, pady=(0, 6))
    bar = ttk.Progressbar(root, mode="determinate", maximum=100)
    bar.pack(fill="x", padx=18, pady=(0, 14))

    def log(msg):
        def _do():
            log_box.configure(state="normal")
            log_box.insert("end", msg + "\n")
            log_box.see("end")
            log_box.configure(state="disabled")
        root.after(0, _do)

    def progress(v):
        root.after(0, lambda: (bar.stop(), bar.configure(mode="determinate"), bar.configure(value=v)))

    def busy(on):
        def _do():
            if on:
                bar.configure(mode="indeterminate")
                bar.start(12)
            else:
                bar.stop()
                bar.configure(mode="determinate", value=0)
            for b in buttons:
                b.configure(state="disabled" if on else "normal")
        root.after(0, _do)

    buttons = []

    def worker(fn, *args):
        def run():
            busy(True)
            try:
                fn(*args)
            except Exception as e:  # noqa: BLE001
                log(f"Erro: {e}")
            finally:
                busy(False)
        threading.Thread(target=run, daemon=True).start()

    def folder_row(parent, var):
        row = ttk.Frame(parent)
        ttk.Entry(row, textvariable=var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Escolher...",
                   command=lambda: var.set(filedialog.askdirectory() or var.get())).pack(side="left", padx=(8, 0))
        return row

    # ---- aba 1: vídeos ----
    t1 = ttk.Frame(nb, padding=16)
    nb.add(t1, text="  Baixar vídeos  ")
    ttk.Label(t1, text="Link do vídeo (YouTube, TikTok, Instagram, X, Reddit, Twitch...)").pack(anchor="w")
    v_link = tk.StringVar()
    ttk.Entry(t1, textvariable=v_link).pack(fill="x", pady=(4, 12))
    ttk.Label(t1, text="Salvar em").pack(anchor="w")
    v_dir1 = tk.StringVar(value=str(default_dir()))
    folder_row(t1, v_dir1).pack(fill="x", pady=(4, 12))
    opt = ttk.Frame(t1)
    opt.pack(fill="x", pady=(0, 14))
    v_audio = tk.BooleanVar()
    ttk.Checkbutton(opt, text="Só áudio (MP3)", variable=v_audio).pack(side="left")
    ttk.Label(opt, text="Login do navegador:", style="Muted.TLabel").pack(side="left", padx=(24, 6))
    v_cookie = tk.StringVar(value="nenhum")
    ttk.Combobox(opt, textvariable=v_cookie, state="readonly", width=10,
                 values=["nenhum", "chrome", "firefox", "edge", "brave", "opera"]).pack(side="left")

    ck = ttk.Frame(t1)
    ck.pack(fill="x", pady=(0, 14))
    ttk.Label(ck, text="Arquivo cookies.txt (opcional, para Instagram e outros sites que pedem login)",
              style="Muted.TLabel").pack(anchor="w")
    v_cookiefile = tk.StringVar()
    ckrow = ttk.Frame(ck)
    ckrow.pack(fill="x", pady=(4, 0))
    ttk.Entry(ckrow, textvariable=v_cookiefile).pack(side="left", fill="x", expand=True)
    ttk.Button(ckrow, text="Escolher...", command=lambda: v_cookiefile.set(
        filedialog.askopenfilename(filetypes=[("cookies.txt", "*.txt"), ("Todos", "*.*")])
        or v_cookiefile.get())).pack(side="left", padx=(8, 0))

    def go1():
        link = v_link.get().strip()
        if not link:
            return messagebox.showwarning(APP_NAME, "Cole o link do vídeo.")
        cf = v_cookiefile.get().strip()
        if cf and not Path(cf).exists():
            return messagebox.showwarning(APP_NAME, "O arquivo cookies.txt não foi encontrado.")
        worker(baixar_video, link, v_dir1.get(), v_audio.get(), v_cookie.get(), cf, log, progress)

    b1 = ttk.Button(t1, text="Baixar", style="Accent.TButton", command=go1)
    b1.pack(anchor="w")
    buttons.append(b1)

    # ---- aba 2: galerias ----
    t2 = ttk.Frame(nb, padding=16)
    nb.add(t2, text="  Galerias / GIFs  ")
    ttk.Label(t2, text="Link do post ou da página (Kemono e outros sites de galeria)").pack(anchor="w")
    g_link = tk.StringVar()
    ttk.Entry(t2, textvariable=g_link).pack(fill="x", pady=(4, 12))
    ttk.Label(t2, text="Salvar em").pack(anchor="w")
    v_dir2 = tk.StringVar(value=str(default_dir()))
    folder_row(t2, v_dir2).pack(fill="x", pady=(4, 14))

    def go2():
        link = g_link.get().strip()
        if not link:
            return messagebox.showwarning(APP_NAME, "Cole o link.")
        worker(baixar_galeria, link, v_dir2.get(), log)

    b2 = ttk.Button(t2, text="Baixar", style="Accent.TButton", command=go2)
    b2.pack(anchor="w")
    buttons.append(b2)

    # ---- aba 3: status do WhatsApp ----
    t3 = ttk.Frame(nb, padding=16)
    nb.add(t3, text="  Status do WhatsApp  ")
    ttk.Label(t3, text="Vídeo").pack(anchor="w")
    s_file = tk.StringVar()
    row = ttk.Frame(t3)
    row.pack(fill="x", pady=(4, 12))
    ttk.Entry(row, textvariable=s_file).pack(side="left", fill="x", expand=True)
    ttk.Button(row, text="Escolher...", command=lambda: s_file.set(
        filedialog.askopenfilename(filetypes=[("Vídeos", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v"),
                                              ("Todos", "*.*")]) or s_file.get())).pack(side="left", padx=(8, 0))
    s_full = tk.BooleanVar(value=True)
    ttk.Checkbutton(t3, text="Preencher a tela inteira (9:16) com fundo desfocado, sem esticar",
                    variable=s_full).pack(anchor="w", pady=(0, 10))
    zrow = ttk.Frame(t3)
    zrow.pack(fill="x", pady=(0, 10))
    ttk.Label(zrow, text="Tamanho do vídeo na tela:", style="Muted.TLabel").pack(side="left")
    s_zoom = tk.IntVar(value=25)
    z_txt = tk.StringVar(value="25%")
    ttk.Scale(zrow, from_=0, to=100, variable=s_zoom, length=220,
              command=lambda v: z_txt.set(f"{int(float(v))}%")).pack(side="left", padx=10)
    ttk.Label(zrow, textvariable=z_txt, width=5).pack(side="left")
    ttk.Label(zrow, text="0% = vídeo inteiro (menor)  |  100% = enche a tela (corta as laterais)",
              style="Muted.TLabel").pack(side="left", padx=8)
    prow = ttk.Frame(t3)
    prow.pack(fill="x", pady=(0, 10))
    ttk.Label(prow, text="Parte que fica visível:", style="Muted.TLabel").pack(side="left")
    s_pos = tk.IntVar(value=50)
    p_txt = tk.StringVar(value="centro")
    ttk.Scale(prow, from_=0, to=100, variable=s_pos, length=220,
              command=lambda v: p_txt.set("esquerda" if float(v) < 33 else ("direita" if float(v) > 67 else "centro"))
              ).pack(side="left", padx=10)
    ttk.Label(prow, textvariable=p_txt, width=9).pack(side="left")
    ttk.Label(prow, text="(só importa quando o tamanho passa de 0%)", style="Muted.TLabel").pack(side="left", padx=8)
    o3 = ttk.Frame(t3)
    o3.pack(fill="x", pady=(0, 14))
    ttk.Label(o3, text="Duração máx. por parte (s):", style="Muted.TLabel").pack(side="left")
    s_dur = tk.StringVar(value="90")
    ttk.Entry(o3, textvariable=s_dur, width=5).pack(side="left", padx=(6, 20))
    ttk.Label(o3, text="Tamanho máx. (MB):", style="Muted.TLabel").pack(side="left")
    s_mb = tk.StringVar(value="16")
    ttk.Entry(o3, textvariable=s_mb, width=5).pack(side="left", padx=6)

    def go3():
        f = s_file.get().strip()
        if not f or not Path(f).exists():
            return messagebox.showwarning(APP_NAME, "Escolha um vídeo válido.")
        try:
            dur, mb = int(s_dur.get()), float(s_mb.get().replace(",", "."))
        except ValueError:
            return messagebox.showwarning(APP_NAME, "Duração e tamanho precisam ser números.")
        worker(preparar_status, f, s_full.get(), dur, mb, log, int(s_zoom.get()), int(s_pos.get()))

    def mostrar_preview(path):
        def _do():
            win = tk.Toplevel(root)
            win.title("Pré-visualização")
            win.configure(bg=BG)
            im = Image.open(path)
            im.thumbnail((360, 640))
            ph = ImageTk.PhotoImage(im)
            lbl = tk.Label(win, image=ph, bg=BG)
            lbl.image = ph
            lbl.pack(padx=12, pady=(12, 6))
            tk.Label(win, text="Assim o status vai aparecer.\nSe cortou algo importante, diminua o tamanho\nou mude a parte visível.",
                     bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(pady=(0, 12))
        root.after(0, _do)

    def go_prev():
        f = s_file.get().strip()
        if not f or not Path(f).exists():
            return messagebox.showwarning(APP_NAME, "Escolha um vídeo válido.")

        def job():
            mostrar_preview(previsualizar_status(f, int(s_zoom.get()), int(s_pos.get()), log))
        worker(job)

    brow = ttk.Frame(t3)
    brow.pack(anchor="w")
    b_prev = ttk.Button(brow, text="Pré-visualizar", command=go_prev)
    b_prev.pack(side="left", padx=(0, 10))
    buttons.append(b_prev)
    b3 = ttk.Button(brow, text="Preparar vídeo", style="Accent.TButton", command=go3)
    b3.pack(side="left")
    buttons.append(b3)
    ttk.Label(t3, text="As partes ficam numa pasta ao lado do vídeo original. Envie-as em ordem pelo celular.",
              style="Muted.TLabel", wraplength=640).pack(anchor="w", pady=(12, 0))

    # ---- aba 4: identificar música ----
    t4 = ttk.Frame(nb, padding=16)
    nb.add(t4, text="  Identificar música  ")
    ttk.Label(t4, text="De onde vem o som?").pack(anchor="w")
    m_src = tk.StringVar(value="computador")
    for txt, val in (("Som que está tocando no computador (melhor para memes e vídeos)", "computador"),
                     ("Microfone (música tocando em outro aparelho)", "microfone"),
                     ("Um arquivo de vídeo/áudio que eu já tenho", "arquivo")):
        ttk.Radiobutton(t4, text=txt, value=val, variable=m_src).pack(anchor="w", pady=1)
    mrow = ttk.Frame(t4)
    mrow.pack(fill="x", pady=(8, 8))
    m_file = tk.StringVar()
    ttk.Entry(mrow, textvariable=m_file).pack(side="left", fill="x", expand=True)
    ttk.Button(mrow, text="Arquivo...", command=lambda: (m_file.set(
        filedialog.askopenfilename(filetypes=[("Vídeo/áudio", "*.mp4 *.mov *.mkv *.webm *.mp3 *.wav *.m4a *.ogg"),
                                              ("Todos", "*.*")]) or m_file.get()),
        m_src.set("arquivo"))).pack(side="left", padx=(8, 0))
    mdur = ttk.Frame(t4)
    mdur.pack(fill="x", pady=(0, 10))
    ttk.Label(mdur, text="Tempo de escuta (s):", style="Muted.TLabel").pack(side="left")
    m_dur = tk.StringVar(value="15")
    ttk.Entry(mdur, textvariable=m_dur, width=5).pack(side="left", padx=6)
    ttk.Label(mdur, text="(mais tempo = mais chance de acertar com voz por cima)",
              style="Muted.TLabel").pack(side="left", padx=6)

    m_exata = tk.BooleanVar(value=True)
    ttk.Checkbutton(t4, text="Descobrir a versão exata (slowed, sped up...) - mais lento",
                    variable=m_exata).pack(anchor="w", pady=(0, 8))
    m_titulo = tk.StringVar(value="")
    m_info = tk.StringVar(value="")
    m_url = {"v": ""}
    ttk.Label(t4, textvariable=m_titulo, font=("Segoe UI", 15, "bold"), wraplength=680).pack(anchor="w", pady=(4, 0))
    ttk.Label(t4, textvariable=m_info, style="Muted.TLabel", wraplength=680).pack(anchor="w")

    def mostrar_resultado(r):
        def _do():
            if not r:
                m_titulo.set("Não consegui identificar")
                m_info.set("Tente de novo com mais tempo de escuta, volume mais alto ou menos fala por cima.")
                m_url["v"] = ""
            else:
                nome = f"{r['artista']} - {r['titulo']}"
                conf = r["votos"] / max(r["total"], 1)
                nivel = "alta" if conf >= 0.5 else ("média" if r["votos"] >= 2 else "baixa")
                linhas = []
                if r["alterada"]:
                    if r["velocidade"]:
                        pct = round(r["velocidade"] * 100)
                        tipo = "slowed (mais lenta)" if pct < 100 else "sped up (acelerada)"
                        m_titulo.set(f"{nome}  [{tipo}, ~{pct}% da velocidade]")
                    else:
                        m_titulo.set(f"{nome}  [versão alterada]")
                    linhas.append("O áudio do vídeo difere do original (velocidade/tom alterados).")
                    if r["versoes"]:
                        linhas.append("Versões no catálogo que podem ser a do vídeo: "
                                      + "; ".join(f"{a} - {t}" for a, t, _ in r["versoes"]))
                    else:
                        linhas.append("Não achei essa versão no catálogo; pode ser edição feita pelo criador do vídeo.")
                else:
                    m_titulo.set(nome)
                    linhas.append("Versão exata do catálogo.")
                linhas.append(f"Confiança {nivel}: {r['votos']} de {r['total']} trechos concordaram.")
                if r["outros"]:
                    linhas.append("Outras possibilidades: " + "; ".join(f"{a} - {t}" for a, t, _ in r["outros"][:2]))
                m_info.set("\n".join(linhas))
                m_url["v"] = r["url"]
            b_open.configure(state="normal" if m_url["v"] else "disabled")
        root.after(0, _do)

    def go4():
        fonte = m_src.get()
        if fonte == "arquivo" and not Path(m_file.get().strip()).exists():
            return messagebox.showwarning(APP_NAME, "Escolha um arquivo válido.")
        try:
            seg = max(5, min(int(m_dur.get()), 60))
        except ValueError:
            return messagebox.showwarning(APP_NAME, "O tempo de escuta precisa ser um número.")
        m_titulo.set("")
        m_info.set("")
        b_open.configure(state="disabled")
        worker(identificar_musica, fonte, m_file.get().strip(), seg, m_exata.get(), log, progress, mostrar_resultado)

    b4row = ttk.Frame(t4)
    b4row.pack(anchor="w", pady=(6, 0))
    b4 = ttk.Button(b4row, text="Ouvir e identificar", style="Accent.TButton", command=go4)
    b4.pack(side="left")
    buttons.append(b4)
    b_open = ttk.Button(b4row, text="Abrir no Shazam", state="disabled",
                        command=lambda: m_url["v"] and webbrowser.open(m_url["v"]))
    b_open.pack(side="left", padx=(10, 0))

    # ---- aba 5: Discord ----
    t5 = ttk.Frame(nb, padding=16)
    nb.add(t5, text="  Discord  ")
    ttk.Label(t5, text="Imagem (PNG, JPG, WebP ou GIF animado)").pack(anchor="w")
    d_file = tk.StringVar()
    drow = ttk.Frame(t5)
    drow.pack(fill="x", pady=(4, 12))
    ttk.Entry(drow, textvariable=d_file).pack(side="left", fill="x", expand=True)
    ttk.Button(drow, text="Escolher...", command=lambda: d_file.set(
        filedialog.askopenfilename(filetypes=[("Imagens", "*.png *.jpg *.jpeg *.webp *.gif *.bmp *.tif *.tiff"),
                                              ("Todos", "*.*")]) or d_file.get())).pack(side="left", padx=(8, 0))
    dtrow = ttk.Frame(t5)
    dtrow.pack(fill="x", pady=(0, 14))
    ttk.Label(dtrow, text="Usar como:", style="Muted.TLabel").pack(side="left")
    d_tipo = tk.StringVar(value=next(iter(DISCORD_TIPOS)))
    ttk.Combobox(dtrow, textvariable=d_tipo, state="readonly", width=28,
                 values=list(DISCORD_TIPOS)).pack(side="left", padx=8)

    def abrir_editor(arquivo, tipo, quadros, duracoes):
        _, out_w, out_h, redondo = DISCORD_TIPOS[tipo]
        orig = quadros[0]
        CW = 560
        if redondo:
            FW = FH = 380
        else:
            FW = 500
            FH = round(FW * out_h / out_w)
        CH = FH + 90
        fx0, fy0 = (CW - FW) // 2, (CH - FH) // 2

        proxy = orig.copy()
        proxy.thumbnail((2000, 2000), Image.LANCZOS)
        cover = max(FW / proxy.width, FH / proxy.height)
        z_min = min(1.0, min(FW / proxy.width, FH / proxy.height) / cover)
        fundo_moldura = _fundo_desfocado(proxy, FW, FH)

        sombra = sombra_editor(CW, CH, FW, FH, redondo)

        win = tk.Toplevel(root)
        win.title(f"Editar imagem - {tipo}")
        win.configure(bg=BG)
        win.resizable(False, False)
        win.transient(root)
        ttk.Label(win, text="Editar imagem", font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=16, pady=(14, 0))
        ttk.Label(win, text="Arraste para escolher o recorte. Use a barra ou a rodinha do mouse para aumentar/diminuir.",
                  style="Muted.TLabel").pack(anchor="w", padx=16, pady=(0, 8))
        cv = tk.Canvas(win, width=CW, height=CH, bg="#05080f", highlightthickness=0, cursor="fleur")
        cv.pack(padx=16)
        img_id = cv.create_image(0, 0, anchor="nw")
        if redondo:
            cv.create_oval(fx0, fy0, fx0 + FW, fy0 + FH, outline="#ffffff", width=2)
        else:
            cv.create_rectangle(fx0, fy0, fx0 + FW, fy0 + FH, outline="#ffffff", width=2)

        est = {"zoom": 1.0, "dx": 0.0, "dy": 0.0, "foto": None, "job": None, "arraste": None}

        def limitar():
            est["zoom"] = max(z_min, min(ZOOM_MAX, est["zoom"]))
            lx, ly = limites_editor(proxy.width, proxy.height, FW, FH, est["zoom"])
            est["dx"] = max(-lx, min(lx, est["dx"]))
            est["dy"] = max(-ly, min(ly, est["dy"]))

        def desenhar(rapido=False):
            limitar()
            z = est["zoom"]
            vista = vista_editor(proxy, CW, CH, FW, FH, z, est["dx"], est["dy"], fundo_moldura, sombra, rapido)
            est["foto"] = ImageTk.PhotoImage(vista)
            cv.itemconfigure(img_id, image=est["foto"])
            usado = min(orig.width, orig.height) / max(z, 1.0)
            z_txt.set(f"{z * 100:.0f}%")
            info.set(f"Saída {out_w}x{out_h} px  •  original {orig.width}x{orig.height}"
                     + ("" if z >= 0.999 else "  •  a sobra vira fundo desfocado")
                     + ("  •  zoom alto: pode ficar suave" if usado < min(out_w, out_h) * 0.75 else ""))
            if abs(z_var.get() - z) > 1e-6:
                z_var.set(z)

        def caprichado():
            # depois de mexer, redesenha com o filtro de alta qualidade
            if est["job"]:
                win.after_cancel(est["job"])
            est["job"] = win.after(160, desenhar)

        def ini_arraste(e):
            est["arraste"] = (e.x, e.y, est["dx"], est["dy"])

        def arrastar(e):
            if not est["arraste"]:
                return
            x, y, dx, dy = est["arraste"]
            est["dx"], est["dy"] = dx + (e.x - x) / FW, dy + (e.y - y) / FH
            desenhar(rapido=True)

        def fim_arraste(_e):
            est["arraste"] = None
            desenhar()

        def mudar_zoom(novo):
            est["zoom"] = novo
            desenhar(rapido=True)
            caprichado()

        def rodinha(e):
            passos = (e.delta / 120) if e.delta else (1 if getattr(e, "num", 0) == 4 else -1)
            mudar_zoom(est["zoom"] * (1.08 ** passos))

        cv.bind("<ButtonPress-1>", ini_arraste)
        cv.bind("<B1-Motion>", arrastar)
        cv.bind("<ButtonRelease-1>", fim_arraste)
        cv.bind("<MouseWheel>", rodinha)
        cv.bind("<Button-4>", rodinha)
        cv.bind("<Button-5>", rodinha)

        zr = ttk.Frame(win)
        zr.pack(fill="x", padx=16, pady=(10, 0))
        ttk.Button(zr, text="−", width=3, command=lambda: mudar_zoom(est["zoom"] / 1.15)).pack(side="left")
        z_var = tk.DoubleVar(value=1.0)
        ttk.Scale(zr, from_=z_min, to=ZOOM_MAX, variable=z_var, length=330,
                  command=lambda v: abs(float(v) - est["zoom"]) > 1e-4 and mudar_zoom(float(v))
                  ).pack(side="left", padx=8)
        ttk.Button(zr, text="+", width=3, command=lambda: mudar_zoom(est["zoom"] * 1.15)).pack(side="left")
        z_txt = tk.StringVar()
        ttk.Label(zr, textvariable=z_txt, width=6).pack(side="left", padx=(10, 0))
        ttk.Button(zr, text="Redefinir", command=lambda: (est.update(zoom=1.0, dx=0.0, dy=0.0), desenhar())
                   ).pack(side="right")
        info = tk.StringVar()
        ttk.Label(win, textvariable=info, style="Muted.TLabel").pack(anchor="w", padx=16, pady=(6, 0))

        br = ttk.Frame(win)
        br.pack(fill="x", padx=16, pady=(12, 14))

        def aplicar():
            z, dx, dy = est["zoom"], est["dx"], est["dy"]
            win.destroy()
            worker(salvar_discord, arquivo, quadros, duracoes, tipo, z, dx, dy, log)

        ttk.Button(br, text="Aplicar e salvar", style="Accent.TButton", command=aplicar).pack(side="right")
        ttk.Button(br, text="Cancelar", command=win.destroy).pack(side="right", padx=(0, 8))
        desenhar()
        try:
            win.wait_visibility()
            win.grab_set()  # trava a janela principal enquanto edita, como um popup
        except tk.TclError:
            pass

    def go5():
        f = d_file.get().strip()
        if not f or not Path(f).exists():
            return messagebox.showwarning(APP_NAME, "Escolha uma imagem válida.")
        tipo = d_tipo.get()

        def job():
            log(f"Abrindo {Path(f).name}...")
            quadros, duracoes = abrir_imagem_discord(f)
            root.after(0, lambda: abrir_editor(f, tipo, quadros, duracoes))
        worker(job)

    b5 = ttk.Button(t5, text="Abrir editor", style="Accent.TButton", command=go5)
    b5.pack(anchor="w")
    buttons.append(b5)
    ttk.Label(t5, text="O editor funciona como o do Discord: arraste para escolher o recorte e use a barra ou "
                       "a rodinha do mouse para aumentar/diminuir. O arquivo é salvo ao lado do original, já no "
                       "tamanho exato, em PNG sem perda. No Discord, envie esse arquivo e clique em Aplicar sem "
                       "mexer no zoom de lá — assim a qualidade não cai.",
              style="Muted.TLabel", wraplength=680).pack(anchor="w", pady=(12, 0))

    log("Bem-vindo ao Dex's Utilities. Escolha uma aba para começar.")

    # ---- splash ----
    sp = tk.Toplevel(root)
    sp.overrideredirect(True)
    sp.configure(bg=BG)
    w, h = 460, 340
    sp.geometry(f"{w}x{h}+{(sp.winfo_screenwidth() - w) // 2}+{(sp.winfo_screenheight() - h) // 2}")
    sp.attributes("-alpha", 0.0)
    sp.attributes("-topmost", True)
    frame = tk.Frame(sp, bg=BG, highlightbackground=ACCENT, highlightthickness=2)
    frame.pack(fill="both", expand=True)
    tk.Label(frame, image=logo_big, bg=BG).pack(pady=(32, 10))
    tk.Label(frame, text=APP_NAME, bg=BG, fg=FG, font=("Segoe UI", 24, "bold")).pack()
    tk.Label(frame, text="carregando...", bg=BG, fg=MUTED, font=("Segoe UI", 10)).pack(pady=(4, 14))
    canvas = tk.Canvas(frame, width=300, height=4, bg=CARD, highlightthickness=0)
    canvas.pack()
    fill = canvas.create_rectangle(0, 0, 0, 4, fill=ACCENT, width=0)

    steps = {"n": 0}
    total = 50  # 50 * 40ms = 2s

    def tick():
        n = steps["n"] = steps["n"] + 1
        canvas.coords(fill, 0, 0, 300 * min(n / total, 1), 4)
        if n <= 12:
            sp.attributes("-alpha", n / 12)
        if n >= total - 10:
            sp.attributes("-alpha", max((total - n) / 10, 0))
        if n >= total:
            sp.destroy()
            root.deiconify()
            return
        sp.after(40, tick)

    tick()
    root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--gallery-dl":
        _gallery_dl_main()
    else:
        run_gui()
