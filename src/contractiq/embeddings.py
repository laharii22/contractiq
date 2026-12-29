"""Local CPU inference only. Model assets must already be on disk."""
import sys
from pathlib import Path


class MiniLM:
    def __init__(self, directory: Path = Path(sys.prefix) / "models/minilm"):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.no_padding()
        self.tokenizer.enable_truncation(max_length=256)
        self.session = ort.InferenceSession(
            str(directory / "model.onnx"), providers=["CPUExecutionProvider"]
        )

    def __call__(self, text: str) -> list[float]:
        import numpy as np

        tokens = self.tokenizer.encode(text)
        inputs = {
            "input_ids": tokens.ids,
            "attention_mask": tokens.attention_mask,
            "token_type_ids": tokens.type_ids,
        }
        feeds = {i.name: np.array([inputs[i.name]], dtype=np.int64)
                 for i in self.session.get_inputs()}
        hidden = self.session.run(None, feeds)[0][0]
        return hidden.mean(axis=0).tolist()  # Single unpadded sequence
