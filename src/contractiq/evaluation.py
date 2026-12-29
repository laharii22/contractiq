"""Offline synthetic benchmark. Run with python -m contractiq.evaluation."""
import argparse
import hashlib
import json
import platform
import sys
from importlib.metadata import version
from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from contractiq.embeddings import MiniLM
from contractiq.pipeline import detect_pdf_inconsistencies, index_pdf

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "evaluation"
MODES = ("keyword", "semantic", "hybrid")


def render_pdf(contract, path):
    """Write six short numbered provisions to two real PDF pages."""
    writer = PdfWriter()
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
        NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
    })
    for offset in (0, 3):
        page = writer.add_blank_page(width=792, height=612)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
        })
        commands = ["BT /F1 10 Tf 40 550 Td 40 TL"]
        for i, text in enumerate(contract["clauses"][offset:offset + 3], offset + 1):
            encoded = f"{i}. {text}".encode("cp1252").hex()
            commands.append(f"<{encoded}> Tj T*")
        stream = DecodedStreamObject()
        stream.set_data((" ".join(commands) + " ET").encode("ascii"))
        page.replace_contents(stream)
    writer.write(path)


def retrieval_metrics(ranking, relevant, k):
    expected = set(relevant)
    hits = len(expected.intersection(ranking[:k]))
    rr = next((1 / rank for rank, cid in enumerate(ranking, 1) if cid in expected), 0)
    return {"precision": hits / k, "recall": hits / len(expected), "rr": rr}


def conflict_counts(actual, expected):
    def pairs(items):
        return {(category, *sorted((left, right))) for category, left, right in items}
    a, e = pairs(actual), pairs(expected)
    return {"tp": len(a & e), "fp": len(a - e), "fn": len(e - a)}


def conflict_metrics(counts):
    tp, fp, fn = (sum(c[key] for c in counts) for key in ("tp", "fp", "fn"))
    return dict(tp=tp, fp=fp, fn=fn, precision=tp / (tp + fp or 1),
                recall=tp / (tp + fn or 1), f1=2 * tp / (2 * tp + fp + fn or 1))


def evaluate(contracts, embed, folder, k=3):
    searches, conflicts = [], []
    for contract in contracts:
        name = contract["id"]
        path = folder / f"{name}.pdf"
        render_pdf(contract, path)
        index = index_pdf(str(path), embed)
        original = [f"{i}. {text}" for i, text in enumerate(contract["clauses"], 1)]
        if [c.text for c in index.clauses] != original:
            raise ValueError(f"Clause alignment failed for {name}")
        detected = detect_pdf_inconsistencies(str(path))
        actual = [[f.category, f.first.clause_id, f.second.clause_id] for f in detected]
        conflicts.append(dict(contract=name, predicted=actual,
                              **conflict_counts(actual, contract["conflicts"])))
        for mode in MODES:
            index.search("warmup", mode=mode)
            for number, q in enumerate(contract["questions"], 1):
                start = perf_counter_ns()
                hits = index.search(q["question"], mode=mode, k=len(index.clauses))
                elapsed = (perf_counter_ns() - start) / 1e6
                ranking = [hit.clause.clause_id for hit in hits]
                searches.append(dict(contract=name, question=number, kind=q["kind"],
                                     mode=mode, ranking=ranking, ms=elapsed,
                                     **retrieval_metrics(ranking, q["relevant"], k)))
    summary = {}
    for mode in MODES:
        rows = [row for row in searches if row["mode"] == mode]
        summary[mode] = dict(precision_at_k=mean(r["precision"] for r in rows),
                             recall_at_k=mean(r["recall"] for r in rows),
                             mrr=mean(r["rr"] for r in rows),
                             mean_ms=mean(r["ms"] for r in rows),
                             median_ms=median(r["ms"] for r in rows))
    return dict(k=k, retrieval=summary, inconsistency=conflict_metrics(conflicts),
                conflicts=conflicts, searches=searches)


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.k < 1:
        parser.error("K must be positive")
    dataset = DATA / f"{args.split}.json"
    data = json.loads(dataset.read_text())
    model = Path(sys.prefix) / "models/minilm"
    with TemporaryDirectory() as temp:
        results = evaluate(data["contracts"], MiniLM(model), Path(temp), args.k)
    results.update(split=args.split, label_status=data["label_status"],
                   python=platform.python_version(), platform=platform.platform(),
                   packages={p: version(p) for p in ("numpy", "onnxruntime", "tokenizers", "pypdf")},
                   model="sentence-transformers/all-MiniLM-L6-v2",
                   sha256={p.name: digest(p) for p in [
                       dataset, model / "model.onnx", model / "tokenizer.json",
                       *sorted(Path(__file__).parent.glob("*.py"))]})
    output = args.output or DATA / f"{args.split}-results.json"
    output.write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps({key: results[key] for key in ("k", "retrieval", "inconsistency")}, indent=2))


if __name__ == "__main__":
    main()
