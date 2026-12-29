"""Sort the PDFs in pdfs/ into C1-C4, and unusable ones into pdfs/artifacts/."""
import shutil
from collections import Counter
from pathlib import Path

import pymupdf

PDF_DIR = Path(__file__).resolve().parent / "pdfs"

SECTORS = {
    "C1": ("Education sector:", "Early childhood education"),
    "C2": ("Education sector:", "School Education (Primary and Secondary)"),
    "C3": ("Sectorul educațional:", "Educația timpurie"),
    "C4": ("Sectorul educațional:", "Învățământ (primar și secundar)"),
}
MIN_TEXT_LENGTH = 100  # below this, the document is treated as a scan


def clean(text: str) -> str:
    """Normalize whitespace and cedilla diacritics (ş, ţ)."""
    return " ".join(text.translate(str.maketrans("şţŞŢ", "șțȘȚ")).split())


def classify(path: Path) -> str:
    """Return the subfolder of pdfs/ the file belongs in."""
    try:
        with pymupdf.open(path) as doc:
            if len(doc) == 1:
                return "artifacts/one-page"
            pages = [page.get_text() for page in doc]
    except Exception as error:
        print(f"Cannot read {path.name}: {error}")
        return "artifacts/unreadable"

    if sum(len(page.strip()) for page in pages) < MIN_TEXT_LENGTH:
        return "artifacts/scans"
    if "SELFIEforTEACHERS" not in "".join(pages[:2]):
        return "artifacts/non-compliant"
    first_page = clean(pages[0])
    for category, markers in SECTORS.items():
        if all(marker in first_page for marker in markers):
            return category
    return "artifacts/unclassified"


def main() -> None:
    stats = Counter()
    for path in sorted(PDF_DIR.iterdir()):
        if not path.is_file() or path.suffix.lower() != ".pdf":
            continue
        folder = classify(path)
        target = PDF_DIR / folder / path.name
        if target.exists():
            print(f"Already in {folder}, not moved: {path.name}")
            stats["not moved (duplicate)"] += 1
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(path, target)
        stats[folder] += 1

    for folder, count in sorted(stats.items()):
        print(f"{folder}: {count}")
    if not stats:
        print(f"No PDFs to sort in {PDF_DIR}")


if __name__ == "__main__":
    main()
