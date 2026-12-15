#!/usr/bin/env python3
"""
generate_audio.py — génère les MP3 TOEIC Listening (Part 2, 3 et 4) avec edge-tts.

Lit un pack JSON au format de l'onglet « Importer des annales » d'Antiscroll et écrit
un MP3 par question Part 2 et par dialogue/annonce Part 3-4 dans ./audio/.

Voix neuronales ETS : US (Andrew/Ava), UK (Ryan/Sonia), AU (William/Natasha), CA (Liam/Clara).
- Si un élément contient "voices", elles sont respectées :
    Part 2   : {"question": "<voix>", "answers": "<voix>"}
    Part 3-4 : {"M": "<voix>", "W": "<voix>", "M2": "<voix>", "W2": "<voix>", "N": "<voix>"}
- Locuteurs Part 3-4 : M, W, M2, W2 (dialogue à 3 ou 4 voix), N (narrateur Part 4).
- Sinon, les voix tournent automatiquement : chaque locuteur a un accent différent.

Chaque réplique est synthétisée séparément puis assemblée avec de vrais silences MP3
(pas de dépendance à ffmpeg).

Usage :
    python generate_audio.py toeic_pack_850.json
Options :
    --out audio        dossier de sortie (par défaut ./audio)
    --force            régénère les fichiers déjà présents
    --rate +0%         vitesse edge-tts (ex. -5%, +10%)
    --no-intro         sans la phrase « Questions 1 through 3 refer to… » en Part 3-4
    --only ID          ne traite que cet id (option répétable)
"""
import argparse
import asyncio
import json
import pathlib
import sys

try:
    import edge_tts
except ImportError:
    sys.exit("edge-tts n'est pas installé. Lance d'abord : pip install edge-tts")

# --------------------------------------------------------------------------- voix
# Les 4 accents officiels ETS, une voix homme / femme par accent (voix neuronales edge-tts).
VOICES = {
    "US": {"M": "en-US-AndrewNeural",  "W": "en-US-AvaNeural"},
    "GB": {"M": "en-GB-RyanNeural",    "W": "en-GB-SoniaNeural"},
    "AU": {"M": "en-AU-WilliamNeural", "W": "en-AU-NatashaNeural"},
    "CA": {"M": "en-CA-LiamNeural",    "W": "en-CA-ClaraNeural"},
}
ACCENTS = ["US", "GB", "AU", "CA"]
ALL = [VOICES[a][g] for a in ACCENTS for g in "MW"]

# ------------------------------------------------------------------------ pauses (ms)
LEAD_IN = 400            # silence avant le premier mot
P2_AFTER_QUESTION = 700  # entre la question et (A)
P2_BETWEEN_CHOICES = 500 # entre (A), (B) et (C)
SPEAKER_CHANGE = 350     # entre deux locuteurs différents
SAME_SPEAKER = 200       # entre deux répliques du même locuteur
AFTER_INTRO = 900        # après « Questions 1 through 3 refer to… »
TAIL = 700               # silence final

CONCURRENCY = 3
RETRIES = 4

# ------------------------------------------------------------- outils MP3 (sans ffmpeg)
_BR = {1: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
       2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]}
_SR = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def _header(b: bytes):
    """Décode l'en-tête d'une trame MPEG Layer III, ou None."""
    if len(b) < 4 or b[0] != 0xFF or (b[1] & 0xE0) != 0xE0:
        return None
    ver, layer = (b[1] >> 3) & 3, (b[1] >> 1) & 3
    br_i, sr_i, pad = (b[2] >> 4) & 0xF, (b[2] >> 2) & 3, (b[2] >> 1) & 1
    if ver == 1 or layer != 1 or br_i in (0, 15) or sr_i == 3:
        return None
    mpeg1 = ver == 3
    br = _BR[1 if mpeg1 else 2][br_i] * 1000
    sr = _SR[ver][sr_i]
    coef = 144 if mpeg1 else 72
    return {"size": coef * br // sr + pad, "nopad": coef * br // sr, "sr": sr, "spf": 1152 if mpeg1 else 576, "mono": (b[3] >> 6) == 3, "mpeg1": mpeg1}


def frames(data: bytes):
    """Retourne la liste des trames audio (sans ID3 ni trame d'info Xing/Info)."""
    if data[:3] == b"ID3":
        size = ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) | ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
        data = data[10 + size:]
    if data[-128:-125] == b"TAG":
        data = data[:-128]
    out, i, n = [], 0, len(data)
    while i < n - 4:
        h = _header(data[i:i + 4])
        if h and i + h["size"] <= n:
            out.append(data[i:i + h["size"]])
            i += h["size"]
        else:
            i += 1
    if out:
        h = _header(out[0])
        side = (17 if h["mono"] else 32) if h["mpeg1"] else (9 if h["mono"] else 17)
        if out[0][4 + side:4 + side + 4] in (b"Xing", b"Info"):
            out = out[1:]
    return out


def silence(ref_frame: bytes, ms: int) -> bytes:
    """Trames muettes au même format que ref_frame (en-tête copié, données à zéro)."""
    hdr = bytearray(ref_frame[:4])
    hdr[1] |= 0x01           # pas de CRC
    hdr[2] &= ~0x02 & 0xFF   # pas de padding
    h = _header(bytes(hdr))
    frame = bytes(hdr) + b"\x00" * (h["nopad"] - 4)
    count = max(1, round(ms / 1000 * h["sr"] / h["spf"]))
    return frame * count


# ------------------------------------------------------------------------ synthèse
async def synth(text: str, voice: str, rate: str) -> bytes:
    last = None
    for attempt in range(RETRIES):
        try:
            buf = bytearray()
            async for chunk in edge_tts.Communicate(text, voice, rate=rate).stream():
                if chunk["type"] == "audio":
                    buf += chunk["data"]
            if buf:
                return bytes(buf)
            raise RuntimeError("réponse audio vide")
        except Exception as e:  # réseau, quota, etc. : on réessaie avec un délai croissant
            last = e
            await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"échec edge-tts ({voice}) : {last}")


async def render(segments, rate: str) -> bytes:
    """segments = [(texte, voix, pause_après_ms)] → MP3 assemblé."""
    parts = [await synth(t, v, rate) for t, v, _ in segments]
    fr = [frames(p) for p in parts]
    ref = next((f[0] for f in fr if f), None)
    if ref is None:
        raise RuntimeError("aucune trame MP3 exploitable")
    out = bytearray(silence(ref, LEAD_IN))
    for (_, _, pause), f in zip(segments, fr):
        out += b"".join(f)
        out += silence(ref, pause)
    return bytes(out)


# -------------------------------------------------------------------- construction
LETTERS = "ABC"


def cast(idx):
    """Distribution des voix d'un enregistrement : chaque rôle a un accent différent."""
    acc = lambda off: ACCENTS[(idx + off) % 4]
    return {
        "M": VOICES[acc(0)]["M"], "W": VOICES[acc(1)]["W"],
        "M2": VOICES[acc(2)]["M"], "W2": VOICES[acc(3)]["W"],
        "N": VOICES[acc(idx // 4)]["W" if idx % 2 else "M"],
        "Q": VOICES[acc(0)]["M" if idx % 2 else "W"], "A": VOICES[acc(1)]["W" if idx % 2 else "M"],
    }


def p2_segments(item, idx):
    sc = item.get("script") or {}
    if not sc.get("question") or len(sc.get("choices", [])) != 3:
        raise ValueError("script Part 2 incomplet (question + 3 choix)")
    v, c = item.get("voices") or {}, cast(idx)
    qv, av = v.get("question") or c["Q"], v.get("answers") or c["A"]
    seg = [(sc["question"], qv, P2_AFTER_QUESTION)]
    for i, ch in enumerate(sc["choices"]):
        seg.append((f"{LETTERS[i]}. {ch}", av, P2_BETWEEN_CHOICES if i < 2 else TAIL))
    return seg


def speaker(l):
    s = str(l.get("s") or l.get("speaker") or "N").upper().replace(" ", "")
    return s if s in ("M", "W", "M2", "W2", "N") else (s[:1] if s[:1] in "MWN" else "N")


def p34_segments(item, idx, intro: bool):
    lines = item.get("script")
    if isinstance(lines, str):
        lines = [{"s": "N", "t": lines}]
    lines = [l for l in (lines or []) if (l.get("t") or l.get("text"))]
    if not lines:
        raise ValueError("script Part 3-4 vide")
    roles = dict(cast(idx))
    roles.update(item.get("voices") or {})
    seg = []
    if intro:
        n = len(item.get("questions") or []) or 3
        kind = "talk" if item.get("part") == 4 else "conversation"
        used = {roles.get(speaker(l), roles["N"]) for l in lines}
        narrator = next((x for x in ALL if x not in used), ALL[0])
        seg.append((f"Questions 1 through {n} refer to the following {kind}.", narrator, AFTER_INTRO))
    for k, l in enumerate(lines):
        role = speaker(l)
        nxt = speaker(lines[k + 1]) if k + 1 < len(lines) else None
        pause = TAIL if nxt is None else (SPEAKER_CHANGE if nxt != role else SAME_SPEAKER)
        seg.append((l.get("t") or l.get("text"), roles.get(role, roles["N"]), pause))
    return seg


def out_path(item, out_dir: pathlib.Path) -> pathlib.Path:
    name = pathlib.Path(item.get("audioFile") or f"{item['id']}.mp3").name
    if not name.lower().endswith(".mp3"):
        name += ".mp3"
    return out_dir / name


async def main():
    ap = argparse.ArgumentParser(description="Génère les MP3 TOEIC Listening avec edge-tts.")
    ap.add_argument("json_file")
    ap.add_argument("--out", default="audio")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--rate", default="+0%")
    ap.add_argument("--no-intro", action="store_true")
    ap.add_argument("--only", action="append", default=[])
    a = ap.parse_args()

    raw = json.loads(pathlib.Path(a.json_file).read_text(encoding="utf-8"))
    items = raw if isinstance(raw, list) else raw.get("questions", [])
    out_dir = pathlib.Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    jobs, idx = [], 0
    for it in items:
        if not isinstance(it, dict) or it.get("cat") not in ("t_p2", "t_p34"):
            continue
        if a.only and it.get("id") not in a.only:
            continue
        try:
            seg = p2_segments(it, idx) if it["cat"] == "t_p2" else p34_segments(it, idx, not a.no_intro)
        except ValueError as e:
            print(f"  ✗ {it.get('id')} : {e}")
            continue
        jobs.append((it, seg))
        idx += 1

    if not jobs:
        sys.exit("Aucune question Listening (t_p2 / t_p34) trouvée dans ce fichier.")

    sem = asyncio.Semaphore(CONCURRENCY)
    stats = {"ok": 0, "skip": 0, "err": 0}

    async def run(it, seg):
        path = out_path(it, out_dir)
        if path.exists() and not a.force:
            stats["skip"] += 1
            print(f"  = {path} (existe déjà, --force pour régénérer)")
            return
        async with sem:
            try:
                data = await render(seg, a.rate)
                tmp = path.with_suffix(".tmp")
                tmp.write_bytes(data)
                tmp.replace(path)
                voices = sorted({v.split('-')[1] + ':' + v.split('-')[2].replace('Neural', '') for _, v, _ in seg})
                stats["ok"] += 1
                print(f"  ✓ {path}  ({len(seg)} segments · {', '.join(voices)})")
            except Exception as e:
                stats["err"] += 1
                print(f"  ✗ {it['id']} : {e}")

    print(f"Génération de {len(jobs)} fichier(s) dans {out_dir.resolve()} …")
    await asyncio.gather(*(run(it, seg) for it, seg in jobs))
    print(f"\nTerminé : {stats['ok']} créé(s), {stats['skip']} ignoré(s), {stats['err']} erreur(s).")
    print("Place le dossier audio/ à côté d'index.html sur ton hébergement.")


if __name__ == "__main__":
    asyncio.run(main())
