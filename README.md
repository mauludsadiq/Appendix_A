# Appendix_A

Appendix_A is a deterministic extractor for economists.

Inputs:
- PDF (figures/charts)
- CSV (datasets)

Output:
- data_inventory.json

No LLM. No OCR. Fixed thresholds.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Example

```bash
python -m appendix_a extract-pdf --pdf /path/to/file.pdf --out results/data_inventory.json
python -m appendix_a extract-csv --csv /path/to/file.csv --out results/data_inventory.json
```
