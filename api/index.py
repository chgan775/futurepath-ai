from __future__ import annotations

from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.matching import load_role_skills, load_trend_signals, match_roles
from frontend.course_catalog import load_course_catalog
from frontend.studio import build_studio_html

INTERESTS = ["Data", "AI", "Cybersecurity", "Cloud", "Software Development"]
DEGREES = [
    "Computer Science",
    "Information and Communication Technology (ICT)",
    "Software Engineering",
    "Data Science",
    "Cybersecurity",
    "Information Systems",
    "Other / Still studying",
]

ROLE_ALIASES = {"Software Engineer": "Software Developer"}
SKILL_ALIASES = {
    "amazon web services": "AWS",
    "microsoft azure": "Azure",
    "microsoft excel": "Excel",
    "microsoft power bi": "Power BI",
    "powershell": "PowerShell",
    "tensor flow": "TensorFlow",
}

ROLE_INTERESTS = {
    "Data Analyst": {"Data"},
    "Data Scientist": {"Data", "AI"},
    "Machine Learning Engineer": {"AI", "Software Development"},
    "Cybersecurity Analyst": {"Cybersecurity"},
    "Cloud Engineer": {"Cloud"},
    "Software Developer": {"Software Development"},
}

PERSONAS = {
    "cs_student": {
        "name": "Student Preview",
        "degree": "Computer Science",
        "skills": ["Python", "SQL", "Git"],
        "interests": ["Data", "AI"],
    },
    "qa_analyst": {
        "name": "Student Preview",
        "degree": "Information and Communication Technology (ICT)",
        "skills": ["SQL", "Git", "Excel"],
        "interests": ["Software Development", "Data"],
    },
    "web_dev": {
        "name": "Student Preview",
        "degree": "Software Engineering",
        "skills": ["JavaScript", "Git", "Docker"],
        "interests": ["Software Development", "Cloud"],
    },
}

MAX_BODY_BYTES = 262_144  # 256 KB


def canonical_role(role: str) -> str:
    return ROLE_ALIASES.get(role.strip(), role.strip())


def canonical_skill(skill: str) -> str:
    value = skill.strip()
    return SKILL_ALIASES.get(value.casefold(), value)


def get_weighted_benchmarks(source_weights: dict) -> dict[str, dict[str, float]]:
    weighted: dict[str, dict[str, float]] = {}
    for source_role, skills in source_weights.items():
        role = canonical_role(source_role)
        role_skills = weighted.setdefault(role, {})
        for source_skill, weight in skills.items():
            skill = canonical_skill(source_skill)
            numeric_weight = float(weight)
            role_skills.setdefault(
                skill,
                int(numeric_weight) if numeric_weight.is_integer() else numeric_weight,
            )
    return weighted


def get_role_options(weighted_benchmarks: dict) -> list[str]:
    return sorted(weighted_benchmarks, key=str.casefold)


def get_skill_options(weighted_benchmarks: dict) -> list[str]:
    return sorted(
        {
            skill
            for role_skills in weighted_benchmarks.values()
            for skill in role_skills
        },
        key=str.casefold,
    )


def get_market_data(source_signals: dict) -> dict[str, dict]:
    return {
        canonical_role(role): signal
        for role, signal in source_signals.items()
    }


def get_trend_rows(
    market_data: dict[str, dict], available_roles: list[str]
) -> list[dict]:
    rows = []
    for role in available_roles:
        signal = market_data.get(role)
        if not signal:
            continue
        rows.append({
            "role": role,
            "value": signal["market_listing_count"],
            "source_url": signal["market_source_url"],
            "retrieved_at": signal["retrieved_at"],
        })
    return rows


LEARNING_RESOURCES, LOW_COST_COURSES = load_course_catalog()
source_role_weights = load_role_skills()
source_market_data = load_trend_signals()

skill_values = {
    canonical_skill(skill): skill
    for skills in source_role_weights.values()
    for skill in skills
}
role_weights = get_weighted_benchmarks(source_role_weights)
benchmark_is_illustrative = False

roles = get_role_options(role_weights)
benchmarks = {role: list(skills) for role, skills in role_weights.items()}
benchmark_weights = role_weights
market_data = get_market_data(source_market_data)
trend_rows = get_trend_rows(market_data, roles)
trend_date = max(
    (row["retrieved_at"] or "" for row in trend_rows),
    default="No data loaded",
)
trend_error = None if trend_rows else "Job-market snapshot data is not available yet."
all_skills = set(get_skill_options(role_weights))


def default_profile() -> dict:
    return {
        "name": "",
        "degree": DEGREES[0],
        "skills": [],
        "interests": [],
        "persona": None,
        "custom": [],
        "tiers": {},
    }


def default_ui_state() -> dict:
    return {
        "page": "page-home",
        "selectedRole": None,
        "runway": 8,
        "budget": "free",
        "pace": "steady",
        "completed": {},
        "cvFound": [],
    }


def backend_matches_for(user_skills: list[str]) -> list[dict]:
    if not source_role_weights or not user_skills:
        return []
    matches = match_roles(user_skills, source_role_weights, source_market_data)
    return [
        {
            **result,
            "role": canonical_role(result["role"]),
            "matched_skills": [
                canonical_skill(skill) for skill in result["matched_skills"]
            ],
            "missing_skills": [
                canonical_skill(skill) for skill in result["missing_skills"]
            ],
        }
        for result in matches
    ]


def clean_component_value(value) -> dict | None:
    if not isinstance(value, dict):
        return None

    profile = value.get("profile")
    ui_state = value.get("uiState")
    if not isinstance(profile, dict) or not isinstance(ui_state, dict):
        return None

    known_degrees = set(DEGREES)
    known_interests = set(INTERESTS)
    known_personas = set(PERSONAS)
    known_roles = set(roles)
    known_pages = {
        "page-home",
        "page-market",
        "page-profile",
        "page-matches",
        "page-reskilling",
    }

    def clean_text_list(items, *, limit=100, max_length=80):
        if not isinstance(items, list):
            return []
        cleaned = []
        seen = set()
        for item in items[:limit]:
            if not isinstance(item, str):
                continue
            text = item.strip()[:max_length]
            key = text.casefold()
            if text and key not in seen:
                seen.add(key)
                cleaned.append(text)
        return cleaned

    persona = profile.get("persona")
    persona = persona if persona in known_personas else None
    degree = profile.get("degree")
    degree = degree if degree in known_degrees else DEGREES[0]
    selected_role = ui_state.get("selectedRole")
    selected_role = selected_role if selected_role in known_roles else None
    page = ui_state.get("page")
    page = page if page in known_pages else "page-home"

    tiers = profile.get("tiers")
    if not isinstance(tiers, dict):
        tiers = {}
    tiers = {
        str(skill)[:80]: level
        for skill, level in list(tiers.items())[:100]
        if isinstance(skill, str)
        and level in {"Beginner", "Intermediate", "Advanced"}
    }

    completed = ui_state.get("completed")
    if not isinstance(completed, dict):
        completed = {}
    completed = {
        str(key)[:160]: bool(done)
        for key, done in list(completed.items())[:200]
        if isinstance(key, str)
    }

    runway = ui_state.get("runway")
    runway = runway if runway in {4, 8, 12} else 8
    budget = ui_state.get("budget")
    budget = budget if budget in {"free", "lowcost"} else "free"
    pace = ui_state.get("pace")
    pace = pace if pace in {"steady", "focused"} else "steady"

    return {
        "profile": {
            "name": str(profile.get("name") or "")[:60],
            "degree": degree,
            "skills": clean_text_list(profile.get("skills")),
            "interests": [
                item for item in clean_text_list(profile.get("interests"))
                if item in known_interests
            ],
            "persona": persona,
            "custom": clean_text_list(profile.get("custom")),
            "tiers": tiers,
        },
        "uiState": {
            "page": page,
            "selectedRole": selected_role,
            "runway": runway,
            "budget": budget,
            "pace": pace,
            "completed": completed,
            "cvFound": clean_text_list(ui_state.get("cvFound")),
        },
    }


def build_studio_payload(profile: dict, ui_state: dict) -> dict:
    backend_matches = backend_matches_for(profile["skills"])
    match_error = (
        "No role data yet. Add rows to data/role_skills.csv."
        if not source_role_weights
        else "Select at least one skill to see your matches."
        if not profile["skills"]
        else None
    )
    return {
        "roles": roles,
        "interests": INTERESTS,
        "degrees": DEGREES,
        "benchmarks": benchmarks,
        "benchmarkWeights": benchmark_weights,
        "roleInterests": {
            role: sorted(ROLE_INTERESTS.get(role, set()))
            for role in roles
        },
        "resources": LEARNING_RESOURCES,
        "lowCost": LOW_COST_COURSES,
        "skills": sorted(all_skills),
        "skillValues": skill_values,
        "benchmarkIsIllustrative": benchmark_is_illustrative,
        "trendRows": trend_rows,
        "trendError": trend_error,
        "trendDate": trend_date,
        "source": "Himalayas Remote Jobs API",
        "personas": PERSONAS,
        "profile": {
            **profile,
            "skills": [canonical_skill(skill) for skill in profile["skills"]],
        },
        "uiState": ui_state,
        "backendMatches": backend_matches,
        "matchError": match_error,
        "scoreSource": "backend.match_roles",
    }


def _safe_json_embed(value) -> str:
    encoded = json.dumps(value, ensure_ascii=True, separators=(",", ":"))
    return (
        encoded.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def build_host_html() -> str:
    initial_studio_html = build_studio_html(
        build_studio_payload(default_profile(), default_ui_state())
    )
    embedded = _safe_json_embed(initial_studio_html)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>FuturePath AI | Career Readiness</title>
  <link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%230f766e'/%3E%3Ctext x='50%25' y='54%25' dominant-baseline='middle' text-anchor='middle' fill='white' font-family='Arial,sans-serif' font-size='36' font-weight='700'%3EF%3C/text%3E%3C/svg%3E">
  <style>
    html, body, #studio-frame {{
      width: 100%;
      height: 100%;
      margin: 0;
      border: 0;
      overflow: hidden;
    }}
    html, body {{
      height: 100dvh;
      background: #f8f8f6;
    }}
    #studio-frame {{
      display: block;
    }}
  </style>
</head>
<body>
  <iframe id="studio-frame" title="FuturePath AI career studio"></iframe>
  <script id="initial-studio-html" type="application/json">{embedded}</script>
  <script>
    "use strict";
    const frame = document.getElementById("studio-frame");
    const initialHtml = JSON.parse(
      document.getElementById("initial-studio-html").textContent
    );
    let scoredSignature = "";
    let requestSeq = 0;

    function skillSignature(profile) {{
      const skills = profile && Array.isArray(profile.skills) ? profile.skills : [];
      return [...skills]
        .map((skill) => String(skill).trim().toLowerCase())
        .filter(Boolean)
        .sort()
        .join("|");
    }}

    frame.srcdoc = initialHtml;

    window.addEventListener("message", async (event) => {{
      const message = event.data;
      if (!message || typeof message !== "object") return;
      if (event.source !== frame.contentWindow || message.type !== "futurepath:state") {{
        return;
      }}

      const payload = message.value || {{}};
      const nextSignature = skillSignature(payload.profile);
      const page = payload.uiState && payload.uiState.page;
      const needsScoring =
        (page === "page-matches" || page === "page-reskilling") &&
        nextSignature !== scoredSignature;

      if (!needsScoring) return;

      const seq = ++requestSeq;
      try {{
        const response = await fetch("/api/render", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify(payload),
        }});
        if (!response.ok) {{
          throw new Error("Server returned " + response.status);
        }}
        const data = await response.json();
        if (seq === requestSeq && typeof data.html === "string") {{
          scoredSignature = nextSignature;
          frame.srcdoc = data.html;
        }}
      }} catch (error) {{
        console.error("FuturePath AI scoring request failed:", error);
      }}
    }});
  </script>
</body>
</html>"""


class handler(BaseHTTPRequestHandler):
    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        *,
        cache_control: str = "no-store",
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=True).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def do_GET(self) -> None:
        path = urlsplit(self.path).path.rstrip("/") or "/"
        if path == "/api/health":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "roles": len(roles),
                    "skills": len(all_skills),
                },
            )
            return

        html = build_host_html().encode("utf-8")
        self._send_bytes(
            200,
            html,
            "text/html; charset=utf-8",
            cache_control="public, max-age=0, must-revalidate",
        )

    def do_POST(self) -> None:
        path = urlsplit(self.path).path.rstrip("/") or "/"
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "Invalid Content-Length header"})
            return

        if content_length < 0 or content_length > MAX_BODY_BYTES:
            self._send_json(413, {"error": "Request payload too large"})
            return

        raw_body = self.rfile.read(content_length) if content_length else b"{}"
        try:
            body = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "Invalid JSON body"})
            return

        if path == "/api/match":
            skills = body.get("skills") if isinstance(body, dict) else None
            if not isinstance(skills, list):
                self._send_json(400, {"error": "Expected a JSON object with a 'skills' list"})
                return
            cleaned_skills = [
                s.strip()[:80]
                for s in skills[:100]
                if isinstance(s, str) and s.strip()
            ]
            self._send_json(200, {"matches": backend_matches_for(cleaned_skills)})
            return

        cleaned = clean_component_value(body)
        if not cleaned:
            self._send_json(400, {"error": "Invalid profile or uiState payload"})
            return

        studio_payload = build_studio_payload(
            cleaned["profile"], cleaned["uiState"]
        )
        studio_html = build_studio_html(studio_payload)
        self._send_json(
            200,
            {
                "html": studio_html,
                "backendMatches": studio_payload["backendMatches"],
            },
        )
