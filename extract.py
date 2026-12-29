"""Extract data from SELFIEforTEACHERS reports (PDF) into output/results_c*.json.

Levels are read with OCR. An item's score is written only if its fragment from
feedback_match/ is found in that item's response; otherwise it is left empty
and the response is listed in output/unidentified_C*.json.
"""
import argparse
import json
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Dict

import cv2
import numpy as np
import pymupdf as fitz
import pytesseract
from PIL import Image

BASE_DIR = Path(__file__).resolve().parent
PDF_DIR = BASE_DIR / "pdfs"
PATTERN_DIR = BASE_DIR / "feedback_match"
OUTPUT_DIR = BASE_DIR / "output"

CATEGORIES = ("C1", "C2", "C3", "C4")

HEADER_FIELDS = {
    "teacher_name": r"(?:Teacher's name|Numele cadrului didactic|Name|Numele):[ \t]*([^\n]+)",
    "education_sector": r"(?:Education sector|Sectorul educațional):[ \t]*([^\n]+)",
    "self_reflection_started": r"(?:Self-reflection started|Începutul autoreflecției):[ \t]*([^\n]+)",
    "self_reflection_completed": r"(?:Self-reflection completed|Finalizarea autoreflecției):[ \t]*([^\n]+)",
}
ITEM_CODE = re.compile(r"[1-6]\.\d")
RESPONSE_MARKER = re.compile(r"(?:Your response|Răspunsul dumneavoastră):\s*")
FEEDBACK_COLOR = 0x9F9F9F  # grey of the feedback paragraph that follows the response


def normalize_level(text: str) -> str:
    """Convert 'l' to '1' in CEFR levels, e.g. 'Bl' -> 'B1'."""
    return re.sub(r'([ABC])l', r'\g<1>1', text)


def preprocess_image(img):
    """
    Basic preprocessing for OCR:
    1) Convert to grayscale,
    2) Otsu threshold to get black/white,
    3) Denoise,
    4) Return as PIL Image.
    """
    if isinstance(img, Image.Image):
        img = np.array(img)
    if len(img.shape) == 3:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    else:
        gray = img.copy()
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    denoised = cv2.fastNlMeansDenoising(binary)
    return Image.fromarray(denoised)


def extract_page2_data(page: fitz.Page) -> Dict[str, str]:
    """
    Extract main CEFR level from the second page by:
    1) Rendering as an image,
    2) Cropping a known region,
    3) Using Tesseract with a whitelist of A/B/C + 1/2.
    """
    data = {"main_level": ""}
    try:
        mat = fitz.Matrix(300/72, 300/72)  # 300 DPI
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        w, h = img.size
        # Only a region that typically contains the "main level"
        box = (int(0.2*w), int(0.35*h), int(0.8*w), int(0.65*h))
        cropped = img.crop(box)
        proc = preprocess_image(cropped)
        
        # Try multiple OCR configs
        configs = [
            r'--oem 3 --psm 7 -l eng -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ12',
            r'--oem 3 --psm 6 -l eng -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ12',
            r'--oem 3 --psm 3 -l eng -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ12'
        ]
        for cfg in configs:
            txt = pytesseract.image_to_string(proc, config=cfg)
            txt = normalize_level(txt)
            m = re.search(r'\b(A[12]|B[12]|C[12])\b', txt)
            if m:
                data["main_level"] = m.group(1)
                break
    except Exception as e:
        print(f"Error in page 2 extraction: {str(e)}")
    return data


def extract_page3_data(page: fitz.Page) -> Dict[str, Dict[str, str]]:
    """
    Extract area-level CEFR references from the third page.
    1) Render at higher DPI,
    2) Apply advanced preprocessing (CLAHE, sharpen, threshold),
    3) Try multiple scales (1.0, 0.8, 1.2),
    4) Accept the first scale at which all six levels are read.
    """
    data = {f"area{i}": {"level": ""} for i in range(1, 7)}
    try:
        mat = fitz.Matrix(300/72, 300/72)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        
        img_cv = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
        
        def page3_preprocess(image_bgr: np.ndarray):
            gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
            enhanced = clahe.apply(gray)
            den = cv2.fastNlMeansDenoising(enhanced)
            kernel = np.array([[-1,-1,-1], [-1,9,-1], [-1,-1,-1]])
            sharp = cv2.filter2D(den, -1, kernel)
            th = cv2.adaptiveThreshold(
                sharp, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                cv2.THRESH_BINARY, 11, 2
            )
            return cv2.morphologyEx(th, cv2.MORPH_OPEN, np.ones((2,2), np.uint8))
        
        def extract_level(line):
            patterns = [
                r'\b(A[12]|B[12]|C[12])\b',
                r'\b[Aa]([12])\b',
                r'\b[Bb]([12])\b',
                r'\b[Cc]([12])\b',
                r'\b(A|B|C)\s*([12])\b'
            ]
            up = line.upper()
            for pat in patterns:
                for m in re.finditer(pat, up):
                    if len(m.groups()) == 1:
                        return m.group(1)
                    else:
                        return m.group(1)+m.group(2)
            return None

        scales = [1.0, 0.8, 1.2]

        for s in scales:
            new_w = int(img_cv.shape[1] * s)
            new_h = int(img_cv.shape[0] * s)
            resized = cv2.resize(img_cv, (new_w, new_h))
            processed = page3_preprocess(resized)
            config = '--oem 3 --psm 6 -l eng -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ12'
            txt = pytesseract.image_to_string(processed, config=config)
            found_levels = [lvl for lvl in map(extract_level, txt.split('\n')) if lvl]
            # Only a complete set is safe: one missed level would shift the others.
            if len(found_levels) == 6:
                for area_num, level in enumerate(found_levels, 1):
                    data[f"area{area_num}"]["level"] = level
                break

    except Exception as e:
        print(f"Error in page 3 extraction: {str(e)}")
        
    return data


def normalize(text: str) -> str:
    text = text.translate(str.maketrans("şţŞŢ’", "șțȘȚ'"))
    return " ".join(text.split())


def words(text: str) -> set[str]:
    return set(re.findall(r"\w+", normalize(text).lower()))


def read_lines(doc: fitz.Document) -> list[dict]:
    """Document lines in visual order (not the PDF's internal order)."""
    lines = []
    for number, page in enumerate(doc):
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                text = "".join(span["text"] for span in line["spans"])
                if text.strip():
                    lines.append({
                        "page": number, "x": line["bbox"][0], "y": line["bbox"][1],
                        "text": text, "color": line["spans"][0]["color"],
                    })
    return sorted(lines, key=lambda l: (l["page"], round(l["y"]), l["x"]))


def read_items(lines: list[dict]) -> dict[str, dict]:
    """For each item (1.1 ... 6.6): the response text and its position."""
    items, code, response = {}, None, None
    for line in lines:
        text = line["text"].strip()
        if ITEM_CODE.fullmatch(text) and line["x"] < 120 and line["page"] > 3:
            code, response = text, None
        elif code and code not in items and RESPONSE_MARKER.search(text):
            response = {"page": line["page"], "y": line["y"],
                        "text": RESPONSE_MARKER.sub("", text)}
            items[code] = response
        elif response:
            if line["color"] == FEEDBACK_COLOR or line["page"] != response["page"]:
                response = None
            else:
                response["text"] += " " + text
    for item in items.values():
        item["text"] = normalize(item["text"])
    return items


def gauge_shapes(page: fitz.Page) -> list[tuple[fitz.Rect, bool]]:
    """Gauge segments on the right of the page, with True for coloured ones."""
    width, shapes = page.rect.width, []
    for drawing in page.get_drawings():
        rect, fill = drawing["rect"], drawing.get("fill")
        if (fill and rect.x0 > width * 0.70 and rect.x1 < width * 0.975
                and 12 < rect.width < 45 and 12 < rect.height < 45):
            shapes.append((rect, max(fill) - min(fill) > 0.03))
    return shapes


def score_from_gauge(shapes: list, y: float) -> str | None:
    """Score = number of coloured segments out of the gauge's 6."""
    segments = {(round(r.x0), round(r.y0)): colored
                for r, colored in shapes if y - 25 < r.y0 < y + 95}
    return f"{sum(segments.values())}/6" if len(segments) == 6 else None


def matches(pattern: str, response: str) -> bool:
    """The fragment appears verbatim in the response, or all its words do."""
    pattern = normalize(pattern).lower()
    if not pattern:
        return False
    return pattern in response.lower() or words(pattern) <= words(response)


def identify_score(response: str, patterns: Dict[str, str], printed: str | None) -> str:
    """
    Score whose JSON fragment matches the item's response, or "".

    Fragments of two levels can be similar, and the right one may be missing from
    the JSON. A match is therefore accepted only if the report's gauge confirms it;
    without a gauge, only if it is unique and all the item's fragments are filled in.
    """
    found = [score for score, pattern in patterns.items() if matches(pattern, response)]
    if printed:
        return printed if printed in found else ""
    complete = all(pattern.strip() for pattern in patterns.values())
    return found[0] if complete and len(found) == 1 else ""


def process_pdf(path: Path, patterns: Dict, previous: Dict | None) -> tuple[Dict, list]:
    """Return the report data and the list of unidentified responses."""
    with fitz.open(path) as doc:
        first_page = doc[0].get_text().translate(str.maketrans("şţŞŢ", "șțȘȚ"))
        items = read_items(read_lines(doc))
        if not items:
            raise ValueError("no items found; this does not look like a complete report")
        shapes = {n: gauge_shapes(doc[n]) for n in {i["page"] for i in items.values()}}

        # OCR is slow: repeated runs keep the levels already read.
        if previous and previous["main_level"] and all(previous[a]["level"] for a in patterns):
            main_level = previous["main_level"]
            levels = [previous[area]["level"] for area in patterns]
        else:
            main_level = extract_page2_data(doc[1])["main_level"]
            levels = [area["level"] for area in extract_page3_data(doc[2]).values()]

    result = {}
    for field, regex in HEADER_FIELDS.items():
        match = re.search(regex, first_page)
        result[field] = match.group(1).strip() if match else ""
    result["main_level"] = main_level

    unidentified = []
    for (area, area_patterns), area_level in zip(patterns.items(), levels):
        scores = {}
        for code, item_patterns in area_patterns.items():
            scores[code] = ""
            item = items.get(code)
            if not item:
                continue
            printed = score_from_gauge(shapes[item["page"]], item["y"])
            scores[code] = identify_score(item["text"], item_patterns, printed)
            if not scores[code]:
                unidentified.append((code, printed or "?", item["text"]))
        result[area] = {"level": area_level, "subsection": scores}
    return result, unidentified


def safe_process(job: tuple) -> tuple:
    path, patterns, previous = job
    try:
        return path.name, *process_pdf(path, patterns, previous), ""
    except Exception as error:
        return path.name, None, [], str(error)


def write_json(path: Path, data: Dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def process_category(category: str, pool: ProcessPoolExecutor, force: bool) -> None:
    paths = sorted(p for p in (PDF_DIR / category).glob("*") if p.suffix.lower() == ".pdf")
    if not paths:
        print(f"{category}: no PDFs in {PDF_DIR / category}")
        return
    patterns = json.loads(
        (PATTERN_DIR / f"feedback_per_item_{category}.json").read_text(encoding="utf-8"))
    output_file = OUTPUT_DIR / f"results_{category.lower()}.json"
    previous = {}
    if output_file.exists() and not force:
        previous = json.loads(output_file.read_text(encoding="utf-8"))["results"]

    results, skipped, unidentified = {}, {}, {}
    jobs = [(p, patterns, previous.get(p.name)) for p in paths]
    for name, result, missing, error in pool.map(safe_process, jobs):
        if result is None:
            skipped[name] = error
            print(f"{category}: skipping {name}: {error}")
            continue
        results[name] = result
        for code, score, response in missing:
            responses = unidentified.setdefault(code, {}).setdefault(score, [])
            if response not in responses:
                responses.append(response)

    write_json(output_file, {
        "metadata": {"processed_count": len(results), "skipped_count": len(skipped),
                     "skipped_files": skipped},
        "results": results,
    })
    write_json(OUTPUT_DIR / f"unidentified_{category}.json",
               {code: dict(sorted(unidentified[code].items())) for code in sorted(unidentified)})
    print(f"{category}: {len(results)} processed, {len(skipped)} skipped, "
          f"{sum(map(len, unidentified.values()))} unidentified levels")


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract data from the reports into output/.")
    parser.add_argument("categories", nargs="*", metavar="C1..C4",
                        help="categories to process (default: all)")
    parser.add_argument("--workers", type=int, default=4, help="parallel processes (default: 4)")
    parser.add_argument("--force", action="store_true", help="also re-read the levels with OCR")
    args = parser.parse_args()
    unknown = set(args.categories) - set(CATEGORIES)
    if unknown:
        parser.error(f"unknown categories: {', '.join(sorted(unknown))}")

    pytesseract.get_tesseract_version()  # stops here if Tesseract is missing
    OUTPUT_DIR.mkdir(exist_ok=True)
    with ProcessPoolExecutor(args.workers) as pool:
        for category in args.categories or CATEGORIES:
            process_category(category, pool, args.force)


if __name__ == "__main__":
    main()
