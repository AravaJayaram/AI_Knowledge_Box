# Eval results

- Sample size: 16 questions (12 answerable, 4 unanswerable) over 8 notes
- Embedding model: `qwen3-embedding:0.6b`
- Answer model: `qwen3.5:9b`
- Judge model: `qwen3.5:9b`
- TOP_K: 5
- MIN_SCORE: 0.5
- Retrieval recall@5: 1.000
- Faithfulness: 1.000 (12/12 judged answers)
- Correct "I don't know" on unanswerable questions: 4/4
- Answerable questions that returned "I don't know": 0

Recall@TOP_K is the mean, over answerable questions, of expected source titles found in the retrieved chunks divided by the number of expected titles.

Faithfulness is the share of judged answerable answers that the LLM judge marked supported. Unanswerable questions are skipped. A small local judge is imperfect; use review.csv to spot-check.

## Top similarity scores

| id | group | top_score | recall | question |
| --- | --- | --- | --- | --- |
| q01 | answerable | 0.8090 | 1.00 | What is the capital of France? |
| q02 | answerable | 0.7929 | 1.00 | What currency does Japan use? |
| q03 | answerable | 0.8207 | 1.00 | At what temperature should green tea be brewed? |
| q04 | answerable | 0.8203 | 1.00 | How often are company laptops replaced? |
| q05 | answerable | 0.6774 | 1.00 | Which city is the seat of France's government? |
| q06 | answerable | 0.7231 | 1.00 | What money is used in Japan? |
| q07 | answerable | 0.8045 | 1.00 | How hot should the water be for green tea? |
| q08 | answerable | 0.7473 | 1.00 | On which days do employees need to be in the office? |
| q09 | answerable | 0.7354 | 1.00 | What is the capital of France, and which museum in that city holds the Mona Lisa? |
| q10 | answerable | 0.6962 | 1.00 | What is Japan's capital, and what is the subway system there called? |
| q11 | answerable | 0.6472 | 1.00 | Which days are office days, and how often are laptops replaced? |
| q12 | answerable | 0.7030 | 1.00 | What is the capital of France, and what is the capital of Japan? |
| q13 | unanswerable | 0.5089 |  | What is the capital of Spain? |
| q14 | unanswerable |  |  | How many moons does Mars have? |
| q15 | unanswerable |  |  | Who wrote Hamlet? |
| q16 | unanswerable |  |  | What is the boiling point of water at sea level? |
