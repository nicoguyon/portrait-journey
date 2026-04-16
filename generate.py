#!/usr/bin/env python3
"""
Portrait Journey — transforme UNE photo en vidéo cinématique 15s (3 scènes + voix off + musique).

Usage :
  python3 generate.py --image /chemin/photo.jpg
  python3 generate.py --image photo.jpg --theme "Tokyo printemps" --out ~/video

Pipeline :
  1. Analyse photo (Gemini Vision)
  2. Compose 3 scènes cohérentes dans le thème
  3. Génère 3 images 4K (Gemini 3 Pro avec ancrage visuel)
  4. Anime en parallèle (Kling 2.5 Turbo Pro via fal.ai)
  5. Voix off FR (ElevenLabs multilingual v2)
  6. Musique instrumentale (Suno V4.5)
  7. Montage FFmpeg 9:16
"""
import os, sys, time, json, argparse, subprocess, concurrent.futures
from pathlib import Path

import requests
import boto3
from google import genai
from google.genai import types

# ═══════════════════════════════════════════════════════════════
# API KEYS (voir ~/CLAUDE.md)
# ═══════════════════════════════════════════════════════════════
GEMINI_KEY  = "AIzaSyD2A7w051uDmi5C3Aax-5zGsBmcwGzuzEM"
FAL_KEY     = "02ec4f4a-c422-4bc7-a358-9b5fa6427484:df7935360caea797d69837c511f3806f"
ELEVEN_KEY  = "sk_02e602a3ac23cfe33f5dc2ff426e47d403043fef1701ff28"
SUNO_KEY    = "a77bfd537373bcfd264e7f672aa0b652"

R2_ACCOUNT  = "239fd85bc534649a798bd180f280386e"
R2_KEY      = "e2e8f777a921817807ad65db43f3e373"
R2_SECRET   = "c0a853d3b5df6f78751b49dbdc753a786bf0353074d13f210a8a0b11c02e5b76"
R2_BUCKET   = "eram"
R2_PUBLIC   = "https://pub-536e22068e764b9bafbad4eae700ea0b.r2.dev"

DEFAULT_VOICE = "XB0fDUnXU5powFXDhCwa"  # Charlotte FR

KLING_ENDPOINT = "https://queue.fal.run/fal-ai/kling-video/v2.5-turbo/pro/image-to-video"
KLING_STATUS   = "https://queue.fal.run/fal-ai/kling-video/requests/{rid}/status"
KLING_RESULT   = "https://queue.fal.run/fal-ai/kling-video/requests/{rid}"

# ═══════════════════════════════════════════════════════════════
# STEP 1 — Analyse photo + thème
# ═══════════════════════════════════════════════════════════════
def analyze_and_compose(photo_path: Path, theme: str, gclient):
    """Extrait description + tenue + 3 scènes cohérentes."""
    print("[1/7] Analyse photo + composition des 3 scènes...")
    with open(photo_path, "rb") as f:
        img_part = types.Part.from_bytes(data=f.read(), mime_type="image/jpeg" if photo_path.suffix.lower() in (".jpg", ".jpeg") else "image/png")

    meta_prompt = f"""Analyze this photo and respond ONLY with a JSON object (no markdown, no prose):
{{
  "person": "precise description of the person — age range, gender, hair (color, length, style), face features, skin tone, silhouette",
  "outfit": "EXACT outfit description — every garment, color, material, accessories, shoes, bag, jewelry",
  "mood": "personal vibe and energy (elegant, sporty, artistic, etc.)",
  "scenes": [
    {{"name": "01_scene_a", "setting": "specific location in the theme", "action": "what she/he is doing", "light": "time of day + light quality"}},
    {{"name": "02_scene_b", "setting": "different location", "action": "different action", "light": "different light"}},
    {{"name": "03_scene_c", "setting": "third distinct location", "action": "third action", "light": "third light"}}
  ]
}}

Theme of the day: {theme}

The 3 scenes must depict the same person wearing the SAME outfit throughout, at different moments of a coherent day, at distinct photogenic locations that fit the theme. Be specific and evocative."""

    resp = gclient.models.generate_content(
        model="gemini-2.5-flash",
        contents=[img_part, meta_prompt],
    )
    raw = resp.candidates[0].content.parts[0].text.strip()
    # Clean markdown fences
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    data = json.loads(raw.strip())
    print(f"  Person: {data['person'][:100]}...")
    print(f"  Outfit: {data['outfit'][:100]}...")
    for s in data["scenes"]:
        print(f"  · {s['name']} — {s['setting']}")
    return data, img_part


# ═══════════════════════════════════════════════════════════════
# STEP 2 — Génère 3 images 4K avec ancrage visuel
# ═══════════════════════════════════════════════════════════════
def generate_scenes(meta: dict, img_part, gclient, out_dir: Path, ratio: str):
    print("\n[2/7] Génération 3 images 4K (Gemini 3 Pro)...")
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    anchor = f"the EXACT SAME person from the reference image — {meta['person']}, wearing the IDENTICAL outfit: {meta['outfit']}. Preserve every facial feature, hair, and outfit detail faithfully."
    for scene in meta["scenes"]:
        prompt = (
            f"Hyper-realistic 4K editorial photograph of {anchor} "
            f"Setting: {scene['setting']}. Action: {scene['action']}. Light: {scene['light']}. "
            f"Cinematic composition, shallow depth of field, 35mm film look, Kodak Portra 400 color grading, "
            f"natural expressive pose, {meta['mood']} mood. Ultra sharp skin texture, magazine editorial quality."
        )
        print(f"  · {scene['name']}...", end=" ", flush=True)
        resp = gclient.models.generate_content(
            model="gemini-3-pro-image-preview",
            contents=[img_part, prompt],
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE", "TEXT"],
                image_config=types.ImageConfig(aspect_ratio=ratio, image_size="4K"),
            ),
        )
        for part in resp.candidates[0].content.parts:
            if part.inline_data:
                p = out_dir / f"{scene['name']}.png"
                with open(p, "wb") as f:
                    f.write(part.inline_data.data)
                paths.append(p)
                print(f"-> {p.name}")
                break
    return paths


# ═══════════════════════════════════════════════════════════════
# STEP 3 — Upload R2 + Kling animation (3 parallel)
# ═══════════════════════════════════════════════════════════════
def animate_all(image_paths, meta: dict, clips_dir: Path, ratio: str):
    print("\n[3/7] Upload R2 + animation Kling 2.5 Pro...")
    clips_dir.mkdir(parents=True, exist_ok=True)
    s3 = boto3.client(
        "s3",
        endpoint_url=f"https://{R2_ACCOUNT}.r2.cloudflarestorage.com",
        aws_access_key_id=R2_KEY, aws_secret_access_key=R2_SECRET, region_name="auto",
    )
    session_id = str(int(time.time()))
    headers = {"Authorization": f"Key {FAL_KEY}", "Content-Type": "application/json"}

    jobs = []
    for img_path, scene in zip(image_paths, meta["scenes"]):
        key = f"portrait-journey/{session_id}/{img_path.name}"
        s3.upload_file(str(img_path), R2_BUCKET, key, ExtraArgs={"ContentType": "image/png"})
        url = f"{R2_PUBLIC}/{key}"

        anim_prompt = (
            f"The person walks or moves naturally in the scene, {scene['action'].lower()}, "
            f"hair moving softly in the breeze, subtle natural smile, gentle ambient motion around "
            f"(leaves rustling, light flickering). Cinematic slow dolly-in camera, shallow depth of field, "
            f"smooth, photorealistic. PRESERVE face and outfit exactly."
        )
        payload = {
            "prompt": anim_prompt,
            "image_url": url,
            "duration": "5",
            "aspect_ratio": ratio,
            "negative_prompt": "face morphing, distorted features, outfit changing, blurry, cartoon, deformed",
            "cfg_scale": 0.5,
        }
        r = requests.post(KLING_ENDPOINT, headers=headers, json=payload, timeout=60)
        r.raise_for_status()
        rid = r.json()["request_id"]
        print(f"  · {scene['name']} submitted: {rid}")
        jobs.append((scene["name"], rid))

    def wait_and_dl(name, rid):
        status_url = KLING_STATUS.format(rid=rid)
        result_url = KLING_RESULT.format(rid=rid)
        for i in range(240):
            time.sleep(5)
            st = requests.get(status_url, headers=headers, timeout=30)
            if st.status_code != 200:
                continue
            s = st.json().get("status")
            if s == "COMPLETED":
                break
            if s in ("FAILED", "ERROR"):
                raise RuntimeError(f"{name}: {st.text}")
        res = requests.get(result_url, headers=headers, timeout=60).json()
        video_url = res["video"]["url"]
        out = clips_dir / f"{name}.mp4"
        with open(out, "wb") as f:
            f.write(requests.get(video_url, timeout=600).content)
        print(f"  ✓ {out.name}")
        return out

    print("  Attente + téléchargement parallèle...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        futures = {ex.submit(wait_and_dl, n, r): n for n, r in jobs}
        results = {}
        for f in concurrent.futures.as_completed(futures):
            results[futures[f]] = f.result()
    # Conserve l'ordre des scènes
    return [results[s["name"]] for s in meta["scenes"]]


# ═══════════════════════════════════════════════════════════════
# STEP 4 — Voix off FR (texte auto ou fourni)
# ═══════════════════════════════════════════════════════════════
def compose_voiceover_text(meta: dict, theme: str, gclient) -> str:
    print("\n[4a/7] Composition texte voix off (Gemini)...")
    prompt = f"""Write a short, poetic French voiceover narrating a day in the life of this person.

Theme: {theme}
Person: {meta['person']}
Mood: {meta['mood']}
Three scenes: {', '.join([s['setting'] + ' (' + s['action'] + ')' for s in meta['scenes']])}

Constraints:
- Pure French, elegant and warm, as in a Vogue editorial
- Around 25 spoken words total (will be 10-12 seconds spoken)
- 3-4 short sentences, each evoking one scene
- NO mention of clothing/outfit, just atmosphere and emotion
- End on an evocative note

Respond with ONLY the French text, no preamble, no quotation marks."""
    resp = gclient.models.generate_content(model="gemini-2.5-flash", contents=prompt)
    text = resp.candidates[0].content.parts[0].text.strip().strip('"').strip("'")
    print(f"  Texte: {text}")
    return text


def generate_voiceover(text: str, out: Path, voice_id: str):
    print("\n[4b/7] Voix off ElevenLabs...")
    out.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    r = requests.post(
        url,
        headers={"xi-api-key": ELEVEN_KEY, "Content-Type": "application/json"},
        json={
            "text": text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "style": 0.3, "use_speaker_boost": True},
        },
        timeout=120,
    )
    r.raise_for_status()
    with open(out, "wb") as f:
        f.write(r.content)
    print(f"  ✓ {out} ({len(r.content)/1024:.0f} KB)")
    return out


# ═══════════════════════════════════════════════════════════════
# STEP 5 — Musique Suno
# ═══════════════════════════════════════════════════════════════
def generate_music(style: str, out: Path):
    print("\n[5/7] Musique Suno V4.5...")
    out.parent.mkdir(parents=True, exist_ok=True)
    headers = {"Authorization": f"Bearer {SUNO_KEY}", "Content-Type": "application/json"}
    prompt = f"{style}, cinematic, warm, nostalgic, 85 BPM, instrumental only, intimate"
    r = requests.post(
        "https://api.sunoapi.org/api/v1/generate",
        headers=headers,
        json={"prompt": prompt, "customMode": False, "instrumental": True,
              "model": "V4_5ALL", "callBackUrl": "https://example.com/cb"},
        timeout=60,
    )
    r.raise_for_status()
    task_id = r.json().get("data", {}).get("taskId")
    print(f"  taskId: {task_id}")
    for i in range(60):
        time.sleep(10)
        rec = requests.get(
            f"https://api.sunoapi.org/api/v1/generate/record-info?taskId={task_id}",
            headers=headers, timeout=30,
        ).json().get("data", {})
        status = rec.get("status")
        print(f"  [{i*10}s] {status}")
        if status == "SUCCESS":
            songs = rec.get("response", {}).get("sunoData", [])
            if songs and songs[0].get("audioUrl"):
                with open(out, "wb") as f:
                    f.write(requests.get(songs[0]["audioUrl"], timeout=300).content)
                print(f"  ✓ {out}")
                return out
        if status == "FAILED":
            raise RuntimeError("Suno failed")
    raise TimeoutError("Suno timeout")


# ═══════════════════════════════════════════════════════════════
# STEP 6 — Montage FFmpeg
# ═══════════════════════════════════════════════════════════════
def montage(clips, voice: Path, music: Path, final: Path, ratio: str):
    print("\n[6/7] Montage FFmpeg...")
    final.parent.mkdir(parents=True, exist_ok=True)

    if ratio == "9:16":
        W, H = 1080, 1920
        crop = "crop=ih*9/16:ih"
    elif ratio == "16:9":
        W, H = 1920, 1080
        crop = "crop=iw:iw*9/16"
    elif ratio == "1:1":
        W, H = 1080, 1080
        crop = "crop=ih:ih"
    elif ratio == "4:5":
        W, H = 1080, 1350
        crop = "crop=ih*4/5:ih"
    else:
        W, H = 1080, 1920
        crop = "crop=ih*9/16:ih"

    filter_complex = (
        f"[0:v]{crop},scale={W}:{H},setsar=1,fade=t=in:st=0:d=0.5[v1];"
        f"[1:v]{crop},scale={W}:{H},setsar=1[v2];"
        f"[2:v]{crop},scale={W}:{H},setsar=1,fade=t=out:st=4.3:d=0.7[v3];"
        f"[v1][v2][v3]concat=n=3:v=1[vraw];"
        f"[vraw]eq=brightness=0.02:saturation=1.08,unsharp=5:5:0.4[vout];"
        f"[3:a]adelay=1500|1500,volume=2.0[voice];"
        f"[4:a]volume=0.22,afade=t=in:st=0:d=1.5,afade=t=out:st=13.5:d=1.5[music];"
        f"[music][voice]amix=inputs=2:duration=first:dropout_transition=0[aout]"
    )
    cmd = [
        "ffmpeg", "-y",
        "-i", str(clips[0]), "-i", str(clips[1]), "-i", str(clips[2]),
        "-i", str(voice), "-i", str(music),
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "[aout]",
        "-t", "15",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        str(final),
    ]
    subprocess.run(cmd, check=True)
    print(f"  ✓ {final}")


# ═══════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True, help="Photo portrait source")
    ap.add_argument("--theme", default="une balade élégante dans le 7e arrondissement de Paris au printemps, soleil doux, terrasses, marché aux fleurs, Haussmannien")
    ap.add_argument("--voice-text", default=None, help="Texte exact voix off (sinon auto)")
    ap.add_argument("--voice-id", default=DEFAULT_VOICE)
    ap.add_argument("--music-style", default="soft french acoustic chill, gentle fingerpicked guitar, warm piano, subtle strings")
    ap.add_argument("--out", default="./portrait-journey-output")
    ap.add_argument("--ratio", default="9:16", choices=["9:16", "16:9", "1:1", "4:5"])
    args = ap.parse_args()

    photo = Path(args.image).expanduser().resolve()
    if not photo.exists():
        sys.exit(f"Image introuvable : {photo}")
    out = Path(args.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)

    gclient = genai.Client(api_key=GEMINI_KEY)

    print(f"\n╔══════════════════════════════════════════════╗")
    print(f"║  PORTRAIT JOURNEY                            ║")
    print(f"║  Photo : {photo.name:36s}║")
    print(f"║  Thème : {args.theme[:36]:36s}║")
    print(f"║  Out   : {str(out)[:36]:36s}║")
    print(f"╚══════════════════════════════════════════════╝")

    meta, img_part = analyze_and_compose(photo, args.theme, gclient)
    scene_imgs = generate_scenes(meta, img_part, gclient, out / "images", args.ratio)

    # Lancer audio en parallèle avec l'animation vidéo
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        fut_clips = ex.submit(animate_all, scene_imgs, meta, out / "clips", args.ratio)
        voice_text = args.voice_text or compose_voiceover_text(meta, args.theme, gclient)
        fut_voice = ex.submit(generate_voiceover, voice_text, out / "audio" / "voiceover.mp3", args.voice_id)
        fut_music = ex.submit(generate_music, args.music_style, out / "audio" / "music.mp3")
        clips = fut_clips.result()
        voice = fut_voice.result()
        music = fut_music.result()

    final = out / "final.mp4"
    montage(clips, voice, music, final, args.ratio)

    print(f"\n[7/7] ✅ TERMINÉ -> {final}")
    subprocess.run(["open", str(final)])


if __name__ == "__main__":
    main()
