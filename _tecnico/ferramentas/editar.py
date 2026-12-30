#!/usr/bin/env python3
"""Editor de corte. Só usa Python, FFmpeg e whisper-cli, tudo local.

  editar.py analisar originais/video.mp4     -> transcreve, mede pausas, propõe cortes
  editar.py cortar   originais/video.mp4 --previa   (ou --final)

O plano fica em _tecnico/projetos/<nome>/cortes.json e pode ser editado antes de
cortar. O vídeo original é só lido, nunca alterado.
"""
import argparse, array, difflib, json, math, re, subprocess, sys, unicodedata, wave
from fractions import Fraction
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
MODELO = RAIZ / "_tecnico/modelos/ggml-small.bin"
ESTILO = RAIZ / "estilo/meu-estilo.md"
JANELA = 0.01  # segundos por medida de volume
HESITACAO = re.compile(r"^(é{2,}|e{3,}|ã+h*|h[uã]+m*|hm+|u+h+m*)$")


def rodar(cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, errors="replace")
    if r.returncode:
        sys.exit(f"Erro em {cmd[0]}:\n{r.stderr[-2000:]}")
    return r.stdout


def ler_estilo():
    texto = ESTILO.read_text(encoding="utf-8")
    def numero(rotulo):
        m = re.search(rf"^- {rotulo}:\s*([\d.,]+)\s*s\b", texto, re.M | re.I)
        if not m:
            sys.exit(f'Não achei a linha "- {rotulo}: ... s" em {ESTILO}')
        return float(m[1].replace(",", "."))
    return numero("Pausa máxima"), numero("Respiro na emenda")


def info(video):
    d = json.loads(rodar(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", video]))
    v = next((s for s in d["streams"] if s["codec_type"] == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    if not v or not any(s["codec_type"] == "audio" for s in d["streams"]):
        sys.exit("O arquivo precisa ter imagem e som.")
    fps = Fraction(v["avg_frame_rate"]) if v["avg_frame_rate"] != "0/0" else Fraction(v["r_frame_rate"])
    if v.get("color_transfer") in ("arib-std-b67", "smpte2084"):
        print("AVISO: vídeo HDR. As cores podem mudar na exportação; confira a prévia.")
    return float(d["format"]["duration"]), fps


def extrair_audio(video, destino, taxa, canais):
    rodar(["ffmpeg", "-v", "error", "-y", "-i", video, "-map", "0:a:0", "-vn",
           "-af", "aresample=async=1:first_pts=0", "-ar", taxa, "-ac", canais, "-c:a", "pcm_s16le", destino])


def medir_fala(wav):
    """Blocos [início, fim] com som, com limite de volume ajustado à gravação."""
    with wave.open(str(wav)) as w:
        n = int(w.getframerate() * JANELA)
        volumes = []
        while True:
            a = array.array("h", w.readframes(n))
            if not a:
                break
            rms = math.sqrt(sum(x * x for x in a) / len(a))
            volumes.append(20 * math.log10(max(rms, 0.3) / 32768))
    ordem = sorted(volumes)
    fundo, alto = ordem[len(ordem) // 10], ordem[int(len(ordem) * 0.95)]
    limite = min(max(fundo + 8, alto - 35), alto - 12)
    blocos = []
    for i, v in enumerate(volumes):
        if v > limite:
            t = i * JANELA
            if blocos and t - blocos[-1][1] < 0.05:
                blocos[-1][1] = t + JANELA
            else:
                blocos.append([t, t + JANELA])
    return blocos, limite, volumes


def transcrever(wav, base):
    if not Path(f"{base}.json").exists():  # apague o arquivo para transcrever de novo
        rodar(["whisper-cli", "-m", MODELO, "-l", "pt", "-f", wav, "-ojf", "-of", base, "-np",
               "--prompt", "Éééé, ãh, hum... então, é, eu, eu queria dizer que, ééé, tipo assim."])
    dados = json.loads(Path(f"{base}.json").read_bytes().decode("utf-8", "replace"))
    palavras = []
    for seg in dados["transcription"]:
        for tk in seg["tokens"]:
            t = tk["text"]
            if t.startswith("[_"):
                continue
            ini, fim = tk["offsets"]["from"] / 1000, tk["offsets"]["to"] / 1000
            if palavras and not t.startswith(" "):
                palavras[-1]["texto"] += t
                palavras[-1]["fim"] = fim
            else:
                palavras.append({"texto": t.strip(), "ini": ini, "fim": fim})
    frases = [{"ini": s["offsets"]["from"] / 1000, "fim": s["offsets"]["to"] / 1000,
               "texto": s["text"].strip()} for s in dados["transcription"]]
    return palavras, frases


def simples(t):
    t = unicodedata.normalize("NFD", t.lower())
    return re.sub(r"[^a-z0-9 ]", "", "".join(c for c in t if not unicodedata.combining(c))).strip()


def tempo(s):
    return f"{int(s // 60)}:{s % 60:05.2f}".replace(".", ",")


def analisar(video):
    pausa_max, respiro = ler_estilo()
    pasta = RAIZ / "_tecnico/projetos" / video.stem
    pasta.mkdir(parents=True, exist_ok=True)
    dur, fps = info(video)
    wav = pasta / "fala.wav"
    extrair_audio(video, wav, 16000, 1)
    blocos, limite, volumes = medir_fala(wav)
    if not blocos:
        sys.exit("Não encontrei fala neste vídeo.")
    palavras, frases = transcrever(wav, pasta / "transcricao")

    # junta blocos separados por pausas curtas; o que sobra entre eles é pausa a cortar
    trechos = [blocos[0][:]]
    for a, b in blocos[1:]:
        if a - trechos[-1][1] >= pausa_max - 0.001:
            trechos.append([a, b])
        else:
            trechos[-1][1] = b
    cortes, m = [], respiro / 2

    def rabo(t, passo):
        """Quanto o som ainda morre (fim baixinho de palavra) além da borda, até 60 ms."""
        i, k = round(t / JANELA) + (0 if passo > 0 else -1), 0
        while k < 6 and 0 <= i < len(volumes) and volumes[i] > limite - 7:
            i, k = i + passo, k + 1
        return k * JANELA

    if trechos[0][0] > pausa_max:
        cortes.append([0, trechos[0][0] - m, "pausa no começo"])
    for x, y in zip(trechos, trechos[1:]):
        # em quadros inteiros; o silêncio que sobra nunca passa da pausa máxima
        qa = round((x[1] + rabo(x[1], 1) + m) * fps)
        qb = round((y[0] - rabo(y[0], -1) - m) * fps)
        while (y[0] - x[1]) - float((qb - qa) / fps) >= pausa_max - 0.01:
            qb += 1
        cortes.append([float(qa / fps), float(qb / fps), f"pausa de {y[0] - x[1]:.2f} s".replace(".", ",")])
    if dur - trechos[-1][1] > pausa_max:
        cortes.append([trechos[-1][1] + m, dur, "pausa no fim"])

    # estalos: som muito curto, isolado e sem palavra
    # o tempo de cada palavra é aproximado: ela vai para o trecho com que mais coincide
    # ou, se cair numa pausa, para o mais próximo. Sons curtos demais não recebem palavra.
    falados = [i for i, (a, b) in enumerate(trechos) if b - a >= 0.12]
    listas = [[] for _ in trechos]
    for p in palavras:
        if falados:
            i = max(falados, key=lambda k: min(p["fim"], trechos[k][1]) - max(p["ini"], trechos[k][0]))
            listas[i].append(p["texto"])
    textos = [" ".join(x) for x in listas]
    for (a, b), t in zip(trechos, textos):
        if b - a < 0.12 and not t:
            cortes.append([a - m, b + m, "estalo"])
    for p in palavras:
        if HESITACAO.match(re.sub(r"[^\wéãẽ]", "", p["texto"].lower())):
            cortes.append([p["ini"], p["fim"], f'hesitação "{p["texto"]}" (CONFERIR)'])
    # repetição: trecho seguinte começa quase igual -> sai o anterior, fica o último
    for i in range(len(trechos) - 1):
        a, b = simples(textos[i]), simples(textos[i + 1])
        if len(a.split()) >= 2 and difflib.SequenceMatcher(None, a, b[:len(a) + 5]).ratio() > 0.8:
            cortes.append([trechos[i][0] - m, trechos[i + 1][0] - m,
                           f'repetição: sai "{textos[i]}", fica a última'])
    plano = {"video": str(video), "duracao": dur, "limite_db": round(limite, 1),
             "trechos": [{"ini": round(a, 3), "fim": round(b, 3), "texto": t}
                         for (a, b), t in zip(trechos, textos)],
             "frases_whisper": frases,
             "cortes": [{"ini": round(max(0, a), 4), "fim": round(min(dur, b), 4), "motivo": r, "aprovado": True}
                        for a, b, r in sorted(cortes)]}
    (pasta / "cortes.json").write_text(json.dumps(plano, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Duração: {tempo(dur)}\n\nFALA:")
    for t in plano["trechos"]:
        print(f'  {tempo(t["ini"])} a {tempo(t["fim"])}  {t["texto"] or "(sem palavra reconhecida)"}')
    print("\nCORTES PROPOSTOS:")
    for i, c in enumerate(plano["cortes"], 1):
        print(f'  {i}. {tempo(c["ini"])} a {tempo(c["fim"])}  {c["motivo"]}')
    print(f"\nPlano: {pasta / 'cortes.json'}")


def cortar(video, final):
    pasta = RAIZ / "_tecnico/projetos" / video.stem
    plano = json.loads((pasta / "cortes.json").read_text(encoding="utf-8"))
    dur, fps = info(video)
    total = int(dur * fps)
    fora = sorted((round(c["ini"] * fps), min(total, round(c["fim"] * fps)))
                  for c in plano["cortes"] if c["aprovado"])
    fica, pos = [], 0
    for a, b in fora:
        if a > pos:
            fica.append((pos, a))
        pos = max(pos, b)
    if pos < total:
        fica.append((pos, total))
    if not fica:
        sys.exit("O plano corta o vídeo inteiro.")

    # som: corte exato em cima dos quadros, com 5 ms de suavização para não estalar
    bruto, cortado = pasta / "som.wav", pasta / "som-cortado.wav"
    extrair_audio(video, bruto, 48000, 2)
    rampa = 240
    with wave.open(str(bruto)) as e, wave.open(str(cortado), "wb") as s:
        s.setparams(e.getparams())
        for a, b in fica:
            i, f = round(a / fps * 48000), round(b / fps * 48000)
            e.setpos(min(i, e.getnframes()))
            am = array.array("h", e.readframes(f - i))
            am.extend([0] * ((f - i) * 2 - len(am)))
            n = len(am) // 2
            for k in range(min(rampa, n // 2)):
                for c in (0, 1):
                    am[2 * k + c] = int(am[2 * k + c] * k / rampa)
                    j = 2 * (n - 1 - k) + c
                    am[j] = int(am[j] * k / rampa)
            s.writeframes(am.tobytes())

    filtro = f"fps={fps}:start_time=0,select='" + "+".join(f"between(n,{a},{b - 1})" for a, b in fica)
    filtro += f"',setpts=N/({fps})/TB"
    if not final:
        filtro += ",scale='if(gt(iw,ih),-2,min(540,iw))':'if(gt(iw,ih),min(540,ih),-2)'"
    filtro += ",scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p"
    (pasta / "filtro.txt").write_text(filtro)
    destino, nome = RAIZ / ("final" if final else "previas"), video.stem + ("-editado" if final else "-previa")
    v = 1
    while (saida := destino / f"{nome}-v{v}.mp4").exists():
        v += 1
    rodar(["ffmpeg", "-v", "error", "-n", "-i", video, "-i", cortado, "-map", "0:v:0", "-map", "1:a:0",
           "-filter_script:v", pasta / "filtro.txt", "-r", str(fps), "-c:v", "libx264",
           "-crf", "18" if final else "28", "-preset", "medium" if final else "veryfast",
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", saida])
    bruto.unlink(); cortado.unlink()
    print(f"Pronto: {saida}\nAntes: {tempo(dur)}  Depois: {tempo(info(saida)[0])}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("acao", choices=["analisar", "cortar"])
    p.add_argument("video", type=Path)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--previa", action="store_true")
    g.add_argument("--final", action="store_true")
    a = p.parse_args()
    video = a.video.resolve()
    if not video.is_file():
        sys.exit(f"Não achei o vídeo: {video}")
    if a.acao == "analisar":
        analisar(video)
    elif a.previa or a.final:
        cortar(video, a.final)
    else:
        sys.exit("Escolha --previa ou --final.")
