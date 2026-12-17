import multiprocessing as mp
import os
import time

from prover.utils import MODEL_FORMAT
from prover.workers.backends import ScriptedBackend, TransformersBackend


class GeneratorProcess(mp.Process):
    def __init__(self, local_rank, node_rank, model_path, task_queue, request_statuses, lock, args):
        super().__init__()
        self.local_rank = local_rank
        self.node_rank = node_rank
        self.model_path = model_path
        self.task_queue = task_queue
        self.request_statuses = request_statuses
        self.lock = lock
        self.args = args

    def _build_backend(self):
        if self.args.get('scripted_outputs') is not None:
            return ScriptedBackend(self.args.scripted_outputs)

        import torch
        if torch.cuda.is_available():
            device = f'cuda:{self.local_rank}'
        else:
            device = 'mps' if torch.backends.mps.is_available() else 'cpu'
        print(f'Loading {self.model_path} on {device}')
        torch.manual_seed(int(time.time()) % 1000 + (self.node_rank * 8 + self.local_rank) * 1000)
        return TransformersBackend(
            self.model_path, device,
            sampling=dict(max_tokens=self.args.max_tokens, temperature=self.args.temperature, top_p=self.args.top_p),
            quantization=self.args.get('quantization'),
            dtype=self.args.get('dtype', 'float16'),
        )

    def run(self):
        os.environ['LOCAL_RANK'] = str(self.local_rank)
        prompt_func = MODEL_FORMAT[self.args.mode]['prompt']
        output_func = MODEL_FORMAT[self.args.mode]['output']
        backend = self._build_backend()
        while True:
            inputs = self.task_queue.get()
            if inputs is None:  # terminate when receiving None
                break
            outputs = backend.generate([
                ''.join([
                    item.get('_extra_header', str()),
                    prompt_func(item),
                    item.get('_extra_prompt', str()),
                ]) for _, _, item in inputs
            ])
            with self.lock:
                for (_, request_id, _), output in zip(inputs, outputs):
                    self.request_statuses[request_id] = output_func(output)
