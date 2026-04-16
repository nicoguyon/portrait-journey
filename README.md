# Portrait Journey

Transforme UNE photo portrait en vidéo cinématique de 15s (9:16) avec voix off FR, musique et 3 scènes animées.

![pipeline](https://img.shields.io/badge/pipeline-7_steps-blue) ![format](https://img.shields.io/badge/output-9%3A16_1080x1920-orange) ![coût](https://img.shields.io/badge/coût-~$2.20-green)

## Pipeline

```
📸 Photo portrait (1 fichier)
      ↓
🔍 Gemini Vision → analyse visage + tenue + vibe
      ↓
📝 Gemini 2.5 Flash → compose 3 scènes cohérentes dans un thème
      ↓
🎨 Gemini 3 Pro Image (x3) → génère 3 images 4K avec ancrage visuel (même visage, même tenue)
      ↓
🎬 Kling 2.5 Turbo Pro (x3 en parallèle via fal.ai) → 3 animations 5s
🎙️ ElevenLabs multilingual v2 → voix off française narrée
🎵 Suno V4.5 → musique instrumentale chill
      ↓
🎞️ FFmpeg → montage 9:16 avec fades + color grading + mixage audio
      ↓
✅ final.mp4 (15s, 1080x1920, 20-25 MB)
```

## Installation

1. Copier le dossier dans `~/.claude/skills/portrait-journey/`
2. Configurer les clés API dans `generate.py` (ou via variables d'environnement)
3. Installer les dépendances Python :

```bash
pip install google-genai boto3 requests
```

4. Installer FFmpeg :

```bash
brew install ffmpeg  # macOS
```

## Usage

### Minimal (thème par défaut = Paris printemps)

```bash
python3 generate.py --image /chemin/vers/photo.jpg
```

### Personnalisé

```bash
python3 generate.py \
  --image photo.jpg \
  --theme "balade à Tokyo au printemps, cerisiers en fleurs" \
  --voice-style "narrateur masculin posé" \
  --music-style "jazz piano doux" \
  --ratio 9:16 \
  --out ~/ma-video
```

### Via Claude Code

```
"Fais une vidéo portrait journey avec /Users/nico/Desktop/selfie.jpg"
```

## Arguments

| Arg | Défaut | Description |
|---|---|---|
| `--image` | **requis** | Photo portrait source (jpg/png) |
| `--theme` | auto (7e Paris printemps) | Thème de la journée |
| `--voice-text` | auto (généré par Gemini) | Texte exact de la voix off |
| `--voice-id` | Charlotte FR | ElevenLabs voice_id |
| `--music-style` | chill acoustic | Style musical Suno |
| `--out` | `./portrait-journey-output` | Dossier de sortie |
| `--ratio` | `9:16` | Ratio final (9:16, 1:1, 4:5, 16:9) |

## Output

```
<out>/
├── images/           # 3 PNG 4K (scenes)
├── clips/            # 3 MP4 Kling (5s chacun)
├── audio/            # voiceover.mp3 + music.mp3
└── final.mp4         # film monté
```

## Services API requis

| Service | Usage | Coût approximatif |
|---|---|---|
| **Gemini API** (Google) | Vision + 3 images 4K + compose scènes/voix | ~$0.72 |
| **fal.ai** | Kling 2.5 Turbo Pro x3 | ~$1.50 |
| **ElevenLabs** | Voix off multilingual v2 | inclus abonnement |
| **sunoapi.org** | Musique Suno V4.5 | inclus abonnement |
| **Cloudflare R2** | Hébergement images (pour Kling) | quasi nul |
| **FFmpeg** | Montage final | gratuit |

**Coût total estimé : ~$2.20 par vidéo**

## Durée

~6-8 minutes end-to-end (le bottleneck est Kling, ~3-5 min en parallèle).

## Exemples

### Input
Une seule photo d'une jeune femme en tenue décontractée.

### Output
Vidéo 15s montrant la même personne :
- Scène 1 : marche matinale dans un marché
- Scène 2 : promenade dans un parc
- Scène 3 : pause devant une vitrine

Le tout avec une voix off narrée élégante et une musique chill en fond.

## License

MIT — utilise librement, modifie, fork.

---

*Créé pour Claude Code — fait partie du toolkit Nico.*
