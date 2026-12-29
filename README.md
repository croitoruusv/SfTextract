# SfTextract – SELFIEforTEACHERS report extractor

Python scripts that read SELFIEforTEACHERS self-reflection reports (PDF, in Romanian or English) and convert them to JSON and Excel. For each report they extract the teacher's name, education sector, self-reflection dates, overall level, level for each of the 6 areas, and the score (0/6 – 6/6) of each item.

This repository contains no reports or results. Use your own PDFs.

## Installation

Python 3.10 or newer is required.

```bash
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

The Tesseract OCR engine is also required:

```bash
brew install tesseract           # macOS
sudo apt install tesseract-ocr   # Ubuntu
```

## Usage

1. Copy the PDF reports into the `pdfs/` folder.
2. Sort them into categories. Files are **moved** into subfolders, so keep a copy of the originals:

   ```bash
   python classify.py
   ```

3. Extract the data:

   ```bash
   python extract.py              # all categories
   python extract.py C2 C4        # only some
   python extract.py --workers 2  # parallel processes (default: 4)
   python extract.py --force      # also re-read the levels with OCR
   ```

4. Generate the Excel file:

   ```bash
   python to_excel.py
   ```

### Categories

| Code | Report language | Sector |
| --- | --- | --- |
| C1 | English | Early childhood education |
| C2 | English | Primary and secondary education |
| C3 | Romanian | Early childhood education |
| C4 | Romanian | Primary and secondary education |

PDFs that cannot be used are moved to `pdfs/artifacts/`: `one-page`, `scans`, `non-compliant`, `unclassified` or `unreadable`.

### Results

Everything is written to `output/`. Each run recalculates the scores and keeps the levels already read with OCR (unless `--force` is used).

| File | Content |
| --- | --- |
| `results_c1.json` … `results_c4.json` | extracted data, one entry per PDF |
| `unidentified_C1.json` … `unidentified_C4.json` | unidentified responses, to be added manually to `feedback_match/` |
| `results_summary.xlsx` | sheets `C1_and_C3` and `C2_and_C4` |

Structure of a result:

```json
{
  "teacher_name": "...",
  "education_sector": "...",
  "self_reflection_started": "dd/mm/yyyy",
  "self_reflection_completed": "dd/mm/yyyy",
  "main_level": "A2",
  "Area 1: Professional Engagement": {
    "level": "B1",
    "subsection": { "1.1": "3/6", "1.2": "2/6" }
  }
}
```

## Extraction method

1. **General data** is read from the text of the first page.
2. **The overall level and the area levels** are read with OCR from pages 2 and 3.
3. **Item scores** are determined using the fragments in `feedback_match/feedback_per_item_C*.json`. Each fragment is searched for only in the response to its own item. A match is accepted only if its score agrees with the gauge drawn next to the response, because the wording of two levels can be similar.

If the JSON has no matching fragment, **the score is left empty** (`""`).

## Limitations

### The fragments in `feedback_match/` are incomplete

SELFIEforTEACHERS does not publish a report containing the responses for every level, item by item. A report shows only the response the teacher chose for each item. A fragment can therefore be collected only when a report with that level turns up, and some JSON values are still empty:

| File | Empty values |
| --- | --- |
| C1 | 33 of 217, all at 5/6 and 6/6 |
| C2 | 19 of 224 |
| C3 | 217 of 217 (structure only) |
| C4 | 19 of 224 |

They are filled in through repeated runs, until all possible responses are covered:

1. Add new reports and run `python classify.py`, then `python extract.py`.
2. Open `output/unidentified_C*.json`. Unidentified responses are grouped by item and score. A `?` score means it has to be read from the PDF.
3. Manually copy a distinctive part of the response into `feedback_match/feedback_per_item_C*.json`, under the same item and score. If a fragment is already there, it does not match the response and must be replaced.
4. Run `python extract.py` again.

### Other limitations

- Scanned reports are not processed.
- Extraction depends on the current layout of SELFIEforTEACHERS reports.

## Personal data

Reports, file names and results contain teachers' names. `.gitignore` excludes `pdfs/`, `output/`, and PDF and Excel files. Do not force-add them to Git, and anonymize the data before sharing it.

## License

The code is released under the [MIT License](LICENSE).

- The text fragments in `feedback_match/` are quoted from SELFIEforTEACHERS reports. They belong to their respective rights holders and are not covered by the MIT License.
- Dependencies keep their own licenses. In particular, PyMuPDF is available under AGPL-3.0 or a commercial license, which matters if you distribute an application that bundles it.

This is an independent project, not affiliated with or endorsed by SELFIEforTEACHERS or the European Commission.
