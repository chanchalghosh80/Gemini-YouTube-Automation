"""12-Week Machine Learning Study Tutorial Course manager & script generator."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import IST, ROOT_DIR, now_ist, slugify
from .script_generator import _generate_with_gemini, _generate_with_ollama

CURRICULUM_DIR = ROOT_DIR / "curriculum"
COURSE_PATH = CURRICULUM_DIR / "ml_course.json"
STATE_PATH = CURRICULUM_DIR / "course_state.json"

LONG_PLAYLIST_TITLE = "Machine Learning Full Course (12 Weeks) | DigitalAIAcademy"
SHORT_PLAYLIST_TITLE = "ML in 60 Seconds — 12-Week Revision Shorts | DigitalAIAcademy"
MIN_LONG_WORDS = 1650  # ~10.6+ min at ~155 wpm with edge-tts +6% rate


def load_course() -> dict[str, Any]:
    """Load the 12-module, 130-lesson ML course curriculum."""
    return json.loads(COURSE_PATH.read_text(encoding="utf-8"))


def load_state() -> dict[str, Any]:
    """Load published/built course progress state."""
    if not STATE_PATH.exists():
        return {"playlists": {}, "long": {}, "short": {}}
    data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    data.setdefault("playlists", {})
    data.setdefault("long", {})
    data.setdefault("short", {})
    return data


def save_state(state: dict[str, Any]) -> None:
    """Persist course progress state cleanly."""
    CURRICULUM_DIR.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def get_lesson(lesson_number: int) -> dict[str, Any]:
    """Return a single lesson dict by 1-indexed lesson_number."""
    course = load_course()
    for lesson in course["lessons"]:
        if int(lesson["lesson_number"]) == int(lesson_number):
            return lesson
    raise ValueError(f"Lesson #{lesson_number} not found (valid range: 1-{course['total_lessons']}).")


def _extract_uploaded_lesson_numbers(remote_titles: list[str] | None, video_format: str) -> set[int]:
    """Parse already-uploaded lesson numbers from YouTube titles so cloud runners never duplicate."""
    found: set[int] = set()
    if not remote_titles:
        return found
    pattern = r"ML\s+Course\s+#(\d+)" if video_format == "long" else r"ML\s+in\s+60s\s+#(\d+)"
    for title in remote_titles:
        m = re.search(pattern, title, flags=re.IGNORECASE)
        if m:
            found.add(int(m.group(1)))
    return found


def get_next_lesson(
    video_format: str = "long",
    module_number: int | None = None,
    remote_titles: list[str] | None = None,
) -> dict[str, Any] | None:
    """Find the next unpublished lesson in order (checking both local state and YouTube titles)."""
    fmt = video_format.lower()
    course = load_course()
    state = load_state()
    done_local = {
        int(k)
        for k, v in state.get(fmt, {}).items()
        if isinstance(v, dict) and v.get("status") == "published"
    }
    done_remote = _extract_uploaded_lesson_numbers(remote_titles, fmt)
    done = done_local | done_remote

    for lesson in course["lessons"]:
        if module_number is not None and int(lesson["module_number"]) != int(module_number):
            continue
        if int(lesson["lesson_number"]) not in done:
            return lesson
    return None


def mark_lesson_published(
    lesson_number: int,
    video_format: str,
    video_id: str,
    url: str,
    title: str,
    playlist_id: str | None = None,
) -> None:
    """Record a lesson as published on YouTube."""
    fmt = video_format.lower()
    state = load_state()
    if playlist_id:
        state["playlists"][fmt] = playlist_id
    state[fmt][str(lesson_number)] = {
        "status": "published",
        "video_id": video_id,
        "url": url,
        "title": title,
        "published_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "published_at_ist": now_ist().strftime("%Y-%m-%d %H:%M:%S IST"),
    }
    save_state(state)


def mark_lesson_built(lesson_number: int, video_format: str, output_dir: str) -> None:
    """Record a lesson as built locally (without overwriting a published record)."""
    fmt = video_format.lower()
    state = load_state()
    existing = state[fmt].get(str(lesson_number), {})
    if existing.get("status") == "published":
        return
    state[fmt][str(lesson_number)] = {
        "status": "built",
        "output_dir": output_dir,
        "built_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "built_at_ist": now_ist().strftime("%Y-%m-%d %H:%M:%S IST"),
    }
    save_state(state)


def course_progress_summary(module_filter: int | None = None) -> dict[str, Any]:
    """Summarize progress across all 12 modules for both Long tutorials and Short flashcards."""
    course = load_course()
    state = load_state()
    long_pub = {int(k) for k, v in state["long"].items() if v.get("status") == "published"}
    short_pub = {int(k) for k, v in state["short"].items() if v.get("status") == "published"}

    rows: list[dict[str, Any]] = []
    for mod in course["modules"]:
        mnum = int(mod["module_number"])
        if module_filter is not None and mnum != int(module_filter):
            continue
        mod_lessons = [l for l in course["lessons"] if int(l["module_number"]) == mnum]
        l_done = sum(1 for l in mod_lessons if int(l["lesson_number"]) in long_pub)
        s_done = sum(1 for l in mod_lessons if int(l["lesson_number"]) in short_pub)
        rows.append({
            "module_number": mnum,
            "week": mod["week"],
            "title": mod["title"],
            "total": len(mod_lessons),
            "long_done": l_done,
            "short_done": s_done,
        })

    return {
        "course_title": course["course_title"],
        "total_lessons": course["total_lessons"],
        "long_published": len(long_pub),
        "short_published": len(short_pub),
        "modules": rows,
        "next_long": get_next_lesson("long", module_filter),
        "next_short": get_next_lesson("short", module_filter),
    }


def _build_tutorial_prompt(
    lesson: dict[str, Any],
    next_lesson: dict[str, Any] | None,
    video_format: str,
    scene_count: int,
    channel_name: str,
) -> str:
    objs = "; ".join(lesson.get("learning_objectives", []))
    is_project = lesson.get("kind") == "project"
    tech_line = f"ML Techniques: {lesson['ml_techniques']}\n" if lesson.get("ml_techniques") else ""
    section_line = f"Sub-section: {lesson['section']}\n" if lesson.get("section") and not is_project else ""
    code_guide = (
        "Include 2 to 3 scenes with a crisp, real 6-14 line Python snippet in \"code_snippet\" (using numpy/pandas/sklearn/pytorch/tensorflow as appropriate) and explain key lines in narration."
        if lesson.get("has_code")
        else "If a short Python code example helps illustrate the idea, include a crisp 5-10 line \"code_snippet\"; otherwise leave it empty."
    )
    math_guide = (
        "Include a clean Unicode formula in \"key_formula\" AND a step-by-step plain-text mathematical derivation in \"derivation_steps\" (4-6 ordered steps, NO LaTeX backslashes, NO raw < or >) plus \"derivation_title\"."
        if lesson.get("has_math")
        else "If a mathematical derivation or formula applies to this topic, include \"key_formula\" and \"derivation_steps\" (plain text/Unicode, no LaTeX, no < or >); otherwise leave them empty."
    )
    diagram_guide = (
        "Include a structured \"diagram\" object on 2 to 4 conceptual scenes (especially intuition, architecture, comparison, or pipeline scenes). "
        "Valid \"kind\" values: \"flow\", \"layers\", \"hierarchy\", \"comparison\", \"cycle\". "
        "Format: {\"kind\": \"flow\", \"title\": \"Short Title\", \"nodes\": [\"Step 1\", \"Step 2\", \"Step 3\", \"Step 4\"], \"notes\": [\"optional note 1\", \"optional note 2\"]} (max 5 short nodes)."
    )
    next_teaser = (
        f"Next lesson: {next_lesson['topic']} (Module {next_lesson['module_number']}, {next_lesson['week']})."
        if next_lesson
        else "This is the final capstone lesson of the 12-week Machine Learning course!"
    )

    if video_format == "short":
        length_guide = (
            "45 to 55 seconds total spoken narration (~115-140 words across all scenes). "
            "Make it a punchy 60-second revision flashcard for students."
        )
        structure_guide = (
            "Scene 1: Sharp curiosity/mistake hook in the VERY FIRST sentence (NEVER start with 'Welcome to' — hook viewers in 2 seconds!), "
            "Scene 2: Clear simple definition, Scene 3: Core rule/formula/code, "
            "Scene 4: Concrete real-world example, Scene 5: 1-line takeaway + specific next-lesson subscribe hook (tell viewers WHY to subscribe for the next part of the 12-week series)."
        )
    else:
        length_guide = (
            f"STRICTLY OVER 10 MINUTES — target 11.5 to 13 minutes total spoken narration "
            f"(1,800 to 2,050 words total across exactly {scene_count} scenes, ~150-175 words of rich natural teaching narration per scene). "
            "Do NOT summarize briefly: teach step-by-step with intuition, worked examples, walkthroughs, and edge cases like a university ML lecture."
        )
        if is_project:
            structure_guide = (
                "12 scenes: (1) Strong outcome hook & project roadmap, (2) Problem framing & success metrics, "
                "(3) System architecture diagram, (4) Dataset exploration & data quality checks, "
                "(5) Preprocessing & feature engineering code, (6) Model choice & mathematical objective/derivation (if applicable), "
                "(7) Core training Python walkthrough, (8) Hyperparameter tuning & validation strategy, "
                "(9) Evaluation metrics & worked result interpretation, (10) Error analysis & failure modes, "
                "(11) Deployment & production checklist, (12) Full recap, practice task & next-project subscribe CTA."
            )
        else:
            structure_guide = (
                "12 scenes: (1) Strong curiosity/why-it-matters hook & learning goals, (2) Clear formal definition & terminology, "
                "(3) Real-life analogy & mental model (with diagram), (4) How it fits into the ML pipeline (with diagram), "
                "(5) Core mathematical formulation (if applicable), (6) Step-by-step mathematical derivation (if applicable), "
                "(7) Worked numerical or concrete trace example, (8) Python implementation walkthrough (if applicable), "
                "(9) Real-world industry use cases & tradeoffs, (10) Common mistakes & debugging tips, "
                "(11) Exam & ML interview Q&A, (12) Structured recap, practice exercise & next-lesson subscribe CTA."
            )

    return f"""You are a clear, expert Machine Learning educator teaching on the YouTube channel "{channel_name}".
Write an accurate, thorough, beginner-friendly study tutorial script in English.

Course: Machine Learning Full Course (12 Weeks, 130 Lessons)
Lesson #{lesson['lesson_number']}: {lesson['topic']}
Module {lesson['module_number']} ({lesson['week']}): {lesson['module_title']}
Type: {"Hands-on Practical Project" if is_project else "Concept Tutorial"}
{section_line}{tech_line}Key Learning Objectives: {objs}
{next_teaser}

Format: {video_format.upper()} ({length_guide})
Structure: {structure_guide}
Code Guidance: {code_guide}
Math Guidance: {math_guide}
Diagram Guidance: {diagram_guide}

Return ONLY valid JSON with this exact schema:
{{
  "title": "Short clear SEO title for the topic (do NOT add episode prefix; system adds it; no < or >)",
  "description": "Structured YouTube description summarizing what students learn in this lesson (do NOT use < or > characters)",
  "tags": ["10-12 relevant ML/AI tutorial tags (no < or >)"],
  "thumbnail_badge": "2 words max e.g. WEEK {lesson['module_number']} ML",
  "thumbnail_text": "2-4 words punchy curiosity/contrast headline (e.g. AI vs ML ≠ DL, STOP DOING THIS)",
  "cta": "Short subscribe hook naming the next lesson",
  "quiz_question": "One short, fun beginner quiz or comment prompt about this exact lesson to spark comments",
  "scenes": [
    {{
      "scene_number": 1,
      "role": "hook|definition|intuition|diagram|math|derivation|code|example|mistakes|interview|recap|cta",
      "chapter": "Short chapter title",
      "headline": "On-screen headline (3-7 words)",
      "bullets": ["Concise study note 1", "Concise study note 2", "Concise study note 3"],
      "key_formula": "Optional clean plain-text equation or empty string",
      "derivation_title": "Optional short title for derivation board or empty string",
      "derivation_steps": ["Optional step 1 = ...", "Optional step 2 = ..."],
      "code_snippet": "Optional 6-14 line Python snippet using \\n newlines or empty string",
      "diagram": {{"kind": "flow", "title": "Short Diagram Title", "nodes": ["Node 1", "Node 2", "Node 3"]}},
      "narration": "Natural spoken teacher voiceover (150-175 words per scene for LONG, no markdown, no stage directions, spell out symbols smoothly)",
      "visual_query": "2-4 word tech education phrase"
    }}
  ]
}}
"""


def _offline_tutorial_template(
    lesson: dict[str, Any],
    next_lesson: dict[str, Any] | None,
    video_format: str,
    channel_name: str,
) -> dict[str, Any]:
    """Structured offline study-tutorial script tailored to the exact ML lesson."""
    topic = lesson["topic"]
    mod_num = lesson["module_number"]
    week = lesson["week"]
    mod_title = lesson["module_title"]
    objs = lesson.get("learning_objectives") or [f"Understand {topic}", f"Apply {topic} in real ML projects"]
    tech = lesson.get("ml_techniques") or ""
    next_text = (
        f"Next up is Lesson {next_lesson['lesson_number']}: {next_lesson['topic']}."
        if next_lesson
        else "Congratulations on completing all 12 weeks of the Machine Learning course!"
    )

    sample_code = ""
    if lesson.get("has_code"):
        sample_code = (
            f"# {topic} starter template\n"
            "from sklearn.model_selection import train_test_split\n"
            "from sklearn.preprocessing import StandardScaler\n\n"
            "X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2)\n"
            "# Fit scaler & model strictly on training data"
        )

    if video_format == "short":
        scenes = [
            {
                "scene_number": 1,
                "role": "hook",
                "chapter": "Quick Hook",
                "headline": topic.upper()[:42],
                "bullets": [f"Module {mod_num} • {week}", objs[0]],
                "key_formula": "",
                "code_snippet": "",
                "narration": f"Most beginners skip {topic} — and then get stuck in interviews. Here is the 60-second breakdown from {week}.",
                "visual_query": "machine learning concept dark",
            },
            {
                "scene_number": 2,
                "role": "definition",
                "chapter": "Core Concept",
                "headline": "WHAT IT IS",
                "bullets": objs[:3],
                "key_formula": "",
                "code_snippet": "",
                "narration": f"{topic} is a core topic inside {mod_title}. The key idea is: {objs[0]}.",
                "visual_query": "data science study abstract",
            },
            {
                "scene_number": 3,
                "role": "intuition",
                "chapter": "Key Rule",
                "headline": "REMEMBER THIS RULE",
                "bullets": [objs[1] if len(objs) > 1 else "Focus on clean data and clear metrics", tech or "Practice on a small dataset"],
                "key_formula": "",
                "code_snippet": sample_code if lesson.get("has_code") else "",
                "narration": f"Here is the rule to remember for exams and interviews: {objs[1] if len(objs) > 1 else objs[0]}.",
                "visual_query": "python code dark screen",
            },
            {
                "scene_number": 4,
                "role": "example",
                "chapter": "Real World",
                "headline": "WHERE IT IS USED",
                "bullets": [objs[-1], "Always validate on unseen test data"],
                "key_formula": "",
                "code_snippet": "",
                "narration": f"In real ML workflows, engineers apply {topic} to build reliable systems. Key takeaway: {objs[-1]}.",
                "visual_query": "artificial intelligence analytics",
            },
            {
                "scene_number": 5,
                "role": "cta",
                "chapter": "Next Lesson",
                "headline": "SAVE & CONTINUE",
                "bullets": [f"Subscribe to {channel_name}", "Full 12-week playlist on channel"],
                "key_formula": "",
                "code_snippet": "",
                "narration": f"Follow {channel_name} for all 12 weeks of Machine Learning in 60 seconds a day. {next_text}",
                "visual_query": "futuristic education neon",
            },
        ]
    else:
        derivation_steps = (
            [
                "Start: define objective L(theta) over n samples",
                "Predict: y_hat_i = f(x_i; theta)",
                "Residual error: e_i = y_hat_i - y_i",
                "Loss: L(theta) = (1/n) * sum(loss(e_i))",
                "Update: theta_new = theta - alpha * dL/dtheta",
            ]
            if lesson.get("has_math")
            else []
        )
        scenes = [
            {
                "scene_number": 1,
                "role": "hook",
                "chapter": "Lesson Overview",
                "headline": topic.upper()[:46],
                "bullets": [f"Lesson #{lesson['lesson_number']} • Module {mod_num} ({week})", mod_title, f"Technique: {tech}" if tech else "Deep-dive 10+ minute tutorial"],
                "key_formula": "",
                "code_snippet": "",
                "diagram": {"kind": "flow", "title": "Lesson Roadmap", "nodes": ["Intuition", "Diagram & Math", "Python Code", "Practice & Q&A"]},
                "narration": (
                    f"Most learners memorize definitions for {topic} and still freeze when asked to explain how it actually works on a real dataset. "
                    f"In Lesson {lesson['lesson_number']} of our 12-week Machine Learning course inside {mod_title}, we are going to fix that completely. "
                    f"Over the next twelve minutes, we will start with clear beginner intuition, walk through a visual architecture diagram, unpack the core mechanics "
                    f"and mathematical formulation step by step, review a clean Python workflow pattern, analyze real-world industry use cases and failure modes, "
                    f"and finish with exam and interview questions you can practice right away. By the end of this lecture, you will not just recognize {topic} — "
                    f"you will be able to explain it, evaluate it honestly, and apply it confidently in your own machine learning projects."
                ),
                "visual_query": "machine learning study neon",
            },
            {
                "scene_number": 2,
                "role": "definition",
                "chapter": "Core Definition",
                "headline": "WHAT IT IS & WHY IT MATTERS",
                "bullets": objs[:3],
                "key_formula": "",
                "code_snippet": "",
                "narration": (
                    f"Let us begin with a crisp, accurate definition of {topic}. Inside {week} — {mod_title} — this concept exists to solve a specific engineering problem "
                    f"rather than being abstract theory. Your primary learning objectives for this lesson are: {'; '.join(objs[:3])}. "
                    f"Notice how each objective builds on the previous one. First you build a mental definition so you know what inputs go in and what outputs come out. "
                    f"Second you connect the idea to the mathematical or algorithmic rules that govern its behavior. Third you learn when to choose this method over simpler "
                    f"alternatives and how to verify whether it is actually improving generalization on unseen data. Keep those three goals in mind as we move through each section, "
                    f"and pause to write down a one-sentence summary in your own words once we reach the recap."
                ),
                "visual_query": "data science education",
            },
            {
                "scene_number": 3,
                "role": "intuition",
                "chapter": "Visual Intuition",
                "headline": "MENTAL MODEL & ANALOGY",
                "bullets": [objs[0], "Map input signals to structured decisions", "Start with the simplest baseline first"],
                "key_formula": "",
                "code_snippet": "",
                "diagram": {"kind": "hierarchy" if "ai" in topic.lower() else "layers", "title": "Concept Structure", "nodes": ["Data & Context", topic[:22], "Model Signal", "Decision Output"]},
                "narration": (
                    f"Before touching any equations or Python libraries, let us build an intuitive mental model for {topic}. "
                    f"Remember the first objective: {objs[0]}. Imagine explaining this idea to a smart friend who has never trained a machine learning model. "
                    f"You would focus on what problem is being solved, what patterns are hidden in the raw observations, and what feedback tells the system whether it got better or worse. "
                    f"Look at the structure diagram on the right. Every machine learning component sits inside a clean layered hierarchy: raw data and domain context feed into "
                    f"the core concept, which produces a structured signal that supports a real decision. Whenever you feel overwhelmed by notation later in this course, "
                    f"zoom right back out to this diagram and ask which layer you are actually modifying."
                ),
                "visual_query": "neural network intuition",
            },
            {
                "scene_number": 4,
                "role": "diagram",
                "chapter": "ML Pipeline View",
                "headline": "HOW IT FITS IN ML WORKFLOWS",
                "bullets": ["Clean inputs prevent silent errors", "Validation separates luck from skill", "Monitor behavior after deployment"],
                "key_formula": "",
                "code_snippet": "",
                "diagram": {"kind": "flow", "title": "End-to-End Pipeline", "nodes": ["Raw Data", "Preprocess", topic[:20], "Evaluate", "Deploy"]},
                "narration": (
                    f"Understanding where {topic} lives inside a complete end-to-end machine learning pipeline prevents one of the biggest beginner mistakes: treating each topic "
                    f"as an isolated textbook chapter. On the right, follow the five stages from top to bottom. Stage one is raw data collection, where sampling bias and missing values enter. "
                    f"Stage two is preprocessing and feature preparation, performed strictly using statistics learned from the training split. Stage three is where {topic} does its core work "
                    f"alongside your modeling decisions. Stage four is honest evaluation on held-out validation or test sets using metrics aligned with the real cost of errors. "
                    f"Stage five is deployment and ongoing monitoring, because real-world data shifts over time. Seeing the entire flow together shows why even a strong model fails "
                    f"when the upstream or downstream stages are sloppy."
                ),
                "visual_query": "machine learning pipeline diagram",
            },
            {
                "scene_number": 5,
                "role": "math",
                "chapter": "Core Formulation",
                "headline": "CORE MECHANICS & ASSUMPTIONS",
                "bullets": objs[:3],
                "key_formula": "Prediction = Model(Features, Learned Parameters)" if lesson.get("has_math") else "",
                "code_snippet": "",
                "narration": (
                    f"Now let us carefully inspect the core mechanics behind {topic}. Every reliable machine learning method rests on explicit assumptions about your data, "
                    f"your features, and how errors should be penalized. Consider our next objective: {objs[1] if len(objs) > 1 else objs[0]}. "
                    f"Notice what changes when those assumptions break in practice. If input features carry noise, missing entries, or mismatched scales, or if the data distribution "
                    f"violates what the method expects, your training score can look deceptively healthy while test performance quietly collapses. "
                    f"That is why disciplined engineers always write down three checks before trusting a result: what is the model optimizing, what constraints keep it from memorizing noise, "
                    f"and how sensitive is the output to small changes in the training sample? Asking those three questions turns guesswork into repeatable science."
                ),
                "visual_query": "mathematics equations dark",
            },
            {
                "scene_number": 6,
                "role": "derivation",
                "chapter": "Step-by-Step Derivation",
                "headline": "MATHEMATICAL DERIVATION",
                "bullets": ["Track each variable dimension", "Separate objective from optimization", "Check boundary & limit behavior"],
                "key_formula": "theta_new = theta - alpha * dL/dtheta" if lesson.get("has_math") else "",
                "derivation_title": "Core Update Derivation" if lesson.get("has_math") else "",
                "derivation_steps": derivation_steps,
                "code_snippet": "",
                "narration": (
                    f"Let us walk slowly through the mathematical reasoning step by step so nothing feels like magic. "
                    + (
                        "Follow the derivation board on the right from step one to step five. First, we define an explicit objective function L of theta over all n training examples, "
                        "because a computer can only improve what we express numerically. Second, the model produces a prediction y hat for each input vector x given the current parameters theta. "
                        "Third, we measure the residual error between the prediction and the ground truth label y. Fourth, we aggregate those residuals across the dataset into a single scalar loss "
                        "that rewards accurate predictions and penalizes large mistakes. Fifth, we move the parameters in the opposite direction of the gradient scaled by a learning rate alpha. "
                        "Check the sanity limits: when the gradient is zero we have reached a stationary point, and when alpha is too large the updates overshoot instead of converging smoothly."
                        if lesson.get("has_math")
                        else f"Even when {topic} does not rely on heavy calculus, thinking quantitatively keeps your intuition sharp. Define the problem clearly, measure inputs and outputs "
                        f"with well-chosen units, compare candidate approaches against a naive baseline, and verify whether gains are statistically meaningful rather than random variation. "
                        f"Breaking every claim down into testable logical steps is the exact habit that separates rigorous machine learning practitioners from people who just copy notebook snippets."
                    )
                ),
                "visual_query": "calculus math derivation board",
            },
            {
                "scene_number": 7,
                "role": "example",
                "chapter": "Worked Walkthrough",
                "headline": "CONCRETE STEP-BY-STEP TRACE",
                "bullets": ["Trace one sample end to end", "Inspect intermediate outputs", "Verify score against naive baseline"],
                "key_formula": "",
                "code_snippet": "",
                "diagram": {"kind": "comparison", "title": "Naive vs Structured", "nodes": ["Naive Approach", "ML Approach"], "notes": ["Guesses without data-driven validation or clear metrics", "Splits train/test, tunes systematically, tracks error"]},
                "narration": (
                    f"To make {topic} genuinely stick, let us trace a concrete example from start to finish and compare a naive approach against a structured workflow. "
                    f"Suppose you receive a messy dataset representing a realistic user decision. A naive approach jumps directly to fitting a complex algorithm on the entire table "
                    f"and celebrates the first high accuracy number printed on screen. By contrast, a disciplined workflow first creates a simple baseline so you know what minimum score "
                    f"is required to beat common sense. Next, you inspect a few individual rows carefully, verify there are no duplicate records or leaked future columns, "
                    f"and apply {topic} step by step. Inspecting intermediate outputs catches subtle bugs — like wrong label encodings or misaligned indices — long before you waste hours "
                    f"tuning hyperparameters. Always trace at least one real example by hand when learning any new algorithm."
                ),
                "visual_query": "step by step analysis board",
            },
            {
                "scene_number": 8,
                "role": "code",
                "chapter": "Python Walkthrough",
                "headline": "HANDS-ON PYTHON PATTERN",
                "bullets": ["Split train/test before preprocessing", "Keep code inside reusable pipelines", "Log metrics for fair comparison"],
                "key_formula": "",
                "code_snippet": sample_code or (
                    f"# {topic} — clean evaluation skeleton\n"
                    "from sklearn.model_selection import train_test_split\n\n"
                    "X_train, X_test, y_train, y_test = train_test_split(\n"
                    "    X, y, test_size=0.2, random_state=42\n"
                    ")\n"
                    "# Fit steps strictly on X_train, evaluate on X_test"
                ),
                "narration": (
                    f"Now look at the Python code panel on the right. Good machine learning code is deliberately boring, reproducible, and leak-free. "
                    f"First, we import train test split and lock down a fixed random seed so every experiment produces comparable splits across runs. "
                    f"Second, we separate the training set from the held-out test set before calculating averages, scalers, encodings, or feature selections. "
                    f"Why does that order matter so much? Because if any transformation peeks at the test set, your evaluation score becomes artificially optimistic and stops predicting "
                    f"real-world performance. Third, whenever possible, wrap your preprocessing and model inside a reusable pipeline object so the exact same sequence executes during "
                    f"training, cross-validation, and production inference. Pause this video after the walkthrough and rewrite the snippet on a small dataset of your own."
                ),
                "visual_query": "python programming laptop",
            },
            {
                "scene_number": 9,
                "role": "example",
                "chapter": "Real Applications",
                "headline": "INDUSTRY USE CASES & TRADEOFFS",
                "bullets": [objs[-1], "Balance accuracy, latency & interpretability", "Tie metrics to real user decisions"],
                "key_formula": "",
                "code_snippet": "",
                "narration": (
                    f"In industry, {topic} is never judged purely on a benchmark leaderboard. Remember our takeaway: {objs[-1]}. "
                    f"Production engineering teams constantly balance three competing priorities: predictive accuracy, inference latency and compute cost, and interpretability "
                    f"for stakeholders or regulators. A slightly simpler model that runs in five milliseconds, stays stable under noisy inputs, and can be audited by humans often beats "
                    f"a fragile model that scores half a percent higher on a static offline split. Across healthcare, finance, search, recommendation systems, and robotics, "
                    f"the strongest practitioners start by asking what happens when the model is wrong, how often the system needs retraining, and what fallback behavior keeps users safe "
                    f"whenever confidence drops."
                ),
                "visual_query": "technology analytics dashboard",
            },
            {
                "scene_number": 10,
                "role": "mistakes",
                "chapter": "Common Pitfalls",
                "headline": "DEBUGGING & MISTAKES TO AVOID",
                "bullets": ["Skipping simple baseline benchmarks", "Allowing data leakage across splits", "Ignoring slice errors & edge cases"],
                "key_formula": "",
                "code_snippet": "",
                "diagram": {"kind": "cycle", "title": "Debug Loop", "nodes": ["Baseline", "Inspect Errors", "Fix Data", "Re-validate"]},
                "narration": (
                    f"Let us review the most common mistakes students and junior engineers make when working with {topic}. "
                    f"Mistake one is skipping a simple baseline: without a reference point, you cannot tell whether a complex model actually earned its extra cost. "
                    f"Mistake two is subtle data leakage across train and test splits, such as fitting transformations globally or letting duplicate records sit in both sets. "
                    f"Mistake three is reading only a single headline metric while ignoring subgroup failures, extreme outliers, and class imbalance. "
                    f"Use the four-step debug loop on the right whenever scores surprise you: establish a baseline, inspect your worst individual errors, fix the underlying data or feature "
                    f"representation issue, and re-validate cleanly on untouched data."
                ),
                "visual_query": "coding review checklist",
            },
            {
                "scene_number": 11,
                "role": "interview",
                "chapter": "Exam & Interview Q&A",
                "headline": "KEY INTERVIEW QUESTIONS",
                "bullets": [f"Explain {topic} in 30 seconds", "When does it fail or underperform?", "How do you validate improvements honestly?"],
                "key_formula": "",
                "code_snippet": "",
                "narration": (
                    f"Before we wrap up, let us prepare you for the exact exam and interview questions interviewers ask around {topic}. "
                    f"Question one: can you explain {topic} in thirty seconds to a non-technical stakeholder without jargon? Practice tying your definition directly to inputs, decisions, and outcomes. "
                    f"Question two: under what conditions does this approach struggle or fail? Strong answers mention assumptions, data volume limits, noise sensitivity, and tradeoffs compared to alternatives. "
                    f"Question three: how would you design a fair experiment to prove an improvement is real? Always mention clean train validation test separation, a baseline comparison, "
                    f"task-appropriate evaluation metrics, and error inspection across edge cases. Rehearsing these three questions aloud locks the concept into long-term memory."
                ),
                "visual_query": "technical interview preparation",
            },
            {
                "scene_number": 12,
                "role": "recap",
                "chapter": "Recap & Next Lesson",
                "headline": "SUMMARY & PRACTICE TASK",
                "bullets": objs[:2] + [next_text],
                "key_formula": "",
                "code_snippet": "",
                "narration": (
                    f"Awesome work finishing Lesson {lesson['lesson_number']} on {topic} inside {mod_title}. "
                    f"Let us lock in the core takeaways: first, {objs[0]}; second, {objs[1] if len(objs) > 1 else objs[-1]}; and third, always evaluate honestly with clean splits, "
                    f"clear diagrams, and a simple baseline before adding complexity. For your quick practice assignment today, write down a real-world problem where {topic} applies, "
                    f"sketch the input-to-output diagram on paper, and drop your one-sentence explanation in the comments below so we can review it together. "
                    f"Subscribe to {channel_name} and save the 12-week playlist so you stay on track through all 130 lessons. {next_text}"
                ),
                "visual_query": "futuristic ai education",
            },
        ]

    return {
        "title": topic,
        "description": f"Complete beginner-friendly tutorial on {topic} ({mod_title}, {week}).",
        "tags": ["Machine Learning", "ML Course", "AI Tutorial", "Data Science", mod_title, week],
        "thumbnail_badge": f"WEEK {mod_num} ML",
        "thumbnail_text": " ".join(topic.split()[:4]).upper(),
        "cta": f"Subscribe to {channel_name} to follow all 12 weeks of Machine Learning!",
        "quiz_question": f"Quick check: how would you explain {topic} in one sentence? Drop your answer below!",
        "scenes": scenes,
    }


def _count_narration_words(scenes: list[dict[str, Any]]) -> int:
    return sum(len(str(s.get("narration") or "").split()) for s in scenes)


def _ensure_long_script_depth(
    data: dict[str, Any],
    lesson: dict[str, Any],
    next_lesson: dict[str, Any] | None,
    channel_name: str,
    used_backend: str,
) -> dict[str, Any]:
    """Ensure long-form scripts always contain >= MIN_LONG_WORDS (>10 min spoken)."""
    scenes = list(data.get("scenes") or [])
    if _count_narration_words(scenes) >= MIN_LONG_WORDS:
        return data

    # One targeted expansion pass via Gemini when available
    if used_backend == "gemini":
        current_words = _count_narration_words(scenes)
        expand_prompt = (
            f"The following ML tutorial JSON script for Lesson #{lesson['lesson_number']} ({lesson['topic']}) "
            f"is only {current_words} spoken words, which is UNDER 10 minutes.\n"
            f"Expand the narration inside EVERY scene so total spoken narration reaches 1,850 to 2,100 words (~12 minutes) "
            f"by adding richer beginner intuition, worked numerical/conceptual walkthroughs, clear code/math/derivation explanations, "
            f"and real-world caveats. Keep all diagrams, code_snippet, derivation_steps, and key_formula fields (add them where applicable). "
            f"Do NOT use < or > characters or LaTeX backslashes in metadata or formulas. Return ONLY the full valid JSON object.\n\n"
            f"{json.dumps(data, ensure_ascii=False)}"
        )
        expanded = _generate_with_gemini(expand_prompt)
        if expanded and expanded.get("scenes") and _count_narration_words(expanded["scenes"]) > current_words:
            data = expanded
            scenes = list(data.get("scenes") or [])
            if _count_narration_words(scenes) >= MIN_LONG_WORDS:
                return data

    # Deterministic fallback deep-dive bonus scenes so duration strictly exceeds 10 minutes
    topic = lesson["topic"]
    mod_title = lesson["module_title"]
    objs = lesson.get("learning_objectives") or [f"Understand {topic}"]
    bonus_pool = [
        {
            "role": "diagram",
            "chapter": "System Comparison",
            "headline": "CHOOSING THE RIGHT APPROACH",
            "bullets": ["Compare complexity vs accuracy", "Prefer interpretability when tied", "Benchmark before scaling compute"],
            "key_formula": "",
            "code_snippet": "",
            "diagram": {"kind": "comparison", "title": "Decision Tradeoffs", "nodes": ["Simple Baseline", topic[:20]], "notes": ["Fast, explainable, fewer tuning knobs, great sanity check", "Higher expressive power when data volume and clean labels justify it"]},
            "narration": (
                f"When deciding whether to use {topic} on a real problem inside {mod_title}, compare it honestly against a simple baseline. "
                f"Simple models train quickly, require fewer assumptions to tune, reveal data bugs immediately, and are easy to explain to stakeholders. "
                f"More expressive techniques earn their extra engineering complexity only when your dataset size, label quality, and validation metrics consistently show meaningful gains "
                f"that survive cross-validation and edge-case testing. Always keep both results side by side in your experiment log so every modeling decision stays grounded in evidence "
                f"rather than intuition alone."
            ),
            "visual_query": "data science comparison chart",
        },
        {
            "role": "derivation" if lesson.get("has_math") else "example",
            "chapter": "Deep Worked Walkthrough",
            "headline": "STEP-BY-STEP CHECKLIST",
            "bullets": [objs[0], "Document assumptions & units", "Stress-test on noisy edge inputs"],
            "key_formula": "Generalization Gap = Test Error - Train Error" if lesson.get("has_math") else "",
            "derivation_title": "Diagnostic Check" if lesson.get("has_math") else "",
            "derivation_steps": (
                [
                    "Measure E_train on training split",
                    "Measure E_val on unseen validation split",
                    "High E_train -> underfitting (high bias)",
                    "Large E_val - E_train -> overfitting (high variance)",
                    "Tune capacity or data until gap narrows",
                ]
                if lesson.get("has_math")
                else []
            ),
            "code_snippet": "",
            "narration": (
                f"Let us run through a practical diagnostic check you can reuse every single time you apply {topic}. "
                f"First, verify your training performance: if training error stays high, the method is underfitting or missing key predictive signal in the features. "
                f"Second, compare training error directly against unseen validation error: a wide gap signals overfitting or memorization of noise rather than generalizable patterns. "
                f"Third, inspect concrete failure cases by sorting predictions from largest error to smallest error and reading the actual input values. "
                f"Fourth, confirm your features respect real-world availability at prediction time so nothing leaks from the future. "
                f"Following those four checks systematically will save you countless hours on real projects and give you crisp, confident answers during technical interviews."
            ),
            "visual_query": "machine learning diagnostics",
        },
        {
            "role": "interview",
            "chapter": "Practice Exercise",
            "headline": "MINI-LAB CHALLENGE",
            "bullets": ["Build a small working notebook", "Record baseline vs improved score", "Summarize one failure case"],
            "key_formula": "",
            "code_snippet": "",
            "diagram": {"kind": "cycle", "title": "Practice Loop", "nodes": ["Implement", "Measure", "Break It", "Refine"]},
            "narration": (
                f"Here is a concrete ten-minute practice exercise to cement everything from this lesson on {topic}. "
                f"Open a fresh Python notebook, load a small public dataset from scikit-learn, and build two versions: a simple baseline and a clean pipeline demonstrating {topic}. "
                f"Measure both models with the same cross-validation splits and record the scores side by side. Then intentionally break your experiment — for example by adding noisy features, "
                f"reducing the sample size, or altering preprocessing order — and watch what happens to the score. Seeing how a method behaves when stressed teaches deeper intuition "
                f"than reading ten pages of notes. Share what surprised you most in the comments below and subscribe to {channel_name} to keep progressing through all 130 lessons."
            ),
            "visual_query": "coding lab practice",
        },
    ]

    for extra in bonus_pool:
        if _count_narration_words(scenes) >= MIN_LONG_WORDS:
            break
        item = dict(extra)
        item["scene_number"] = len(scenes) + 1
        # Insert before final recap/cta scene when possible
        if len(scenes) >= 2 and str(scenes[-1].get("role") or "").lower() in ("recap", "cta"):
            scenes.insert(-1, item)
        else:
            scenes.append(item)

    for idx, sc in enumerate(scenes, start=1):
        sc["scene_number"] = idx
    data["scenes"] = scenes
    return data


def generate_course_script(
    lesson: dict[str, Any],
    cfg: dict[str, Any],
    video_format: str = "long",
    backend: str = "auto",
) -> dict[str, Any]:
    """Generate a structured ML study-tutorial script for a curriculum lesson."""
    fmt = video_format.lower()
    if fmt not in ("short", "long"):
        raise ValueError("video_format must be 'short' or 'long'")

    course = load_course()
    total = int(course["total_lessons"])
    num = int(lesson["lesson_number"])
    next_lesson = None
    if num < total:
        next_lesson = get_lesson(num + 1)

    channel = cfg.get("channel", {})
    fmt_cfg = cfg["formats"][fmt]
    channel_name = channel.get("name", "DigitalAIAcademy")
    scene_count = int(fmt_cfg.get("scene_count", 5 if fmt == "short" else 8))

    prompt = _build_tutorial_prompt(lesson, next_lesson, fmt, scene_count, channel_name)
    data: dict[str, Any] | None = None
    used_backend = "template"

    if backend in ("auto", "gemini"):
        data = _generate_with_gemini(prompt)
        if data:
            used_backend = "gemini"

    if data is None and backend in ("auto", "ollama"):
        data = _generate_with_ollama(prompt)
        if data:
            used_backend = "ollama"

    if data is None:
        data = _offline_tutorial_template(lesson, next_lesson, fmt, channel_name)
        used_backend = "template"

    if fmt == "long":
        data = _ensure_long_script_depth(data, lesson, next_lesson, channel_name, used_backend)

    # Build clean numbered SEO title within YouTube's 100-char cap
    raw_topic = lesson["topic"].strip()
    mod_num = lesson["module_number"]
    week = lesson["week"]
    if fmt == "short":
        prefix = f"ML in 60s #{num:02d} | "
        suffix = " #Shorts #MachineLearning #AI"
        max_body = 100 - len(prefix) - len(suffix)
        body = raw_topic if len(raw_topic) <= max_body else raw_topic[: max_body - 3].rstrip() + "..."
        title = f"{prefix}{body}{suffix}"
    else:
        prefix = f"ML Course #{num:02d} | "
        suffix = f" (Module {mod_num}, {week})"
        max_body = 100 - len(prefix) - len(suffix)
        body = raw_topic if len(raw_topic) <= max_body else raw_topic[: max_body - 3].rstrip() + "..."
        title = f"{prefix}{body}{suffix}"

    state = load_state()
    playlists = state.get("playlists", {})
    long_pl = str(playlists.get("long") or "").strip()
    short_pl = str(playlists.get("short") or "").strip()

    pl_lines: list[str] = []
    if long_pl:
        pl_lines.append(f"Full 12-Week ML Course Playlist: https://www.youtube.com/playlist?list={long_pl}")
    if short_pl:
        pl_lines.append(f"60s ML Revision Shorts Playlist: https://www.youtube.com/playlist?list={short_pl}")
    pl_block = ("\n" + "\n".join(pl_lines)) if pl_lines else ""

    top_cta = (
        f"Subscribe to {channel_name} for daily ML lessons ({num:02d}/{total}) — "
        + (f"next up: #{next_lesson['lesson_number']:02d} {next_lesson['topic']}!" if next_lesson else "full course complete!")
    )

    obj_lines = "\n".join(f"• {o}" for o in lesson.get("learning_objectives", []))
    tech_block = f"\nML Techniques: {lesson['ml_techniques']}\n" if lesson.get("ml_techniques") else ""
    next_block = (
        f"\nNext Lesson: #{next_lesson['lesson_number']:02d} — {next_lesson['topic']} (Module {next_lesson['module_number']}, {next_lesson['week']})"
        if next_lesson
        else "\n🎉 Final lesson of the 12-week Machine Learning Full Course!"
    )
    description = (
        f"{top_cta}{pl_block}\n\n"
        f"Machine Learning Full Course (12 Weeks) — {channel_name}\n"
        f"Lesson #{num:02d}/{total} | Module {mod_num} ({week}): {lesson['module_title']}\n"
        f"Topic: {raw_topic}{tech_block}\n\n"
        f"{str(data.get('description', '')).strip()}\n\n"
        f"What You'll Learn:\n{obj_lines}\n"
        f"{next_block}\n\n"
        "Disclosure: This educational video uses AI-assisted scripting, neural voiceover, and automated slide rendering."
    ).strip()

    raw_quiz = str(data.get("quiz_question") or "").strip()
    if not raw_quiz:
        raw_quiz = f"Quick check: what is your biggest takeaway from {raw_topic}? Drop it in the comments!"
    comment_parts = [f"Lesson #{num:02d}/{total} — {raw_quiz}"]
    if next_lesson:
        comment_parts.append(
            f"Subscribe for Lesson #{next_lesson['lesson_number']:02d}: {next_lesson['topic']}."
        )
    if long_pl and fmt == "short":
        comment_parts.append(f"Full course playlist: https://www.youtube.com/playlist?list={long_pl}")
    elif short_pl and fmt == "long":
        comment_parts.append(f"60s revision Shorts: https://www.youtube.com/playlist?list={short_pl}")
    comment_text = "\n\n".join(comment_parts)

    default_tags = [
        "Machine Learning",
        "ML Course",
        "Deep Learning",
        "Data Science",
        "Python",
        "Artificial Intelligence",
        channel_name,
        lesson["module_title"],
        week,
    ] + list(channel.get("default_tags", []))
    tags = list(dict.fromkeys([t.strip() for t in (data.get("tags") or []) + default_tags if t and t.strip()]))[:15]

    badge_default = f"PROJECT {lesson['module_lesson_index']}" if lesson.get("kind") == "project" else f"WEEK {mod_num} ML"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    script_id = f"ml_{fmt}_{num:03d}_{slugify(raw_topic, 26)}_{stamp}"

    return {
        "id": script_id,
        "format": fmt,
        "is_course_lesson": True,
        "lesson_number": num,
        "total_lessons": total,
        "module_number": mod_num,
        "week": week,
        "module_title": lesson["module_title"],
        "kind": lesson.get("kind", "lesson"),
        "topic": raw_topic,
        "backend": used_backend,
        "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "created_at_ist": now_ist().strftime("%Y-%m-%d %H:%M:%S IST"),
        "title": title,
        "description": description,
        "tags": tags,
        "thumbnail_badge": str(data.get("thumbnail_badge") or badge_default).strip()[:18],
        "thumbnail_text": str(data.get("thumbnail_text") or " ".join(raw_topic.split()[:4])).strip(),
        "cta": str(data.get("cta", "")).strip(),
        "comment_text": comment_text,
        "category_id": str(channel.get("category_id", "28")),
        "made_for_kids": bool(channel.get("made_for_kids", False)),
        "contains_synthetic_media": bool(channel.get("contains_synthetic_media", True)),
        "scenes": data.get("scenes", []),
    }
