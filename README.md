# 12-Week Machine Learning Study Tutorial Automation (`DigitalAIAcademy`)

Automated YouTube study-tutorial pipeline covering **12 Modules (Weeks 1–12)** and **130 structured lessons** (including **8 practical ML/DL portfolio projects**). Generates instructor-style scripts, highlighted math formula cards, dark Python code-editor panels, neural voiceover (`edge-tts`), kinetic captions, high-CTR thumbnails, FFmpeg MP4 renders, auto-playlists, and scheduled uploads via GitHub Actions.

## Curriculum Overview (`curriculum/ml_course.json`)

| Module | Week | Title | Lessons |
| --- | --- | --- | ---: |
| 1 | Week 1 | Introduction to Machine Learning | 9 |
| 2 | Week 2 | Python for Machine Learning | 9 |
| 3 | Week 3 | Mathematics and Statistics for ML | 11 |
| 4 | Week 4 | Data Preprocessing and Feature Engineering | 11 |
| 5 | Week 5 | Supervised Learning - Regression | 13 |
| 6 | Week 6 | Supervised Learning - Classification | 16 |
| 7 | Week 7 | Unsupervised Learning | 10 |
| 8 | Week 8 | Model Optimization and Evaluation | 12 |
| 9 | Week 9 | Introduction to Deep Learning | 10 |
| 10 | Week 10 | Advanced Deep Learning | 11 |
| 11 | Week 11 | Advanced ML Applications | 10 |
| 12 | Week 12 | Practical Projects | 8 |
| **Total** | | | **130** |

## Quick Start

```powershell
# Show progress across all 12 modules
python cli.py status

# List all lessons in Module 5 (Regression)
python cli.py list --module 5

# Build Lesson #01 locally (no upload)
python cli.py build --lesson 1 --format long
python cli.py build --lesson 1 --format short

# Build & publish the next pending lesson publicly (auto-adds to course playlist)
python cli.py run --format long --privacy public
python cli.py run --format short --privacy public

# Batch-build an entire module
python cli.py batch --module 1 --count 9 --format short
```

## Cloud Automation (GitHub Actions)

Runs even when your PC is turned off via `.github/workflows/ml_course_youtube.yml`:
- **Daily 60s revision Short:** `14:00 UTC` (`7:30 PM IST`)
- **Alternate-day full tutorial Long:** `15:00 UTC` (`8:30 PM IST`)
- Automatically tracks progress in `curriculum/course_state.json` and checks recent YouTube titles to prevent duplicate uploads.

Add these **4 Repository Secrets** on GitHub (**Settings → Secrets and variables → Actions**):
- `YOUTUBE_CLIENT_SECRETS_JSON` — contents of `credentials/client_secrets.json`
- `YOUTUBE_TOKEN_JSON` — contents of `credentials/token.json`
- `GEMINI_API_KEY` — from `.env`
- `PEXELS_API_KEY` — from `.env`
