"""Reproduce the B0–V5 ablation study on public_test."""

import argparse
import csv
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bs4 import BeautifulSoup
from langchain_text_splitters import RecursiveCharacterTextSplitter

import hw4


VERSIONS = ("B0", "V1", "V2", "V3", "V4", "V5")
YEAR_OFFSETS = {"annual_report": (-1, 0), "earnings_call": (0, 1), "research_report": (-1, 2)}
FILLER = set("""
    a about an and announce are as at between by call city company companies compare
    did do does during earn earnings end for forecast fourth from full gave generate
    get give gives guide guidance had has have held high higher hold how in is it its
    large larger made many management million millions more most much of offer
    on or percent programme program project q quarter report reported results review
    s set share shares size spend statement statements than that the their to
    usd value versus vs was were what when where which who will with year
    fiscal january february march april may june july august september october november december
    firm month respectively currently according estimate fy q4 annual research
""".split())
ALIASES = {
    "audited": "audit", "auditor": "audit", "borrow": "borrowing", "debt": "borrowing",
    "ceo": "chief executive officer", "cfo": "chief financial officer",
    "headcount": "employee", "headquartered": "headquarter", "staff": "employee",
    "purchases": "purchase",
}


def build_indexes(corpus):
    splitter = RecursiveCharacterTextSplitter(chunk_size=900, chunk_overlap=120)
    plain = []
    formatted = []
    for filename, html in corpus.items():
        chunks = hw4.chunk_document(filename, html)
        if not chunks:
            raise ValueError(f"No chunks produced for {filename}")
        formatted.extend(chunks)
        text = BeautifulSoup(html, "html.parser").get_text("\n", strip=True)
        plain.extend(splitter.create_documents([text], [chunks[0].metadata]))
    return hw4.build_index(plain), hw4.build_index(formatted)


def global_top_five(index, question):
    chunks, bm25, _ = index
    scores = bm25.get_scores(question.lower().split())
    ranked = sorted(range(len(chunks)), key=lambda position: scores[position], reverse=True)
    return [chunks[position] for position in ranked[:hw4.MAX_RETRIEVED]]


def terms(text):
    words = re.findall(r"[a-z]+", text.lower())
    return {
        term
        for word in words if word not in FILLER
        for term in ALIASES.get(word, word.removesuffix("s") if len(word) > 3 else word).split()
    }


def filtered_versions(index, question):
    chunks, bm25, by_company = index
    parsed = hw4.parse_query(question)
    companies = list(dict.fromkeys(hw4.company_key(name) for name in parsed["companies"]))
    year = parsed["fiscal_year"]
    doc_type = parsed["doc_type"]
    lower, upper = YEAR_OFFSETS[doc_type]

    groups = [by_company.get(company, []) for company in companies] or [range(len(chunks))]
    eligible = []
    for group in groups:
        for position in group:
            metadata = chunks[position].metadata
            fiscal_year = metadata["fiscal_year"]
            if metadata["doc_type"] == doc_type and (
                year is None or fiscal_year is not None and lower <= year - fiscal_year <= upper
            ):
                eligible.append(position)
    candidates = eligible or range(len(chunks))
    year_specific_role = bool(re.search(
        r"\b(?:chief (?:financial|executive) officer|C[EF]O|auditor|audit firm)\b", question, re.I
    ))

    def rank(position, scores):
        exact_year = year is not None and chunks[position].metadata["fiscal_year"] == year
        return year_specific_role and exact_year, scores[position]

    raw_tokens = question.lower().split()
    raw_scores = bm25.get_scores(raw_tokens)
    v2 = sorted(candidates, key=lambda position: rank(position, raw_scores), reverse=True)

    wanted = terms(question)
    for name in parsed["companies"]:
        wanted -= terms(name)
    metric_tokens = [token for token in bm25.idf if terms(token) & wanted]
    metric_scores = bm25.get_scores(metric_tokens or raw_tokens)

    def metric_rank(position):
        return rank(position, metric_scores)

    v3 = sorted(candidates, key=metric_rank, reverse=True)
    v4 = v3[:hw4.MAX_RETRIEVED]
    if len(companies) > 1:
        best_by_company = {}
        for position in v3:
            company = hw4.company_key(chunks[position].metadata["company"])
            if company in companies:
                best_by_company.setdefault(company, position)
        required = list(best_by_company.values())[:hw4.MAX_RETRIEVED]
        remaining = [position for position in v3 if position not in required]
        v4 = sorted((required + remaining)[:hw4.MAX_RETRIEVED], key=metric_rank, reverse=True)

    return tuple([chunks[position] for position in ranked[:hw4.MAX_RETRIEVED]] for ranked in (v2, v3, v4))


def retrieve_all(corpus, questions):
    plain, formatted = build_indexes(corpus)
    runs = {version: {} for version in VERSIONS}
    for qid, question in questions.items():
        v2, v3, v4 = filtered_versions(formatted, question)
        retrieved = (
            global_top_five(plain, question),
            global_top_five(formatted, question),
            v2, v3, v4,
            hw4.retrieve(formatted, question),
        )
        for version, chunks in zip(VERSIONS, retrieved):
            runs[version][qid] = chunks
    return runs


def generate_answers(runs, questions):
    prompts = {}
    jobs = {}
    for version, by_question in runs.items():
        for qid, chunks in by_question.items():
            if chunks:
                question = questions[qid]
                key = (question, hw4.format_context(chunks))
                prompts[version, qid] = key
                jobs.setdefault(key, (question, chunks))

    def answer(job):
        question, chunks = job
        return hw4.generate(question, chunks)

    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = dict(zip(jobs, pool.map(answer, jobs.values())))

    return {
        (version, qid): responses[prompts[version, qid]] if chunks else "NOT_FOUND"
        for version, by_question in runs.items()
        for qid, chunks in by_question.items()
    }


def evaluate(runs, questions, truth, answers):
    answerable = sum(bool(truth[qid]["evidence"]) for qid in questions)
    unanswerable = len(questions) - answerable
    rows = []
    print(f"{'Version':<9}{'Evidence hits':<17}{'End-to-end correct':<23}Direct abstentions")
    for version, by_question in runs.items():
        hits = correct = abstained = 0
        for qid, chunks in by_question.items():
            gold = truth[qid]
            has_evidence = bool(gold["evidence"])
            hit = hw4.retrieval_hit(chunks, gold) if has_evidence else None
            answer = answers[version, qid] if answers is not None else None
            is_correct = hw4.answer_correct(answer, gold) if answer is not None else None
            hits += bool(hit)
            correct += bool(is_correct)
            abstained += not has_evidence and not chunks
            rows.append({
                "version": version,
                "id": qid,
                "question": questions[qid],
                "category": gold["category"],
                "retrieved": ";".join(chunk.metadata["source"] for chunk in chunks),
                "retrieval_hit": hit,
                "abstained": not chunks,
                "answer": answer,
                "correct": is_correct,
                "expected": gold["answer"],
            })

        hit_display = f"{hits}/{answerable}"
        correct_display = f"{correct}/{len(questions)}" if answers is not None else "--"
        print(f"{version:<9}{hit_display:<17}{correct_display:<23}{abstained}/{unanswerable}")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-folder", type=Path, default=Path("public_test"))
    parser.add_argument("--retrieval-only", action="store_true", help="Skip DeepSeek generation.")
    parser.add_argument("--output", type=Path, help="Write per-question results for all versions to a CSV file.")
    args = parser.parse_args()

    corpus = hw4.load_corpus(args.data_folder / "corpus")
    questions = hw4.load_json(args.data_folder / "questions.json")
    truth = hw4.load_json(args.data_folder / "ground_truth.json")
    if not corpus or not questions or not truth or not questions.keys() <= truth.keys():
        parser.error("The data folder must contain a corpus and matching questions.json and ground_truth.json files.")
    if not args.retrieval_only and not os.getenv("DEEPSEEK_API_KEY"):
        parser.error("Set DEEPSEEK_API_KEY for end-to-end scoring or use --retrieval-only.")

    runs = retrieve_all(corpus, questions)
    answers = None if args.retrieval_only else generate_answers(runs, questions)
    rows = evaluate(runs, questions, truth, answers)
    if answers is not None:
        print(f"DeepSeek calls: {hw4.GENERATOR_USAGE.llm_calls}")
    if args.output is not None:
        with args.output.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
