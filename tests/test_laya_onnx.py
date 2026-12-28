"""ONNX-Weg für Laya, mit einem winzigen Laya-Modell aus Zufallsgewichten statt der echten Checkpoints
(die liegen auf Hugging Face). Geprüft wird, was beim Wechsel schiefgehen kann: Export, gleiche Antworten wie
PyTorch, der Router mit der Sprachweiche und dass vega aus bleibt.

Braucht torch, laya, onnx und onnxruntime – fehlt eines davon (wie im CI ohne WITH_LAYA), wird übersprungen."""
import json
import os

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("laya")
pytest.importorskip("onnx")
pytest.importorskip("onnxruntime")
pytest.importorskip("onnxscript")

QUESTIONS = {"topics": {"phil": {"label": "Philosophie", "question": "Is this about philosophy?"},
                        "tech": {"label": "Technik", "question": "Is this about technology?"}},
             "depth": {"question": "How deep is it?", "levels": ["shallow", "medium", "deep"]},
             "penalties": {"promo": {"label": "PR", "question": "Is it advertising?"}}}
TEXTS = ["Source: Blog\nTitle: What is time?\n\nPhilosophers have argued about the nature of time for centuries.",
         "Source: News\nTitle: New chip\n\nA company announced a faster processor for laptops and phones today.",
         "Source: Shop\nTitle: Sale\n\nBuy now, everything is fifty percent off until Sunday."]


@pytest.fixture(scope="module")
def tiny_checkpoint(tmp_path_factory):
    """Ordner wie ein Laya-Checkpoint: rl_agent_config.json, model.safetensors, tokenizer/, encoder/."""
    from laya.common import DecisionModel
    from safetensors.torch import save_file
    from tokenizers import Tokenizer, models, pre_tokenizers, trainers
    from transformers import AutoModel, ModernBertConfig, PreTrainedTokenizerFast

    root = tmp_path_factory.mktemp("tiny-laya")
    special = ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]"]
    tok = Tokenizer(models.WordPiece(unk_token="[UNK]"))
    tok.pre_tokenizer = pre_tokenizers.Whitespace()
    corpus = TEXTS + [json.dumps(QUESTIONS)] + ["yes no shallow medium deep a b c d e f 0 1 2 3"]
    tok.train_from_iterator(corpus, trainers.WordPieceTrainer(vocab_size=400, special_tokens=special))
    fast = PreTrainedTokenizerFast(tokenizer_object=tok, pad_token="[PAD]", unk_token="[UNK]",
                                   cls_token="[CLS]", sep_token="[SEP]", mask_token="[MASK]")
    fast.save_pretrained(root / "tokenizer")
    vocab = len(fast)
    ecfg = ModernBertConfig(vocab_size=vocab, hidden_size=32, num_hidden_layers=2, num_attention_heads=2,
                            intermediate_size=64, max_position_embeddings=1024, global_attn_every_n_layers=1,
                            local_attention=64, pad_token_id=fast.pad_token_id, cls_token_id=fast.cls_token_id,
                            sep_token_id=fast.sep_token_id, bos_token_id=fast.cls_token_id,
                            eos_token_id=fast.sep_token_id)
    ecfg.save_pretrained(root / "encoder")
    torch.manual_seed(0)
    model = DecisionModel(AutoModel.from_config(ecfg, attn_implementation="sdpa"), 2, 1)
    save_file({k: v.contiguous() for k, v in model.state_dict().items()}, str(root / "model.safetensors"))
    (root / "rl_agent_config.json").write_text(json.dumps(
        {"encoder": str(root / "encoder"), "head_layers": 2, "act_costs": {}, "max_len": 256,
         "head_max_len": 128}), encoding="utf-8")
    return root


@pytest.fixture(scope="module")
def exported(tiny_checkpoint):
    from laya.agent import Agent

    from app.vendor import laya_export_onnx as ex
    out = tiny_checkpoint.parent / "onnx" / "english" / "laya.onnx"
    out.parent.mkdir(parents=True)
    agent = Agent(str(tiny_checkpoint), device="cpu")
    ex.export_module(agent.model, str(out))
    ex.verify_batch_dynamic(agent.model, str(out))  # wirft bei Abweichung
    return out


def _questions():
    from app.laya_filter import LayaFilter
    flt = LayaFilter.__new__(LayaFilter)
    flt.spec = QUESTIONS
    return flt, flt._build_questions()


def test_onnx_gives_same_answers_as_pytorch(tiny_checkpoint, exported):
    from laya.agent import Agent
    from laya.onnx_agent import ONNXAgent
    flt, questions = _questions()
    kw = {"batch_size": 2, "max_len": 256, "sort_by_length": True}
    a = Agent(str(tiny_checkpoint), device="cpu").predict_batch(TEXTS, questions, **kw)
    b = ONNXAgent(str(tiny_checkpoint), onnx_path=str(exported)).predict_batch(TEXTS, questions, **kw)
    for ra, rb in zip(a, b):
        fa, fb = flt.features(ra["answers"]), flt.features(rb["answers"])
        assert fa.keys() == fb.keys()
        assert max(abs(fa[k] - fb[k]) for k in fa) < 1e-3
        assert abs(flt.combine_features(fa)[0] - flt.combine_features(fb)[0]) < 0.01


def test_onnx_router_keeps_vega_off_and_finds_files(tiny_checkpoint, exported, monkeypatch):
    from app.laya_onnx import make_router
    monkeypatch.setenv("LAYA_ONNX_DIR", str(exported.parent.parent))
    _, questions = _questions()
    router = make_router(exported.parent.parent, max_loaded=1,
                         models={"english": str(tiny_checkpoint), "multilingual": str(tiny_checkpoint)})
    assert router._vega_spec is None  # vega aus
    res = router.predict_batch([{"state": TEXTS[0], "questions": questions, "model": "english"}])
    assert "topic_phil" in res[0]["answers"]
    with pytest.raises(SystemExit, match="laya-export"):  # multilingual wurde nicht exportiert
        router.predict_batch([{"state": TEXTS[1], "questions": questions, "model": "multilingual"}])


def test_laya_filter_switches_backend(env, tiny_checkpoint, exported, monkeypatch, tmp_path):
    import app.laya_onnx as lo
    qfile = tmp_path / "laya_questions.json"
    qfile.write_text(json.dumps(QUESTIONS), encoding="utf-8")
    monkeypatch.setenv("LAYA_ONNX_DIR", str(exported.parent.parent))
    real = lo.make_router
    monkeypatch.setattr(lo, "make_router", lambda data_dir, **kw: real(
        data_dir, models={"english": str(tiny_checkpoint), "multilingual": str(tiny_checkpoint)}, **kw))
    from app.laya_filter import LayaFilter
    monkeypatch.setenv("LAYA_BACKEND", "onnx")
    flt = LayaFilter(qfile, model="english", max_len=256, batch_size=2)
    assert flt.backend == "onnx"
    item = {"feed": "Blog", "title": "What is time?", "text": TEXTS[0]}
    flt._run_laya([item])
    assert set(item["laya_features"]) >= {"topic_phil", "topic_tech", "depth", "penalty_promo"}
    monkeypatch.setenv("LAYA_BACKEND", "turbo")
    with pytest.raises(SystemExit, match="LAYA_BACKEND"):
        LayaFilter(qfile, model="english")
    os.environ.pop("LAYA_BACKEND", None)


def test_export_stops_early_without_space(settings, monkeypatch):
    import shutil

    from app import laya_onnx
    monkeypatch.setattr(shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(10**12, 10**12 - 10**9, 10**9))
    with pytest.raises(SystemExit, match="Zu wenig Platz"):
        laya_onnx.export(settings, check=0)
