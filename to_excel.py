"""Combine output/results_c*.json into output/results_summary.xlsx."""
import json
from pathlib import Path

from openpyxl import Workbook

OUTPUT_DIR = Path(__file__).resolve().parent / "output"
SHEETS = {"C1_and_C3": ("C1", "C3"), "C2_and_C4": ("C2", "C4")}


def flatten(data: dict, prefix: str = "") -> dict:
    flat = {}
    for key, value in data.items():
        if isinstance(value, dict):
            flat.update(flatten(value, f"{prefix}{key}_"))
        else:
            flat[prefix + key] = value
    return flat


def load_rows(category: str) -> list[dict]:
    path = OUTPUT_DIR / f"results_{category.lower()}.json"
    if not path.exists():
        print(f"{path.name} not found, skipping")
        return []
    results = json.loads(path.read_text(encoding="utf-8"))["results"]
    return [{"filename": name, "Source": category, **flatten(result)}
            for name, result in results.items()]


def main() -> None:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for title, categories in SHEETS.items():
        rows = [row for category in categories for row in load_rows(category)]
        if not rows:
            continue
        columns = list(dict.fromkeys(column for row in rows for column in row))
        sheet = workbook.create_sheet(title)
        sheet.append(columns)
        for row in rows:
            sheet.append([row.get(column, "") for column in columns])
            for cell in sheet[sheet.max_row]:
                if cell.data_type == "f":  # text starting with "=", not a formula
                    cell.data_type = "s"
        sheet.freeze_panes = "B2"
    if not workbook.sheetnames:
        raise SystemExit("No results found. Run first: python extract.py")
    target = OUTPUT_DIR / "results_summary.xlsx"
    workbook.save(target)
    print(f"Saved: {target}")


if __name__ == "__main__":
    main()
