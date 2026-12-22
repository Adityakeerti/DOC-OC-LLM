I rebuilt DOC-OC around a local Vision-Language Model.

Earlier versions of the project relied on a traditional document-extraction pipeline:

→ OpenCV preprocessing and cropping
→ YOLO-based document/region detection
→ Table extraction
→ OCR
→ Regex and rule-based post-processing

It worked, but the pipeline became increasingly brittle as document layouts changed across boards and document formats.

For DOC-OC, I moved the core extraction step to a local VLM running entirely on a consumer GPU.

The goal was simple: reduce latency while making the extraction pipeline more robust across different document layouts.

### What I worked on

**1. Inference optimization**

I experimented with reasoning controls, GPU layer offloading and FlashAttention in llama.cpp. To tell which changes help, I need to compare them on the same pages with warm and cold runs recorded separately.

**2. Constrained structured generation (C++ GBNF)**

A VLM can visually parse a document correctly and still produce an invalid JSON response. For example, a printed mark like 077 needs to be encoded as a string or converted to 77.

I used llama.cpp's schema-constrained generation to limit invalid token choices. A well-formed response still needs review. Swapping candidate and parent names can produce perfectly valid JSON.

**3. Image resolution**

Reducing image size can lower the cost of processing visual tokens. A missing digit in a school identifier can outweigh that saving. I compare identifier matches and individual marks at different resolutions, alongside latency.

**4. Layer profiling**

One experiment needed a correction. My initial script measured similarity between encoded weight bytes. It could not tell me whether any layer was redundant. The new profiler can inspect changes in hidden states for a local model and document image. A pruning decision would need a separate test of what happens after removing a layer.

### What I learned

A document pipeline needs separate measurements for completion, correctly extracted fields and validator changes. Looking at all three makes it easier to see when postprocessing hides a transcription error.

[Project code and engineering notes](https://github.com/Adityakeerti/DOC-OC-LLM)

#MachineLearning #VLM #ComputerVision #EdgeAI #OpenSource
