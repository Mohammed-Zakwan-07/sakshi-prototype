"""Standalone deterministic PDF resume-to-JSON utility using PyMuPDF.

Usage example:
    python -m utils.resume_parser path/to/resume.pdf --output parsed_resume.json
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import pymupdf  # PyMuPDF (modern alias for fitz)


class ResumeParseError(Exception):
    """Raised when a PDF cannot be opened or parsed."""


class OCRRequiredError(ResumeParseError):
    """Raised when a PDF appears to be image-based and has no extractable text."""


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3,5}\)?[\s.-]?)?\d{3,5}[\s.-]?\d{4}")

KNOWN_LANGUAGES = [
    "Python", "Java", "C++", "C#", "C", "JavaScript", "TypeScript", "Go", "Rust",
    "SQL", "Bash", "HTML", "CSS", "PHP", "Ruby", "Kotlin", "Swift", "R",
]

KNOWN_FRAMEWORKS_TOOLS = [
    "FastAPI", "Flask", "Django", "React", "Next.js", "Node.js", "Express",
    "Tailwind CSS", "Redux", "SQLite", "PostgreSQL", "MySQL", "MongoDB", "Redis",
    "Git", "GitHub", "pytest", "Jest", "Pandas", "NumPy", "scikit-learn",
    "XGBoost", "TensorFlow", "PyTorch", "AWS", "Terraform", "Prometheus",
    "Grafana", "Power BI", "Excel", "Postman", "Linux", "Wireshark", "Nmap",
    "Socket.IO", "RabbitMQ", "GitHub Actions",
]

SECTION_HEADINGS = {
    "professional_summary": (
        "professional summary", "summary", "profile", "objective", "about me",
    ),
    "education": ("education", "academic background", "qualifications"),
    "technical_skills": ("technical skills", "skills", "core competencies"),
    "programming_languages": ("programming languages", "languages"),
    "frameworks_and_tools": ("frameworks & tools", "frameworks and tools", "tools", "technologies"),
    "projects": ("academic projects", "projects", "key projects", "personal projects"),
    "work_experience": ("work experience", "experience", "employment history"),
    "internships": ("internships", "internship experience", "internship"),
    "certifications": ("certifications", "certificates", "licenses"),
    "achievements": ("achievements", "awards", "honors", "honours"),
}


def empty_resume_schema() -> Dict[str, Any]:
    """Return a clean baseline resume structure with null/empty-array defaults."""
    return {
        "personal_information": {
            "name": None,
            "email": None,
            "phone": None,
        },
        "professional_summary": None,
        "education": [],
        "technical_skills": [],
        "programming_languages": [],
        "frameworks_and_tools": [],
        "projects": [],
        "work_experience": [],
        "internships": [],
        "certifications": [],
        "achievements": [],
    }


def clean_extracted_text(raw_text: str) -> str:
    """Normalize whitespace, bullet characters, and line breaks."""
    if not raw_text:
        return ""
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ").replace("\u2022", "- ").replace("\u25cf", "- ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    cleaned_lines: List[str] = []
    blank_streak = 0
    for line in lines:
        if not line:
            blank_streak += 1
            if blank_streak <= 1:
                cleaned_lines.append("")
        else:
            blank_streak = 0
            cleaned_lines.append(line)
    return "\n".join(cleaned_lines).strip()


def extract_pdf_text(pdf_path: str | Path) -> str:
    """Extract text from a PDF file and detect image-only/OCR-needed documents."""
    path = Path(pdf_path)
    if not path.exists() or not path.is_file():
        raise ResumeParseError(f"PDF file not found: {path}")

    try:
        with pymupdf.open(path) as doc:
            if doc.page_count == 0:
                raise ResumeParseError("PDF contains zero pages.")
            pages: List[str] = []
            has_images = False
            for page in doc:
                text = page.get_text("text").strip()
                if text:
                    pages.append(text)
                if page.get_images(full=False):
                    has_images = True
    except ResumeParseError:
        raise
    except Exception as exc:
        raise ResumeParseError(f"Failed to read PDF '{path.name}': {exc}") from exc

    combined = clean_extracted_text("\n\n".join(pages))
    if not combined:
        if has_images:
            raise OCRRequiredError(
                f"PDF '{path.name}' appears to be image-based with no selectable text; OCR is required."
            )
        raise ResumeParseError(f"PDF '{path.name}' contains no extractable text.")
    return combined


def _split_sections(text: str) -> Dict[str, List[str]]:
    """Group resume lines under recognized section keys."""
    sections: Dict[str, List[str]] = {"_header": []}
    current_key = "_header"

    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        # Match "SECTION:" inline or standalone heading
        matched_section: Optional[str] = None
        inline_rest = ""
        normalized = stripped.rstrip(":").lower()
        for sec_key, aliases in SECTION_HEADINGS.items():
            if normalized in aliases:
                matched_section = sec_key
                break
            for alias in aliases:
                if stripped.lower().startswith(f"{alias}:"):
                    matched_section = sec_key
                    inline_rest = stripped[len(alias) + 1:].strip()
                    break
            if matched_section:
                break

        if matched_section:
            current_key = matched_section
            sections.setdefault(current_key, [])
            if inline_rest:
                sections[current_key].append(inline_rest)
        else:
            sections.setdefault(current_key, []).append(stripped)

    return sections


def _split_items(lines: List[str]) -> List[str]:
    """Split bulleted or comma-separated lines into clean unique items."""
    items: List[str] = []
    seen = set()
    for line in lines:
        cleaned = re.sub(r"^[-*•]\s*", "", line).strip()
        if not cleaned:
            continue
        parts = [p.strip() for p in re.split(r"[,;|]", cleaned) if p.strip()] if len(cleaned) < 120 else [cleaned]
        for part in parts:
            key = part.lower()
            if key not in seen:
                seen.add(key)
                items.append(part)
    return items


def _extract_known_tokens(text: str, candidates: List[str]) -> List[str]:
    """Deterministically match known languages/frameworks present in text."""
    found: List[str] = []
    for token in candidates:
        pattern = r"(?<![A-Za-z0-9])" + re.escape(token) + r"(?![A-Za-z0-9])"
        if re.search(pattern, text, re.IGNORECASE):
            found.append(token)
    return found


def _parse_projects(lines: List[str]) -> List[Dict[str, Any]]:
    """Parse project lines into structured {name, description, technologies, outcomes} entries."""
    projects: List[Dict[str, Any]] = []
    for line in lines:
        cleaned = re.sub(r"^[-*•]\s*", "", line).strip()
        cleaned = re.sub(r"^\(\d+\)\s*", "", cleaned).strip()
        if not cleaned:
            continue
        if " - " in cleaned:
            name, desc = cleaned.split(" - ", 1)
        elif ": " in cleaned:
            name, desc = cleaned.split(": ", 1)
        else:
            name, desc = cleaned[:80], cleaned

        techs = _extract_known_tokens(cleaned, KNOWN_LANGUAGES + KNOWN_FRAMEWORKS_TOOLS)
        outcome_match = re.search(
            r"(reduced\b[^.;]*|improved\b[^.;]*|saving\b[^.;]*|cutting\b[^.;]*|handling\b[^.;]*|\d+%[^.;]*)",
            desc,
            re.IGNORECASE,
        )
        projects.append(
            {
                "name": name.strip(),
                "description": desc.strip(),
                "technologies": techs,
                "outcomes": outcome_match.group(1).strip() if outcome_match else None,
            }
        )
    return projects


def parse_resume_text(raw_text: str) -> Dict[str, Any]:
    """Deterministically parse cleaned resume text into structured JSON without fabrication."""
    text = clean_extracted_text(raw_text)
    result = empty_resume_schema()
    if not text:
        return result

    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    email_match = EMAIL_RE.search(text)
    phone_match = PHONE_RE.search(text)

    if email_match:
        result["personal_information"]["email"] = email_match.group(0)
    if phone_match:
        result["personal_information"]["phone"] = phone_match.group(0).strip()

    if lines:
        first_line = re.sub(r"^\[Sample Demo Profile\]\s*", "", lines[0]).strip()
        candidate_name = first_line.split("|")[0].strip()
        if candidate_name and "@" not in candidate_name and len(candidate_name.split()) <= 5:
            result["personal_information"]["name"] = candidate_name

    sections = _split_sections(text)

    if sections.get("professional_summary"):
        result["professional_summary"] = " ".join(sections["professional_summary"])

    if sections.get("education"):
        result["education"] = [re.sub(r"^[-*•]\s*", "", ln).strip() for ln in sections["education"]]

    if sections.get("technical_skills"):
        result["technical_skills"] = _split_items(sections["technical_skills"])

    lang_source = " ".join(sections.get("programming_languages", [])) or text
    langs = _split_items(sections.get("programming_languages", [])) if sections.get("programming_languages") else []
    for tok in _extract_known_tokens(lang_source, KNOWN_LANGUAGES):
        if tok.lower() not in {x.lower() for x in langs}:
            langs.append(tok)
    result["programming_languages"] = langs

    fw_source = " ".join(sections.get("frameworks_and_tools", [])) or text
    fws = _split_items(sections.get("frameworks_and_tools", [])) if sections.get("frameworks_and_tools") else []
    for tok in _extract_known_tokens(fw_source, KNOWN_FRAMEWORKS_TOOLS):
        if tok.lower() not in {x.lower() for x in fws}:
            fws.append(tok)
    result["frameworks_and_tools"] = fws

    if sections.get("projects"):
        result["projects"] = _parse_projects(sections["projects"])

    if sections.get("work_experience"):
        result["work_experience"] = [re.sub(r"^[-*•]\s*", "", ln).strip() for ln in sections["work_experience"]]

    if sections.get("internships"):
        internships = [
            re.sub(r"^[-*•]\s*", "", ln).strip()
            for ln in sections["internships"]
            if not ln.lower().startswith("none")
        ]
        result["internships"] = internships

    if sections.get("certifications"):
        result["certifications"] = _split_items(sections["certifications"])

    if sections.get("achievements"):
        result["achievements"] = [re.sub(r"^[-*•]\s*", "", ln).strip() for ln in sections["achievements"]]

    return result


def parse_resume_pdf(pdf_path: str | Path) -> Dict[str, Any]:
    """Extract text from a PDF resume and convert it into structured JSON."""
    text = extract_pdf_text(pdf_path)
    return parse_resume_text(text)


def save_resume_json(parsed_data: Dict[str, Any], output_path: str | Path) -> Path:
    """Write structured resume JSON to disk."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(parsed_data, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert a PDF resume into structured JSON.")
    parser.add_argument("pdf_path", help="Path to the input PDF resume")
    parser.add_argument("-o", "--output", help="Optional path to save the output JSON file")
    args = parser.parse_args()

    parsed = parse_resume_pdf(args.pdf_path)
    if args.output:
        saved = save_resume_json(parsed, args.output)
        print(f"Saved structured resume JSON to {saved}")
    else:
        print(json.dumps(parsed, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
