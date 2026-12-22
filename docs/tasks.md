# DOC-OC v6 engineering tasks

## Pipeline and evaluation

- [x] Separate preprocessing, extraction and validation.
- [x] Add local JSON schema support and checks for arithmetic discrepancies.
- [x] Track completion, warnings, exact field matches, missing rows and extra rows separately.
- [x] Replace identifying prompt examples with fictional examples in the few-shot experiment.
- [x] Distinguish stored-target replay from model inference.
- [ ] Compare prompts on independent, previously unseen layouts and report denominators.
- [ ] Collect reviewed non-passing results and grade-only documents. Synthetic tests alone cannot measure performance on these layouts.

## Dataset and fine-tuning

- [x] Index the 37-file private collection by scan content.
- [x] Move unreviewed targets out of supervised exports and group known duplicate records across splits.
- [ ] Review legacy annotations against printed fields and verify manual person groups.
- [ ] Expand independent training and validation annotations before fitting adapters.
- [ ] Compare adapter and baseline with the same preprocessing and held-out evaluation.

## Runtime and model experiments

- [x] Explore GPU offload, FlashAttention, generation controls and image size.
- [x] Replace encoded-weight byte comparisons with an optional local hidden-state profiler.
- [ ] Measure latencies with warm-up, repetitions, model revision and hardware recorded.
- [ ] Evaluate any proposed layer changes with controlled ablations before drawing conclusions.

## Publication

- [ ] Review staged files for private scans, target values, generated responses, log excerpts and screenshots before publication.
- [ ] Include sample counts and known limitations alongside each published metric.

See [the engineering log](process.md) for historical failure modes.
