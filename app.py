"""Flask web app. Run:  python app.py   then open http://127.0.0.1:5000"""
import os
import threading
import webbrowser


def _load_env_file():
    """Read KEY=VALUE lines from .env next to this file (no extra package needed).
    Runs before the planner imports so LLMClient sees the values."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key and value and key not in os.environ:   # real env vars win
                os.environ[key] = value


_load_env_file()

from flask import Flask, jsonify, render_template, request  # noqa: E402

from planner.audit import import_audit  # noqa: E402
from planner.catalog import Catalog  # noqa: E402
from planner.llm import LLMClient  # noqa: E402
from planner.pipeline import generate_plan  # noqa: E402
from planner.student import Student  # noqa: E402

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024   # 10 MB upload limit
CATALOG = Catalog.load()
LLM = LLMClient()


@app.get("/")
def index():
    return render_template("index.html", llm_enabled=LLM.enabled, model=LLM.model)


@app.get("/api/catalog")
def api_catalog():
    return jsonify({
        "courses": list(CATALOG.courses.values()),
        "concentrations": CATALOG.concentrations(),
        "requirements": {k: CATALOG.req[k] for k in ("core", "math", "ge", "total_units")},
        "llm_enabled": LLM.enabled,
    })


@app.post("/api/audit")
def api_audit():
    """Parse an uploaded Titan Degree Audit PDF in memory (never saved to disk)."""
    upload = request.files.get("audit")
    if upload is None or not upload.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Please upload your degree audit as a PDF."}), 400
    try:
        return jsonify(import_audit(upload.read(), CATALOG))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception:
        return jsonify({"error": "Could not read this PDF. Save the audit with 'Print > Save as PDF' and try again."}), 400


@app.post("/api/plan")
def api_plan():
    data = request.get_json(silent=True) or {}
    try:
        student = Student.from_dict(data.get("student", {}))
        CATALOG.concentration(student.concentration)
        optimizer = data.get("optimizer", "sa")
        if optimizer not in ("sa", "hc", "none"):
            raise ValueError("optimizer must be 'sa', 'hc' or 'none'")
        style = data.get("prompt_style", "detailed")
        if style not in ("detailed", "basic"):
            raise ValueError("prompt_style must be 'detailed' or 'basic'")
    except (ValueError, TypeError) as e:
        return jsonify({"error": str(e)}), 400

    use_llm = bool(data.get("use_llm", True)) and LLM.enabled
    result = generate_plan(student, CATALOG, llm=LLM if use_llm else None,
                           prompt_style=style, optimizer=optimizer, seed=int(data.get("seed", 0)))
    return jsonify(result)


if __name__ == "__main__":
    url = "http://127.0.0.1:5000"
    # The debug reloader runs this file twice; only print/open the browser once.
    if os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        print(f"LLM {'enabled (' + LLM.model + ')' if LLM.enabled else 'disabled (no LLM_API_KEY in .env) - using greedy planner'}")
        print(f"Open {url}  (press Ctrl+C to stop)")
        if os.environ.get("NO_BROWSER") != "1":
            threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    app.run(debug=True, port=5000)
