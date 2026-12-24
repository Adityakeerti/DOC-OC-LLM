"""Train a small Gemma 4 language-side adapter against approved local labels."""

import argparse
import json
import math
import random
import re
from pathlib import Path

MODEL_ID = "google/gemma-4-E2B-it"
MODEL_REVISION = "4adf15748de9e1a0097b6274cee9c15836c41c37"
PLE = "model.language_model.embed_tokens_per_layer"
CUDA_MODULES = (
    "lm_head",
    "model.audio_tower",
    "model.embed_audio",
    "model.embed_vision",
    "model.language_model.embed_tokens",
    "model.language_model.layers",
    "model.language_model.norm",
    "model.language_model.per_layer_model_projection",
    "model.language_model.per_layer_projection_norm",
    "model.language_model.rotary_emb",
    "model.vision_tower",
)
TRAINABLE = re.compile(
    r"model\.language_model\.layers\.\d+\.self_attn\.(q_proj|v_proj)"
)
BROAD_TRAINABLE = re.compile(
    r"model\.language_model\.layers\.\d+\.(?:self_attn\.(?:q_proj|k_proj|v_proj|o_proj)|mlp\.(?:gate_proj|up_proj|down_proj))"
)


def load_split(path, split):
    records = []
    with Path(path).open(encoding="utf-8") as rows:
        for line_number, line in enumerate(rows, 1):
            row = json.loads(line)
            if row.get("split") != split or not row.get("group"):
                raise ValueError(f"Missing approved {split} membership on line {line_number}")
            # Totals-only entries have no target for unreviewed tokens in the full schema.
            # Exclude these examples from completion loss rather than teach omissions.
            if row.get("label_scope") != "reviewed_record":
                raise ValueError(f"Unreviewed completion excluded on {split} line {line_number}")
            if not Path(row["image"]).is_file() or not isinstance(row["expected"], dict):
                raise ValueError(f"Invalid approved example on {split} line {line_number}")
            records.append(row)
    if not records or len({row["id"] for row in records}) != len(records):
        raise ValueError(f"Empty {split} split or repeated record")
    return records


def keep_embedding_on_cpu(model):
    """Keep the frozen PLE table on the host and transfer only indexed activations."""
    import torch
    from accelerate.hooks import ModelHook, add_hook_to_module, remove_hook_from_module

    class CpuEmbeddingLookupHook(ModelHook):
        def pre_forward(self, module, input_ids):
            self.output_device = input_ids.device
            return (input_ids.cpu(),), {}

        def post_forward(self, module, output):
            return output.to(self.output_device)

    embedding = model.get_submodule(PLE)
    if hasattr(embedding, "_hf_hook"):
        hook = embedding._hf_hook
        if embedding.weight.is_meta:
            weight = hook.weights_map["weight"]
        else:
            weight = embedding.weight
        remove_hook_from_module(embedding)
    else:
        weight = embedding.weight
    if weight.device.type != "cpu":
        raise RuntimeError("Gemma per-layer embedding weights must be on CPU")
    embedding.weight = torch.nn.Parameter(weight, requires_grad=False)
    embedding.embed_scale = embedding.embed_scale.cpu()
    add_hook_to_module(embedding, CpuEmbeddingLookupHook())


def load_base(model_id=MODEL_ID, revision=MODEL_REVISION):
    """Load the same local CUDA NF4 base for training and matched inference."""
    import torch
    from transformers import AutoModelForMultimodalLM, AutoProcessor, BitsAndBytesConfig

    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise RuntimeError("Training requires a CUDA device with native BF16")
    load_args = {"local_files_only": True}
    if not Path(model_id).is_dir():
        load_args["revision"] = revision
    processor = AutoProcessor.from_pretrained(model_id, **load_args)
    model = AutoModelForMultimodalLM.from_pretrained(
        model_id,
        **load_args,
        dtype=torch.bfloat16,
        attn_implementation={"": "sdpa", "audio_config": "eager"},
        device_map={**dict.fromkeys(CUDA_MODULES, 0), PLE: "cpu"},
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16,
            llm_int8_enable_fp32_cpu_offload=True,
        ),
    )
    keep_embedding_on_cpu(model)
    model.requires_grad_(False)
    return model, processor


def reviewed_completion(expected, schema):
    """Serialize the schema and return spans whose values lack review."""
    from io import StringIO

    target = StringIO()
    unreviewed = []

    def write(value, node):
        if "properties" in node:
            if not isinstance(value, dict) or value.keys() - node["properties"].keys():
                raise ValueError("Unexpected object fields in reviewed completion")
            target.write("{")
            for index, (key, child) in enumerate(node["properties"].items()):
                if index:
                    target.write(",")
                target.write(json.dumps(key) + ":")
                if key in value:
                    write(value[key], child)
                elif child["type"] == ["string", "null"]:
                    start = target.tell()
                    target.write("null")
                    unreviewed.append((start, target.tell()))
                else:
                    raise ValueError("Missing reviewed structure in completion")
            target.write("}")
        elif node["type"] == "array":
            if not isinstance(value, list):
                raise ValueError("Invalid subject rows in reviewed completion")
            target.write("[")
            for index, subject in enumerate(value):
                if index:
                    target.write(",")
                write(subject, node["items"])
            target.write("]")
        else:
            if type(value) in (int, float):
                value = str(value)
            if value is not None and not isinstance(value, str):
                raise ValueError("Invalid scalar in reviewed completion")
            target.write(json.dumps(value, ensure_ascii=False))

    write(expected, schema)
    return target.getvalue(), unreviewed


def completion_batch(processor, row):
    from pipeline.preprocess import prepare
    from training.marksheet_format import MARKSHEET_SCHEMA, marksheet_messages

    with prepare(row["image"]) as image:
        messages = marksheet_messages(image)
        return tokenize_completion(processor, messages, row["expected"], MARKSHEET_SCHEMA)


def tokenize_completion(processor, messages, expected, schema):
    import torch

    target, unreviewed = reviewed_completion(expected, schema)
    template_args = dict(
        tokenize=True, return_dict=True, return_tensors="pt", enable_thinking=False
    )
    prefix = processor.apply_chat_template(
        messages, add_generation_prompt=True, **template_args
    )
    messages.append(
        {"role": "assistant", "content": [{"type": "text", "text": target}]}
    )
    batch = processor.apply_chat_template(messages, **template_args)
    width = prefix["input_ids"].shape[-1]
    if batch["input_ids"].shape[-1] <= width or not torch.equal(
        prefix["input_ids"], batch["input_ids"][:, :width]
    ):
        raise ValueError("Gemma template did not preserve the image/prompt prefix")
    labels = batch["input_ids"][:, width:].clone()
    if unreviewed:
        # Image placeholder expansion changes prefix length. Verify the text-only
        # tokenizer's offset mapping aligns with the actual multimodal suffix.
        rendered = processor.apply_chat_template(messages, tokenize=False, enable_thinking=False)
        target_start = rendered.rindex(target)
        encoded = processor.tokenizer(
            rendered, return_offsets_mapping=True, add_special_tokens=False
        )
        length = labels.shape[-1]
        if encoded["input_ids"][-length:] != labels[0].tolist():
            raise ValueError("Cannot align reviewed target spans to multimodal tokens")
        for index, (first, last) in enumerate(encoded["offset_mapping"][-length:]):
            if any(first < target_start + end and last > target_start + start for start, end in unreviewed):
                labels[0, index] = -100
    return batch, labels, width


def add_adapter(model, rank, target="attention"):
    from peft import LoraConfig, get_peft_model

    # Keep frozen weights in BF16 or NF4. The generic k-bit helper upcasts
    # all unquantized weights including the very large embedding tables.
    model.activation_checkpointing_enable(
        activation_checkpointing_kwargs={"use_reentrant": False}
    )
    target_pattern = {"attention": TRAINABLE, "broad": BROAD_TRAINABLE}[target]
    target_modules = [
        name for name, _ in model.named_modules() if target_pattern.fullmatch(name)
    ]
    if not target_modules:
        raise ValueError("Gemma language-side attention projections were not found")
    if target == "broad" and not any(".mlp." in name for name in target_modules):
        raise ValueError("Gemma language-side MLP projections were not found")
    adapter = get_peft_model(
        model,
        LoraConfig(
            r=rank, lora_alpha=2 * rank, target_modules=target_modules, bias="none",
        ),
    )
    trainable = [name for name, parameter in adapter.named_parameters() if parameter.requires_grad]
    if not trainable or any(
        not target_pattern.fullmatch(name.removeprefix("base_model.model.").split(".lora_")[0])
        or ".lora_" not in name
        for name in trainable
    ):
        raise ValueError("Unexpected trainable parameter outside language-side LoRA")
    return adapter


def load_adapter(model, adapter_path):
    """Load language LoRA weights without replacing the frozen PLE lookup hook."""
    from peft import PeftModel

    placements = model.hf_device_map
    # PEFT otherwise removes all Accelerate hooks and rediscovers placement,
    # which pages the 4.375 GiB frozen table back to CUDA.
    del model.hf_device_map
    try:
        return PeftModel.from_pretrained(
            model, adapter_path, local_files_only=True, strict_adapter_check="error"
        )
    finally:
        model.hf_device_map = placements


def completion_loss(model, batch, target, width):
    from torch.nn import functional as F
    from torch.utils.checkpoint import checkpoint

    base = model.get_base_model()
    # Frozen vocabulary projection is large. Only score logits predicting the
    # reviewed completion, in blocks rematerialized during backward.
    hidden = base.model(**batch, use_cache=False).last_hidden_state[:, width - 1 : -1]
    softcap = base.config.text_config.final_logit_softcapping

    def block_loss(states, token_ids):
        logits = base.lm_head(states)
        if softcap is not None:
            logits = (logits / softcap).tanh() * softcap
        return F.cross_entropy(
            logits.flatten(0, 1).float(), token_ids.flatten(), reduction="sum"
        )

    return sum(
        checkpoint(block_loss, states, tokens, use_reentrant=False)
        for states, tokens in zip(hidden.split(32, dim=1), target.split(32, dim=1), strict=True)
    ) / target.ne(-100).sum()


def cuda_stats(phase):
    import torch

    scale = 2**20
    torch.cuda.synchronize()
    free, total = torch.cuda.mem_get_info()
    print(json.dumps({
        "phase": phase,
        "device_total_mib": round(total / scale, 1),
        "device_free_mib": round(free / scale, 1),
        "peak_allocated_mib": round(torch.cuda.max_memory_allocated() / scale, 1),
        "peak_reserved_mib": round(torch.cuda.max_memory_reserved() / scale, 1),
    }), flush=True)


def train(args, records):
    import torch

    torch.manual_seed(args.seed)
    randomizer = random.Random(args.seed)
    phase = "load_base"
    try:
        cuda_stats("before_load")
        base, processor = load_base(args.model, args.revision)
        cuda_stats("loaded_base")
        phase = "add_adapter"
        model = add_adapter(base, args.rank)
        model.train()
        # Keep frozen encoders in evaluation mode after switching the adapter to train.
        base.model.vision_tower.eval()
        if base.model.audio_tower is not None:
            base.model.audio_tower.eval()
        parameters = [parameter for parameter in model.parameters() if parameter.requires_grad]
        optimizer = torch.optim.AdamW(parameters, lr=args.learning_rate)
        print(json.dumps({"trainable_parameters": sum(p.numel() for p in parameters)}), flush=True)
        cuda_stats("loaded_adapter")
        step = 0
        if args.probe:
            phase = "probe_batch_selection"
            probe_batch = max(
                (completion_batch(processor, row) for row in records),
                key=lambda example: example[0]["input_ids"].numel(),
            )

        for epoch in range(1, args.epochs + 1):
            order = records.copy()
            randomizer.shuffle(order)
            for row in order:
                torch.cuda.reset_peak_memory_stats()
                phase = "batch"
                batch, target, width = probe_batch if args.probe else completion_batch(processor, row)
                batch = batch.to(device="cuda", dtype=torch.bfloat16)
                target = target.to("cuda")
                optimizer.zero_grad(set_to_none=True)
                phase = "forward"
                loss = completion_loss(model, batch, target, width)
                value = loss.item()
                if not math.isfinite(value):
                    raise RuntimeError("Non-finite completion loss")
                phase = "backward"
                loss.backward()
                phase = "optimizer"
                optimizer.step()
                step += 1
                print(json.dumps({
                    "epoch": epoch, "step": step, "loss": value,
                    "input_tokens": batch["input_ids"].numel(), "prompt_tokens": width,
                }), flush=True)
                cuda_stats("completed_step")
                del batch, target, loss
                if args.probe:
                    return
            phase = "save_adapter"
            model.save_pretrained(args.output / f"epoch-{epoch}", safe_serialization=True)
    except torch.cuda.OutOfMemoryError:
        cuda_stats(f"out_of_memory_{phase}")
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path, required=True)
    parser.add_argument("--validation", type=Path, required=True)
    parser.add_argument("--model", default=MODEL_ID, help="Local checkpoint directory or cached HF identifier")
    parser.add_argument("--revision", default=MODEL_REVISION)
    parser.add_argument("--output", type=Path, default=Path("training/data/gemma-adapters"))
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--rank", type=int, default=4)
    parser.add_argument("--learning-rate", type=float, default=2e-4)
    parser.add_argument("--seed", type=int, default=4050)
    parser.add_argument("--probe", action="store_true", help="Run one optimizer step and save no adapter")
    parser.add_argument("--check-splits", action="store_true")
    args = parser.parse_args(argv)
    if args.epochs < 1 or args.rank < 1 or not math.isfinite(args.learning_rate) or args.learning_rate <= 0:
        parser.error("epochs, rank, and learning rate must be positive")

    records = load_split(args.train, "train")
    validation = load_split(args.validation, "validation")
    if {r["group"] for r in records} & {r["group"] for r in validation}:
        parser.error("train and validation groups overlap")
    if {r["id"] for r in records} & {r["id"] for r in validation}:
        parser.error("train and validation records overlap")
    if not args.probe and not args.check_splits:
        if not args.output.resolve().is_relative_to(Path("training/data").resolve()):
            parser.error("adapter output must stay under ignored training/data")
        if args.output.exists():
            parser.error("adapter output directory already exists")
    print(json.dumps({"train_records": len(records), "validation_records": len(validation)}), flush=True)
    if not args.check_splits:
        train(args, records)


if __name__ == "__main__":
    main()
