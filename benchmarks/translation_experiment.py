"""MT experiment: old vs new term handling and decoding options (text in, text out; STT not involved).
Usage:
  python benchmarks/translation_experiment.py compare --old-glossary OLD.py [--md docs/TRANSLATION_EVAL.md]
  python benchmarks/translation_experiment.py decoding      # repetition_penalty / no_repeat_ngram on the validation set
Only the existing local NLLB model is used. OLD.py = the glossary module before PR #13 (git show HEAD:...)."""
import argparse, importlib.util, json, re, statistics, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import ctranslate2
from tokenizers import Tokenizer
from gamelingua.translation.glossary import preprocess
from gamelingua.translation.postprocess import postprocess, _source_repeats, _longest_source_run

MODEL = ROOT / "models" / "nllb-200-distilled-600M-ct2-int8"
NEG = re.compile(r"지 (?:마|말|않|못)|않|안 |없|못|아니|금지|말아|마\b|마라")

class Mt:
    def __init__(self):
        self.tok = Tokenizer.from_file(str(MODEL / "tokenizer.json"))
        self.tr = ctranslate2.Translator(str(MODEL), device="cpu", compute_type="int8", inter_threads=1, intra_threads=4)
        self.translate("Warm up.")
    def translate(self, text, **kw):
        toks = self.tok.encode(text, add_special_tokens=False).tokens
        t0 = time.perf_counter()
        r = self.tr.translate_batch([["eng_Latn", *toks, "</s>"]], target_prefix=[["kor_Hang"]], beam_size=4,
                                    max_decoding_length=256, **kw)
        dt = time.perf_counter() - t0
        out = [x for x in r[0].hypotheses[0] if x != "kor_Hang"]
        return self.tok.decode([self.tok.token_to_id(x) for x in out]).strip(), dt

def repeated(out, src):
    """Output repeats a word/phrase back to back although the English does not."""
    w = out.split()
    if _source_repeats(src):  # the source repeats: only a runaway run (longer than the source's) counts
        limit, run = _longest_source_run(src) + 1, 1
        for a, b in zip(w, w[1:]):
            run = run + 1 if a == b else 1
            if run > limit:
                return True
        return False
    return any(w[i:i + n] == w[i + n:i + 2 * n] for n in (1, 2, 3, 4) for i in range(len(w) - 2 * n + 1))

def judge(d, out):
    must = [g for g in d.get("must", []) if not any(a in out for a in g)]
    forbid = [f for f in d.get("forbid", []) if f in out]
    return dict(miss=len(must), wrong=len(forbid), neg=bool(d.get("neg")) and not NEG.search(out),
                rep=repeated(out, d["en"]))

def load_sets():
    dev = json.loads((ROOT / "benchmarks" / "translation_eval.json").read_text(encoding="utf-8"))
    for d in dev:
        d["forbid"] = d.get("bad", [])
    val = json.loads((ROOT / "benchmarks" / "translation_validation.json").read_text(encoding="utf-8"))
    return {"dev": dev, "validation": val}

def compare(a):
    spec = importlib.util.spec_from_file_location("old_glossary", a.old_glossary)
    old = importlib.util.module_from_spec(spec); spec.loader.exec_module(old)
    mt = Mt(); sets = load_sets(); rows = []; summary = {}
    for sname, data in sets.items():
        for pipe in ("old", "new"):
            summary[sname, pipe] = dict(miss=0, wrong=0, neg=0, rep=0, lat=[])
        for d in data:
            en = d["en"]
            o_out, o_dt = mt.translate(old.apply_glossary(en))
            p = preprocess(en)
            n_raw, n_dt = mt.translate(p.text)
            n_out = postprocess(n_raw, en, p.tags)
            row = dict(set=sname, id=d["id"], cat=d["cat"], en=en, sent=p.text if p.text != en else "", old=o_out, new=n_out)
            for pipe, out, dt in (("old", o_out, o_dt), ("new", n_out, n_dt)):
                j = judge(d, out); row[pipe + "_j"] = j; s = summary[sname, pipe]
                s["miss"] += j["miss"] > 0; s["wrong"] += j["wrong"] > 0; s["neg"] += j["neg"]; s["rep"] += j["rep"]; s["lat"].append(dt)
            rows.append(row)
    for (sname, pipe), s in summary.items():
        lat = sorted(s["lat"])
        print(f"{sname:10s} {pipe}  must-miss={s['miss']} forbid-hit={s['wrong']} neg-lost={s['neg']} repeat={s['rep']} "
              f"mean={statistics.mean(lat):.2f}s p95={lat[int(len(lat) * .95) - 1]:.2f}s (n={len(lat)})")
    if a.md:
        write_md(Path(a.md), rows, summary)

def write_md(path, rows, summary):
    def flag(j):
        f = [k for k, v in (("누락", j["miss"]), ("오역", j["wrong"]), ("부정손실", j["neg"]), ("반복", j["rep"])) if v]
        return ",".join(f) or "-"
    L = ["# 번역 평가 비교표 (PR #13)", "",
         "자동 판정은 `must`(있어야 할 표현), `forbid`(나오면 안 되는 표현), 부정 표현, 반복만 봅니다. 자연스러움·의미는 **사람 평가** 열에 직접 0~2점으로 채워 주세요.",
         "`전처리`는 모델에 실제로 들어간 영어(변경된 경우만)입니다. `dev`는 규칙을 만들 때 본 문장이라 낙관적이고, `validation`은 규칙 작성 뒤에 처음 돌린 문장입니다.", "",
         "## 요약", "", "| 세트 | 방식 | 문장 수 | 누락 | 오역 | 부정 손실 | 반복 | 평균 지연 | P95 |", "|---|---|---|---|---|---|---|---|---|"]
    for (sname, pipe), s in summary.items():
        lat = sorted(s["lat"])
        L.append(f"| {sname} | {'기존' if pipe == 'old' else '개선'} | {len(lat)} | {s['miss']} | {s['wrong']} | {s['neg']} | {s['rep']} | "
                 f"{statistics.mean(lat):.2f}초 | {lat[int(len(lat) * .95) - 1]:.2f}초 |")
    for sname in ("dev", "validation"):
        L += ["", f"## {sname}", "", "| id | 원문 | 전처리 | 기존 | 개선 | 자동(기존/개선) | 사람 평가 |", "|---|---|---|---|---|---|---|"]
        for r in (r for r in rows if r["set"] == sname):
            c = lambda t: t.replace("|", "\\|")
            L.append(f"| {r['id']} | {c(r['en'])} | {c(r['sent'])} | {c(r['old'])} | {c(r['new'])} | {flag(r['old_j'])} / {flag(r['new_j'])} | |")
    path.write_text("\n".join(L) + "\n", encoding="utf-8")

def decoding(a):
    mt = Mt(); data = load_sets()["validation"]
    cfgs = {"base": {}, "rep1.2": dict(repetition_penalty=1.2), "nr3": dict(no_repeat_ngram_size=3),
            "rep1.2+nr3": dict(repetition_penalty=1.2, no_repeat_ngram_size=3)}
    for name, kw in cfgs.items():
        tot = dict(miss=0, wrong=0, neg=0, rep=0); lat = []; outs = {}
        for d in data:
            p = preprocess(d["en"])
            raw, dt = mt.translate(p.text, **kw); out = raw  # raw model output: isolates the decoder option
            j = judge(d, out); lat.append(dt); outs[d["id"]] = out
            tot["miss"] += j["miss"] > 0; tot["wrong"] += j["wrong"] > 0; tot["neg"] += j["neg"]; tot["rep"] += j["rep"]
        lat.sort()
        print(f"{name:11s} {tot} mean={statistics.mean(lat):.2f}s p95={lat[int(len(lat) * .95) - 1]:.2f}s")
        if a.dump:
            Path(a.dump).parent.mkdir(exist_ok=True)
            with open(a.dump, "a", encoding="utf-8") as f:
                f.write(json.dumps({name: outs}, ensure_ascii=False) + "\n")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("compare"); c.add_argument("--old-glossary", required=True); c.add_argument("--md")
    d = sp.add_parser("decoding"); d.add_argument("--dump")
    a = ap.parse_args(); {"compare": compare, "decoding": decoding}[a.cmd](a)
