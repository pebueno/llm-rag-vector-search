"""Ingestion: open IT tenders on PNCP -> edital PDFs -> text -> chunks.

    uv run python ingest.py                 # fetch up to 40 editais, write data/chunks.jsonl
    uv run python ingest.py --limit 10      # smaller run
    uv run python ingest.py --offline       # re-chunk the PDFs already in data/pdf/

Steps (each one idempotent, so a failed run can simply be restarted):
1. List tenders open for proposals (pregão eletrônico) from the PNCP consulta API
   and keep those whose object matches IT keywords.
2. For each, list its files and download the one typed "Edital" (tipoDocumentoId 2).
3. Extract text per page with pypdf; skip scanned PDFs (almost no text).
4. Split pages into overlapping chunks that keep tender metadata and page number.
"""
import argparse
import io
import json
import re
import time
from datetime import date, timedelta
from pathlib import Path

import requests
from pypdf import PdfReader

CONSULTA_URL = "https://pncp.gov.br/api/consulta/v1/contratacoes/proposta"
PNCP_URL = "https://pncp.gov.br/api/pncp/v1"
PREGAO_ELETRONICO = 6
EDITAL_DOCUMENT_TYPE = 2

IT_KEYWORDS = re.compile(
    r"\b(software|sistema[s]? de gest|sistema[s]? informatizad|tecnologia da informa|"
    r"inform[aá]tica|licen[cç]a[s]? de uso|desenvolvimento de sistema|computa[cç]|"
    r"datacenter|data center|nuvem|cloud|rede l[oó]gica|suporte t[eé]cnico)",
    re.IGNORECASE,
)

DATA_DIR = Path("data")
PDF_DIR = DATA_DIR / "pdf"
TENDERS_FILE = DATA_DIR / "tenders.jsonl"
CHUNKS_FILE = DATA_DIR / "chunks.jsonl"

CHUNK_SIZE = 1500
CHUNK_OVERLAP = 300
MIN_TEXT_CHARS = 3000


def get(url, params=None, attempts=6, timeout=60):
    """GET with retries: PNCP answers 429 when paged quickly, and 5xx or timeouts under load."""
    for attempt in range(attempts):
        try:
            response = requests.get(url, params=params, timeout=timeout)
            if response.status_code != 429 and response.status_code < 500:
                response.raise_for_status()
                return response
            wait = float(response.headers.get("Retry-After") or 2 ** (attempt + 1))
        except (requests.ConnectionError, requests.Timeout):
            wait = 2 ** (attempt + 1)
        time.sleep(wait)
    raise RuntimeError(f"PNCP unavailable: {url}")


def open_it_tenders(limit, max_pages=60):
    final_date = (date.today() + timedelta(days=60)).strftime("%Y%m%d")
    found = []
    for page in range(1, max_pages + 1):
        params = {
            "dataFinal": final_date,
            "codigoModalidadeContratacao": PREGAO_ELETRONICO,
            "pagina": page,
            "tamanhoPagina": 50,
        }
        body = get(CONSULTA_URL, params).json()
        for record in body.get("data", []):
            if IT_KEYWORDS.search(record.get("objetoCompra") or ""):
                found.append(tender_metadata(record))
        print(f"page {page}/{body.get('totalPaginas')}: {len(found)} IT tenders so far", flush=True)
        time.sleep(1)
        if len(found) >= limit * 2 or page >= (body.get("totalPaginas") or 0):
            break
    return found


def tender_metadata(record):
    org = record["orgaoEntidade"]
    unit = record.get("unidadeOrgao") or {}
    return {
        "tender_id": f'{org["cnpj"]}-{record["anoCompra"]}-{record["sequencialCompra"]}',
        "cnpj": org["cnpj"],
        "year": record["anoCompra"],
        "seq": record["sequencialCompra"],
        "agency": org.get("razaoSocial"),
        "city": unit.get("municipioNome"),
        "uf": unit.get("ufSigla"),
        "object": record.get("objetoCompra"),
        "estimated_value": record.get("valorTotalEstimado"),
        "proposals_close": record.get("dataEncerramentoProposta"),
        "pncp_url": f'https://pncp.gov.br/app/editais/{org["cnpj"]}/{record["anoCompra"]}/{record["sequencialCompra"]}',
    }


def download_edital(tender):
    path = PDF_DIR / f'{tender["tender_id"]}.pdf'
    if path.exists():
        return path
    response = get(f'{PNCP_URL}/orgaos/{tender["cnpj"]}/compras/{tender["year"]}/{tender["seq"]}/arquivos')
    files = response.json() if response.content.strip() else []  # empty body = no files
    edital = next(
        (f for f in files if f.get("tipoDocumentoId") == EDITAL_DOCUMENT_TYPE and f.get("statusAtivo")),
        None,
    )
    if edital is None:
        return None
    content = get(edital["url"]).content
    if not content.startswith(b"%PDF"):
        return None  # zip or docx: out of scope for this corpus
    path.write_bytes(content)
    return path


def extract_pages(path):
    reader = PdfReader(io.BytesIO(path.read_bytes()))
    pages = []
    for number, page in enumerate(reader.pages, start=1):
        text = re.sub(r"[ \t]+", " ", page.extract_text() or "")
        text = re.sub(r"\n\s*\n+", "\n", text).strip()
        pages.append((number, text))
    return pages


def chunk_pages(tender, pages):
    """Sliding window over the concatenated text; each chunk records its first page."""
    text, starts = "", []
    for number, page_text in pages:
        starts.append((len(text), number))
        text += page_text + "\n"

    def page_at(offset):
        return max(n for start, n in starts if start <= offset)

    chunks = []
    step = CHUNK_SIZE - CHUNK_OVERLAP
    for i, offset in enumerate(range(0, max(len(text) - CHUNK_OVERLAP, 1), step)):
        chunks.append({
            "id": f'{tender["tender_id"]}-{i:04d}',
            "tender_id": tender["tender_id"],
            "agency": tender["agency"],
            "uf": tender["uf"],
            "object": tender["object"],
            "page": page_at(offset),
            "text": text[offset : offset + CHUNK_SIZE],
        })
    return chunks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()

    PDF_DIR.mkdir(parents=True, exist_ok=True)

    if args.offline:
        tenders = [json.loads(line) for line in TENDERS_FILE.open(encoding="utf-8")]
    else:
        tenders = []
        for tender in open_it_tenders(args.limit):
            if len(tenders) == args.limit:
                break
            try:
                path = download_edital(tender)
            except (RuntimeError, requests.RequestException) as error:
                print(f'skip {tender["tender_id"]}: {error}')
                continue
            if path is None:
                continue
            text_chars = sum(len(t) for _, t in extract_pages(path))
            if text_chars < MIN_TEXT_CHARS:
                print(f'skip {tender["tender_id"]}: scanned PDF ({text_chars} chars)')
                continue
            tenders.append(tender)
            print(f'{len(tenders):3d} {tender["tender_id"]} {tender["object"][:70]}', flush=True)
        with TENDERS_FILE.open("w", encoding="utf-8") as f:
            for tender in tenders:
                f.write(json.dumps(tender, ensure_ascii=False) + "\n")

    chunks = []
    for tender in tenders:
        chunks.extend(chunk_pages(tender, extract_pages(PDF_DIR / f'{tender["tender_id"]}.pdf')))
    with CHUNKS_FILE.open("w", encoding="utf-8") as f:
        for chunk in chunks:
            f.write(json.dumps(chunk, ensure_ascii=False) + "\n")
    print(f"{len(tenders)} editais -> {len(chunks)} chunks in {CHUNKS_FILE}")


if __name__ == "__main__":
    main()
