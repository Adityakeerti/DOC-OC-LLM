# DOC-OC v6 engineering log

This log summarizes historical experiments. The original examples contained private student records. Their identifying details and scores have been removed. The old runs used changing prompts and labels, so the notes below describe failure modes and design choices only.

## Entries 001–002 · Candidate and parent names

Early Gemma and UI-TARS trials exposed two separate problems. Some responses placed a parent in the candidate field. Others emitted padded marks as invalid JSON numbers.

A few-shot experiment repeated the expected candidate's name in the prompt. A match on that scan could have come from copying the prompt. The revised experiment checks for overlapping identifiers, uses fictional examples and compares both prompts on the same reviewed test documents. See [the prompt evaluation guide](prompt.md).

## Entries 003–007 · Inference and decoding

Resolution trials included long-edge limits of 800, 1024, 1200 and 1600 pixels. Smaller images can save visual tokens while obscuring digits. Measure the effect on identifiers and individual marks for each layout. Compare warm and cold latency separately.

The team tried GPU offloading, reasoning controls and constrained JSON generation in llama.cpp. The historical timing samples changed more than one setting at once. A controlled benchmark needs the model revision, image size, context limit, hardware, decoding settings and number of repetitions.

The server can use a JSON schema to restrict syntax. A valid response can still contain the wrong name, switch columns or include a subtotal twice. Count invalid and incomplete responses alongside field errors.

## Entry 008 · Supervised data

The initial JSONL conversion mixed model predictions with reviewed targets. Exact copies and pages from a single student could fall into different splits. The revised [dataset workflow](../dataset/README.md) keeps unreviewed documents out of supervised exports and groups known duplicates and identities. Verify the groups before fitting an adapter.

## Entries 009–010 · Layer profiling

The original profiler computed cosine similarity on bytes of encoded GGUF weights. Its angle was divided by π while the table labeled it in radians. Neither that value nor the position of its maximum supports pruning any block.

The replacement profiler can compare consecutive hidden states at the last prompt token on local marksheet inputs. The final state may include the model's output normalization. These measurements describe representation changes. Any proposed layer removal still needs an independent comparison of field scores, latency and memory.

## Entry 011 · Review interface

A split view put the scanned page beside candidate details, subjects, totals, warnings and JSON. Side-by-side review helps detect errors that pass arithmetic checks. Keep screenshots, logs and exported records private.

## Entries 012–013 · Schema coverage and project structure

An early schema allowed the backend to omit parent, school and birth-date fields. Prompt and schema revisions added guidance for bilingual labels such as “Father's / Guardian's Name”. Missing values need an explicit representation. A required key can carry null when the image is unreadable.

Another recurring issue was a subject code read as a mark. Keep codes as strings and associate marks with printed column headers. Pipeline, API, benchmark and training modules are separate so each can be tested against the same field contract.

## Entry 014 · Printed columns

| Observed problem | Regression check |
|---|---|
| A padded mark becomes zero during constrained decoding | Accept quoted digit strings in model output and convert only numeric marks. |
| Practical and internal assessment drift across blank cells | Keep distinct IA and PR fields for separate columns and preserve blanks. |
| A low-resolution scan drops an interior zero | Compare the complete identifier against the page, including leading zeros. |
| A parent is misread in a bilingual certification sentence | Check the role attached to each phrase and flag duplicated parent names. |

## Entry 015 · Subject hierarchy and arithmetic

ICSE statements may show a parent row and indented components. Summing both inflates the aggregate. Read the printed parent result, check number words where present, and keep independently listed ISC subjects separate.

An early practical-mark ceiling discarded valid marks above 50. Maximum marks and grading rules vary by subject. Surface inconsistencies for review and preserve the printed values. Keep any calculated aggregate distinct from the printed result.

Historical runs also exposed date transcription errors and inconsistent handling of honorifics with and without a period. Exercise these cases with fictional examples. A passing parser and a plausible sum provide limited evidence about identity fields.
