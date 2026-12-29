#ContractIQ

ContractIQ is my final-year university project. The aim is to develop an AI-powered application that helps users understand legal contracts by identifying important information, risky clauses and possible inconsistencies.

The project is currently in its early development stage. So far, I have implemented PDF text extraction and connected the application to Claude AI to generate simple contract summaries.

#Work Completed

- Created the Python project structure.
- Added a function to extract text from PDF contracts.
- Connected Claude using the Anthropic API.
- Used a `.env` file to store the API key securely.
- Added error handling for common API problems.
- Connected PDF extraction with Claude to generate contract summaries.
- Added automated tests using pytest and mocking.
- Used Git branches and pull requests to manage project changes.

#Development Work

I started by creating the project structure and developing a function to extract text from PDF files using pypdf. After testing the extraction, I connected Claude through the Anthropic API and stored the API key in a `.env` file. I then created a pipeline that takes the extracted contract text and sends it to Claude for summarisation. I also added error handling and automated tests using pytest to check that the functions work correctly. Finally, I tested the application using a sample service agreement and uploaded the changes to GitHub through a feature branch and pull request.

#Technologies Used

- **Python:** Used to develop the application.
- **pypdf:** Helps in extracting text from PDF contracts.
- **Anthropic API:** Used to send contract text to Claude for analysis.
- **python-dotenv:** Helps in loading the API key from the `.env` file.
- **pytest:** Used to test the Python functions.
- **Git and GitHub:** Used to track changes and manage project development.

#How to Run

Install the required packages:

In powershell
python -m pip install -r requirements-dev.txt


Create a `.env` file in the main project folder and add your Anthropic API key:

text:
ANTHROPIC_API_KEY=your_api_key


Run the contract analysis:

powershell:
$env:PYTHONPATH = "src"
python -c "from contractiq.pipeline import analyse_pdf; print(analyse_pdf('data/samples/sample_contract.pdf'))"

Run the automated tests:

powershell:
python -m pytest -v

## Structured risk detection

With src on the Python path, call `contractiq.risks.detect_risks(text)` or
`contractiq.pipeline.detect_pdf_risks(pdf_path)`. Each sends the full text
to Anthropic in a separate paid request. The existing summary functions
remain available independently.

Each RiskReport contains a risks list covering payment, liability, termination,
automatic renewal, confidentiality and indemnity. Each finding includes an
exact quote, explanation, recommendation and severity. Low means minor burden,
medium means material but bounded impact, and high means potentially severe
exposure or immediate loss of essential rights.

Check `report.status` before interpreting `report.risks`. Only findings with
verified evidence appear in that list.

- `complete` means every quote matched, including when the model proposed
  zero findings. This does not establish that the contract is risk-free.
- `partial` means some quotes matched and others were rejected.
- `failed` means all proposed findings were rejected. No conclusion about
  the absence of risk can be drawn.

Each item in `report.rejected_findings` records the one-based finding number
and reason. Its unverified `.finding` is available for explicit inspection
and excluded from default serialization. Avoid logging serialized reports
because verified findings contain contract text.

Malformed, truncated or schema-invalid responses raise `RiskResponseError`.
Plain JSON and a single fenced JSON
block are accepted. Quotes must match consecutive whitespace-delimited words
including punctuation, allowing only whitespace and straight/curly apostrophe
differences. Returned evidence retains the source formatting. Review its relevance and severity
manually.

# Current Limitations

- The application currently works with PDFs containing readable text.
- Scanned PDF support has not been added yet.
- Risk detection accuracy is unmeasured.
- AI-generated summaries may contain mistakes and should not be treated as legal advice.

# Next Steps

Evaluate risk findings against labelled contracts and evaluate inconsistency rules on more contract formats.

## PDF clauses and source references

Inspect the sample locally without an API call (with `src` on the Python path).

```python
from contractiq.extract import extract_pages, join_pages
from contractiq.clauses import segment_clauses

pages = extract_pages("data/samples/sample_contract.pdf")
text = join_pages(pages)
clauses = {c.clause_id: c for c in segment_clauses(pages)}
```

Pages are numbered from 1, including blank pages. Each clause preserves its
source text and lists the pages containing that text. IDs such as `C0001`
follow document order, including any preamble. They are reproducible for
identical extraction and segmentation, and can shift after edits.

For each verified finding from `detect_pdf_risks`, the application computes
`finding.sources` locally. Each candidate has `clause_ids`, `page_numbers` and
zero-based character offsets into the joined text. Use `text[ref.start:ref.end]`
to recover the exact passage. One passage can cross pages or clauses.
If `finding.ambiguous` is true, review all candidates. Their order does
not indicate which occurrence the model meant. Plain-text risk detection
and summarisation retain their existing interfaces.

Segmentation uses line-leading numbering, section headings and blank-line
paragraph breaks. A page break alone does not end a clause. Fragmented
word-per-line layouts rely on explicit numbering. Unusual headings,
headers, footers and multi-column layouts may cause incorrect boundaries.

## Potential cross-clause inconsistencies

Run the deterministic checks locally with `src` on the Python path.
This entry point makes no AI requests.

```python
from contractiq.pipeline import detect_pdf_inconsistencies

for item in detect_pdf_inconsistencies("data/samples/sample_contract.pdf"):
    print(item.category, item.explanation)
    for clause in (item.first, item.second):
        print(clause.clause_id, clause.page_numbers)
        # clause.text contains the original evidence, including PDF line breaks.
```

The sample produces one potential termination notice inconsistency on page 1.
C0004 allows either party to terminate with 30 days of written notice.
C0007 requires at least 60 days from the client. The client falls under
both provisions. C0006 concerns non-renewal and is compared separately.

The rules recognise selected English forms of termination notice, payment
deadlines, automatic renewal (including term lengths and opt-out notice)
and liability caps. They compare like units, party roles and recognised
obligations and triggers. Unsupported qualifications and multi-sentence
provisions are skipped conservatively. You can also pass segmented clauses
directly to `contractiq.inconsistencies.detect_inconsistencies`.

These are potential inconsistencies for review. The rules cannot resolve
precedence, definitions or exceptions elsewhere in a document. They do not
convert currencies or time units. Segmentation errors and unsupported
wording can hide conflicts. An empty list only means no rule matched.

## Local hybrid retrieval and targeted questions

BM25 keyword search runs with the base dependencies. For semantic and
hybrid search install `.venv/bin/python -m pip install -r requirements-retrieval.txt`.
Download [tokenizer.json](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/main/tokenizer.json)
and [model.onnx](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/main/onnx/model.onnx)
into `.venv/models/minilm/`. Inference uses the local CPU. No automatic
downloads occur. Run with `PYTHONPATH=src` and the existing virtual environment.

```python
from contractiq.pipeline import index_pdf, answer_question

index = index_pdf("data/samples/sample_contract.pdf")
question = "How much notice is needed to terminate the agreement?"
for hit in index.search(question, mode="hybrid", k=3):
    print(hit.clause.clause_id, hit.clause.page_numbers, hit.score)

# Optional paid Claude call. Sends the question and selected clauses.
# result = answer_question(index, question, k=3)
# print(result.answer)  # result.context contains the actual retrieved hits
```

- `keyword` uses BM25 with k1=1.5 and b=0.75.
- `semantic` uses mean-pooled all-MiniLM-L6-v2 embeddings and cosine similarity.
  Only the first 256 wordpieces including special tokens are embedded.
- `hybrid` sums 1/(60 + rank) across positive-scoring lists before taking
  the top k. Ties use document order. Scores are relative within a mode,
  not confidence estimates. Clause vectors are cached in memory per index.

In a four-question sample check, hybrid search ranked payment (C0003),
liability (C0005), renewal (C0006) and termination (C0004) first for their
respective questions. C0007 tied C0004 for termination. For “Does the
agreement extend automatically?” semantic search alone ranked C0007 above
C0006. This small check does not establish performance on other contracts.

Retrieval may omit important exceptions or return weak matches. Check model
citations against the returned context. No automated answer verification is
performed. Keep `analyse_pdf` and `detect_pdf_risks` as full-document baselines.

## Offline evaluation

**All labels are synthetic and require human review.** They are provisional
evaluation targets, including the risk severities. They were written before
running the benchmark. See [development contracts](evaluation/dev.json),
[held-out contracts](evaluation/test.json) and the
[saved development run](evaluation/dev-results.json).

With the local retrieval dependencies and model above, run from the repository root:

```sh
PYTHONPATH=src .venv/bin/python -m contractiq.evaluation --split dev --k 3 --output /tmp/contractiq-dev.json
```

The default output is `evaluation/<split>-results.json`. Use a separate output
path to preserve an earlier run. The CLI uses no Claude calls. It records
package versions, platform, SHA-256 hashes of inputs, source and model files,
predictions, full returned rankings and timings. Question numbers are one-based
within each contract. Timings vary by hardware and system load.

### Dataset and scoring

Each contract has six ordered clauses. The runner renders two actual PDF
pages of three numbered clauses each in a temporary directory. It checks
extracted text against the authored clauses before scoring. IDs C0001 through
C0006 refer to document order. Questions search only their own contract.
Each has two direct questions, two paraphrases and one two-clause question.
Eight contracts (40 questions) form development. Four separate contracts
(20 questions) are reserved for a future frozen-system run with `--split test`.
Do not use that split for tuning. The automated suite checks its schema and
IDs only. Risk labels link category, severity and rationale to source clauses.
No model risk predictions are scored in this offline evaluation.

For each query, precision divides relevant top-K hits by K even if fewer
results return. Recall divides those hits by all labelled relevant clauses.
Reciprocal rank is 1 divided by the first relevant rank in the full returned
list, or zero for a miss. Average each measure across questions. At K=3,
perfect retrieval here gives precision 0.40 because most questions have just
one relevant clause. Latency measures one full-ranking search per question
after a warm-up per mode and document, including query embedding where used.
PDF processing, index construction, model loading and initial clause embedding
are excluded. No latency claims are made for production-scale documents.

Inconsistency matches require the same contract, category and unordered pair
of clause IDs. Deduplicate within each document, then sum TP, FP and FN across
documents. Precision = TP/(TP+FP), recall = TP/(TP+FN), and
F1 = 2TP/(2TP+FP+FN). Zero denominators score zero.

### Development results (K=3)

| Search | Precision@3 | Recall@3 | MRR | Mean ms |
|---|---:|---:|---:|---:|
| BM25 | 0.3000 | 0.8000 | 0.7771 | 0.018 |
| Local MiniLM | 0.3833 | 0.9625 | 0.9396 | 2.023 |
| Hybrid RRF | 0.3333 | 0.8875 | 0.8758 | 2.056 |

The deterministic rules found 4 of 5 potential conflicts with zero false
positives (precision 1.00, recall 0.80, F1 0.889). The storage contract's
10-day versus 20-day invoice settlement deadlines were missed. Short,
regularly formatted synthetic contracts offer limited evidence about
performance on real agreements or unseen layouts.
