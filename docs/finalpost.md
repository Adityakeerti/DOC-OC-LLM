# Building DOC-OC — Engineering a Local VLM for Document AI 🚀

Most document AI demos work perfectly — until they encounter real-world documents.

Colored security watermarks. Bilingual Hindi-English headers. Nested subject hierarchies. Inconsistent column ordering. Scored marks with leading zeros.

My earlier DOC-OC pipeline relied on a conventional cascade: OpenCV preprocessors, YOLO layout detectors, TableTransformer, OCR engines, and hundreds of lines of brittle regular expressions.

It worked on synthetic or clean PDFs, but authentic Indian board marksheets exposed its structural limitations.

I rebuilt DOC-OC around a multimodal vision-language model. One deployment option runs on a laptop GPU with 6 GB of memory. That constraint shaped what I chose to measure.

### Making inference faster

I tested GPU layer offloading, FlashAttention and reasoning controls in llama.cpp. I also tried different image sizes. Lower-resolution images can cost less to process, but a blurred digit matters when it changes a roll number. I now track field errors alongside latency.

### Getting JSON and checking the values

A scan can show a score as 072. A JSON string can preserve those three characters, while a JSON number would need to be written as 72. Roll numbers and subject codes need to stay strings because leading zeros are meaningful.

Schema-constrained decoding helps the model produce a parseable response. It can still copy the wrong row or confuse a parent with the candidate. The benchmark compares both raw and validated data against reviewed annotations and counts missing and extra subjects.

### Reading different board layouts

Some ICSE tables show parent subjects and their component papers. Counting every row twice inflates totals. Some state boards separate practical and internal assessment marks. A blank cell can cause the next number to shift columns. Checking the printed heading and preserving the blank can prevent an incorrect reconstruction.

### Correcting the experiment

An early demonstration included the expected candidate name in the prompt. I replaced that example with fictional names and added a check for overlapping identifiers. Another early script compared the bytes of encoded weights. Those comparisons could not establish which layers to remove.

The original collection contains 37 files, including three exact copies. Only ten have legacy reference annotations. I keep the documents private and report the number of reviewed cases alongside any field scores. More independently labeled pages are needed before making broader claims.

[Code and engineering log](https://github.com/Adityakeerti/DOC-OC-LLM)

#MachineLearning #ComputerVision #VLM #EdgeAI #OpenSource #Python
