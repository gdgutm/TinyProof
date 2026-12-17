"""Text generators used by GeneratorProcess. Built inside the child process: models can't be pickled."""


class ScriptedBackend:
    """Replays fixed outputs in order, then repeats the last one. For tests; needs no model."""

    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.count = 0

    def generate(self, prompts):
        start, self.count = self.count, self.count + len(prompts)
        return [self.outputs[min(start + i, len(self.outputs) - 1)] for i in range(len(prompts))]


class TransformersBackend:
    def __init__(self, model_path, device, sampling, quantization=None, dtype='float16'):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

        kwargs = dict(torch_dtype=getattr(torch, dtype), device_map=device)
        if quantization == '4bit':
            kwargs['quantization_config'] = BitsAndBytesConfig(
                load_in_4bit=True, bnb_4bit_quant_type='nf4', bnb_4bit_compute_dtype=getattr(torch, dtype))
        elif quantization is not None:
            raise ValueError(f'unknown quantization: {quantization}')
        self.tokenizer = AutoTokenizer.from_pretrained(model_path)
        self.model = AutoModelForCausalLM.from_pretrained(model_path, **kwargs).eval()
        self.sampling = sampling

    def generate(self, prompts):
        return generate_new_text(self.model, self.tokenizer, prompts, **self.sampling)


def generate_new_text(model, tokenizer, prompts, max_tokens, temperature=1.0, top_p=1.0):
    """Sample one continuation per prompt and return only the newly generated text."""
    import torch

    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = 'left'  # generation continues from the last position
    inputs = tokenizer(prompts, return_tensors='pt', padding=True).to(model.device)
    sampling = dict(do_sample=True, temperature=temperature, top_p=top_p) if temperature > 0 else dict(do_sample=False)
    with torch.inference_mode():
        outputs = model.generate(
            input_ids=inputs['input_ids'], attention_mask=inputs['attention_mask'],
            max_new_tokens=max_tokens, pad_token_id=tokenizer.pad_token_id, **sampling)
    return tokenizer.batch_decode(outputs[:, inputs['input_ids'].shape[1]:], skip_special_tokens=True)
