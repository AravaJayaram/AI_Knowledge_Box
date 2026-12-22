"""Run retrieval and faithfulness evals against a temporary database."""

from __future__ import annotations

import asyncio
import csv
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.repositories.items import get_item
from app.repositories.sqlite import run_db
from app.services.ingestion import accept_note, process_ingested_item
from app.services.items import prepare_database
from app.services.llm import generate_answer
from app.services.prompt import UNKNOWN_ANSWER, build_messages
from app.services.retriever import RetrievedSource, retrieve_sources
from evals.judge import judge_answer, load_judge_config

_EVAL_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class CorpusNote:
    title: str
    content: str


@dataclass(frozen=True)
class GoldenQuestion:
    id: str
    kind: str
    answerable: bool
    question: str
    expected_answer: str
    expected_sources: list[str]


@dataclass
class QuestionResult:
    golden: GoldenQuestion
    retrieved_titles: list[str]
    retrieved_scores: list[float]
    top_score: float | None
    recall: float | None
    answer: str
    unknown: bool
    judge_supported: bool | None
    unsupported_claims: list[str]
    sources_text: str


def main() -> None:
    asyncio.run(run_evals())


async def run_evals() -> None:
    configure_logging()
    notes = _load_corpus()
    questions = _load_golden()

    # Point the real services at a throwaway DB so the eval never reads or
    # writes the developer inbox. cache_clear is required because settings
    # are loaded once per process.
    with tempfile.TemporaryDirectory(prefix="knowledge-eval-") as tmp:
        os.environ["DB_PATH"] = str(Path(tmp) / "eval.db")
        get_settings.cache_clear()
        await prepare_database()
        await _ingest_corpus(notes)
        results = [await _evaluate_question(question) for question in questions]

    _print_report(results)
    _write_results(results)
    _write_review(results)


async def _ingest_corpus(notes: list[CorpusNote]) -> None:
    for note in notes:
        item_id = await accept_note(note.content, note.title)
        await process_ingested_item(item_id, request_id=f"eval-ingest-{item_id}")
        item = await run_db(get_item, item_id)
        if item is None or item.status != "ready":
            error = item.error if item is not None else "item missing"
            raise RuntimeError(f"Failed to ingest '{note.title}': {error}")


async def _evaluate_question(golden: GoldenQuestion) -> QuestionResult:
    retrieval = await retrieve_sources(golden.question)
    sources = retrieval.sources
    retrieved_titles = [source.title for source in sources]
    retrieved_scores = [source.score for source in sources]
    top_score = retrieved_scores[0] if retrieved_scores else None
    sources_text = _format_sources(sources)

    if not sources:
        answer = UNKNOWN_ANSWER
    else:
        answer = await generate_answer(build_messages(golden.question, sources))

    unknown = answer.strip() == UNKNOWN_ANSWER
    recall = None
    if golden.answerable:
        expected = set(golden.expected_sources)
        found = expected.intersection(retrieved_titles)
        recall = len(found) / len(expected)

    judge_supported = None
    unsupported_claims: list[str] = []
    # Unanswerable questions are scored by the separate "I don't know" count.
    # Judging those answers would mix refusal quality into faithfulness.
    if golden.answerable and not unknown:
        verdict = await judge_answer(sources_text, answer)
        judge_supported = verdict.supported
        unsupported_claims = verdict.unsupported_claims

    return QuestionResult(
        golden=golden,
        retrieved_titles=retrieved_titles,
        retrieved_scores=retrieved_scores,
        top_score=top_score,
        recall=recall,
        answer=answer,
        unknown=unknown,
        judge_supported=judge_supported,
        unsupported_claims=unsupported_claims,
        sources_text=sources_text,
    )


def _load_corpus() -> list[CorpusNote]:
    payload = json.loads((_EVAL_DIR / "corpus.json").read_text(encoding="utf-8"))
    return [CorpusNote(title=row["title"], content=row["content"]) for row in payload]


def _load_golden() -> list[GoldenQuestion]:
    payload = json.loads((_EVAL_DIR / "golden.json").read_text(encoding="utf-8"))
    return [
        GoldenQuestion(
            id=row["id"],
            kind=row["kind"],
            answerable=row["answerable"],
            question=row["question"],
            expected_answer=row["expected_answer"],
            expected_sources=list(row["expected_sources"]),
        )
        for row in payload
    ]


def _format_sources(sources: list[RetrievedSource]) -> str:
    if not sources:
        return "(no sources retrieved)"
    return "\n\n".join(
        f"[{source.n}] title={source.title}\n{source.text}" for source in sources
    )


def _print_report(results: list[QuestionResult]) -> None:
    settings = get_settings()
    judge = load_judge_config()
    answerable = [row for row in results if row.golden.answerable]
    unanswerable = [row for row in results if not row.golden.answerable]
    mean_recall = _mean([row.recall for row in answerable if row.recall is not None])
    judged = [row for row in answerable if row.judge_supported is not None]
    supported = sum(1 for row in judged if row.judge_supported)
    faithfulness = supported / len(judged) if judged else 0.0
    correct_unknown = sum(1 for row in unanswerable if row.unknown)

    print(f"embedding_model={settings.embedding_model}")
    print(f"llm_model={settings.llm_model}")
    print(f"judge_model={judge.model}")
    print(f"top_k={settings.top_k} min_score={settings.min_score}")
    print(f"recall@{settings.top_k}={mean_recall:.3f} n={len(answerable)}")
    print(f"faithfulness={faithfulness:.3f} judged={len(judged)}")
    print(
        "correct_unknown="
        f"{correct_unknown}/{len(unanswerable)} unanswerable"
    )
    print("top similarity scores, answerable:")
    for row in answerable:
        print(f"  {row.golden.id} {row.top_score} {row.golden.question}")
    print("top similarity scores, unanswerable:")
    for row in unanswerable:
        print(f"  {row.golden.id} {row.top_score} {row.golden.question}")


def _write_results(results: list[QuestionResult]) -> None:
    settings = get_settings()
    judge = load_judge_config()
    answerable = [row for row in results if row.golden.answerable]
    unanswerable = [row for row in results if not row.golden.answerable]
    mean_recall = _mean([row.recall for row in answerable if row.recall is not None])
    judged = [row for row in answerable if row.judge_supported is not None]
    supported = sum(1 for row in judged if row.judge_supported)
    faithfulness = supported / len(judged) if judged else 0.0
    correct_unknown = sum(1 for row in unanswerable if row.unknown)
    answerable_unknown = sum(1 for row in answerable if row.unknown)

    lines = [
        "# Eval results",
        "",
        f"- Sample size: {len(results)} questions "
        f"({len(answerable)} answerable, {len(unanswerable)} unanswerable) "
        f"over {len(_load_corpus())} notes",
        f"- Embedding model: `{settings.embedding_model}`",
        f"- Answer model: `{settings.llm_model}`",
        f"- Judge model: `{judge.model}`",
        f"- TOP_K: {settings.top_k}",
        f"- MIN_SCORE: {settings.min_score}",
        f"- Retrieval recall@{settings.top_k}: {mean_recall:.3f}",
        f"- Faithfulness: {faithfulness:.3f} ({supported}/{len(judged)} judged answers)",
        f"- Correct \"I don't know\" on unanswerable questions: "
        f"{correct_unknown}/{len(unanswerable)}",
        f"- Answerable questions that returned \"I don't know\": {answerable_unknown}",
        "",
        "Recall@TOP_K is the mean, over answerable questions, of "
        "expected source titles found in the retrieved chunks divided by "
        "the number of expected titles.",
        "",
        "Faithfulness is the share of judged answerable answers that the "
        "LLM judge marked supported. Unanswerable questions are skipped. "
        "A small local judge is imperfect; use review.csv to spot-check.",
        "",
        "## Top similarity scores",
        "",
        "| id | group | top_score | recall | question |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in results:
        group = "answerable" if row.golden.answerable else "unanswerable"
        recall = "" if row.recall is None else f"{row.recall:.2f}"
        score = "" if row.top_score is None else f"{row.top_score:.4f}"
        question = row.golden.question.replace("|", "\\|")
        lines.append(
            f"| {row.golden.id} | {group} | {score} | {recall} | {question} |"
        )
    lines.append("")
    (_EVAL_DIR / "results.md").write_text("\n".join(lines), encoding="utf-8")


def _write_review(results: list[QuestionResult]) -> None:
    path = _EVAL_DIR / "review.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "id",
                "kind",
                "answerable",
                "question",
                "expected_answer",
                "expected_sources",
                "retrieved_titles",
                "top_score",
                "recall",
                "answer",
                "unknown",
                "judge_supported",
                "unsupported_claims",
                "sources",
            ],
        )
        writer.writeheader()
        for row in results:
            writer.writerow(
                {
                    "id": row.golden.id,
                    "kind": row.golden.kind,
                    "answerable": row.golden.answerable,
                    "question": row.golden.question,
                    "expected_answer": row.golden.expected_answer,
                    "expected_sources": "; ".join(row.golden.expected_sources),
                    "retrieved_titles": "; ".join(row.retrieved_titles),
                    "top_score": "" if row.top_score is None else f"{row.top_score:.4f}",
                    "recall": "" if row.recall is None else f"{row.recall:.2f}",
                    "answer": row.answer,
                    "unknown": row.unknown,
                    "judge_supported": (
                        "" if row.judge_supported is None else row.judge_supported
                    ),
                    "unsupported_claims": json.dumps(row.unsupported_claims),
                    "sources": row.sources_text,
                }
            )


def _mean(values: list[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


if __name__ == "__main__":
    main()
