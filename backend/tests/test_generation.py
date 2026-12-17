import pytest

torch = pytest.importorskip('torch')
transformers = pytest.importorskip('transformers')
from tokenizers import Tokenizer, models, pre_tokenizers  # noqa: E402

from prover.workers.backends import generate_new_text  # noqa: E402

WORDS = ['<eos>', '<unk>'] + [f'w{i}' for i in range(30)]


@pytest.fixture(scope='module')
def tiny():
    raw = Tokenizer(models.WordLevel({w: i for i, w in enumerate(WORDS)}, unk_token='<unk>'))
    raw.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer = transformers.PreTrainedTokenizerFast(tokenizer_object=raw, eos_token='<eos>', unk_token='<unk>')
    torch.manual_seed(0)
    model = transformers.LlamaForCausalLM(transformers.LlamaConfig(
        vocab_size=len(WORDS), hidden_size=32, intermediate_size=64, num_hidden_layers=2, num_attention_heads=4,
        bos_token_id=None, eos_token_id=0)).eval()
    return model, tokenizer


def test_returns_only_new_text_and_batching_does_not_change_it(tiny):
    prompts = ['w1 w2 w3 w4 w5 w6', 'w7']  # different lengths, so one is padded
    batch = generate_new_text(*tiny, prompts, max_tokens=8, temperature=0)
    alone = [generate_new_text(*tiny, [p], max_tokens=8, temperature=0)[0] for p in prompts]
    assert batch == alone
    assert all(0 < len(text.split()) <= 8 for text in batch)
    assert not batch[0].startswith(prompts[0])


def test_temperature_samples(tiny):
    torch.manual_seed(0)
    outputs = generate_new_text(*tiny, ['w1 w2'] * 8, max_tokens=8, temperature=1.0)
    assert len(set(outputs)) > 1
