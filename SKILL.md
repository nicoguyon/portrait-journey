---
name: portrait-journey
description: Génère automatiquement une vidéo cinématique 15s "Une journée dans la vie de..." à partir d'une seule photo portrait. Pipeline complet - Gemini Vision analyse le personnage et sa tenue, Gemini 3 Pro génère 3 scènes 4K cohérentes (même visage, même tenue), Kling 3.0 Turbo Pro anime chaque scène en 5s, ElevenLabs génère une voix off française narrant sa journée, Suno V4.5 produit une musique chill instrumentale, FFmpeg monte le tout en 9:16 (1080x1920) avec fades et color grading. Idéal Instagram Reels, TikTok Shorts, portfolio, content marketing. Triggers - 'vidéo journée', 'portrait journey', 'fais une vidéo avec cette photo', 'vidéo cinématique à partir de', 'une journée de vie', 'transforme cette photo en vidéo'.
---

# Portrait Journey

Transforme UNE photo portrait en vidéo cinématique de 15s (9:16) avec voix off FR, musique et 3 scènes animées.

## Usage rapide

```bash
python3 ~/.claude/skills/portrait-journey/generate.py \
  --image /chemin/vers/photo.jpg
```

Tout est automatique : la skill analyse la photo (visage + tenue), invente un thème cohérent, génère 3 scènes, anime, narre, musique, monte.

## Usage personnalisé

```bash
python3 ~/.claude/skills/portrait-journey/generate.py \
  --image /chemin/photo.jpg \
  --theme "balade à Tokyo au printemps, cerisiers en fleurs" \
  --voice-style "narrateur masculin posé" \
  --music-style "jazz piano doux" \
  --out ~/ma-video
```

## Arguments

| Arg | Défaut | Description |
|---|---|---|
| `--image` | **requis** | Photo portrait source (jpg/png) |
| `--theme` | auto (7e Paris printemps) | Thème de la journée |
| `--voice-text` | auto (généré par Claude) | Texte exact de la voix off |
| `--voice-id` | `XB0fDUnXU5powFXDhCwa` (Charlotte FR) | ElevenLabs voice_id |
| `--music-style` | chill acoustic | Style musical Suno |
| `--out` | `./portrait-journey-output` | Dossier de sortie |
| `--ratio` | `9:16` | Ratio final (9:16, 1:1, 4:5, 16:9) |

## Output

```
<out>/
├── images/           # 3 PNG 4K (scenes)
├── clips/            # 3 MP4 Kling (5s chacun)
├── audio/            # voiceover.mp3 + music.mp3
└── final.mp4         # film monté (9:16 1080x1920)
```

## Pipeline technique

1. **Analyse** — Gemini 2.0 Flash Vision lit la photo, extrait description visage + tenue précise
2. **Scènes** — Claude compose 3 scènes cohérentes dans le thème demandé
3. **Génération 4K** — Gemini 3 Pro Image (avec photo source comme ancre) → 3 PNG cohérents
4. **Animation** — Kling 2.5 Turbo Pro (fal.ai) × 3 en parallèle → 3 MP4 5s 9:16
5. **Voix off** — Texte narratif généré par Claude (adapté au visuel), synthèse ElevenLabs multilingual v2
6. **Musique** — Suno V4.5 instrumental, style adapté au thème
7. **Montage** — FFmpeg : crop 9:16, fades 0.5s, grading doux, voix à +2.0dB, musique à 0.22

## Coût estimé

- 3 images Gemini 3 Pro 4K : ~$0.72
- 3 clips Kling 2.5 Turbo Pro (5s) : ~$1.50
- ElevenLabs voix : inclus abonnement
- Suno V4.5 : inclus abonnement
- **Total** : ~$2.20 par vidéo

## Durée

~6-8 minutes (Kling est le bottleneck, ~3-5 min en parallèle)

## Clés API utilisées

Toutes les clés sont lues depuis des constantes au début de `generate.py`. Elles sont déjà configurées pour Nico (voir `~/CLAUDE.md`).

## Exemples d'invocation

```
"Fais une vidéo portrait journey avec /Users/nico/Desktop/selfie.jpg"
"Transforme cette photo en vidéo cinématique"
"Vidéo d'une journée avec cette image à Tokyo"
```
