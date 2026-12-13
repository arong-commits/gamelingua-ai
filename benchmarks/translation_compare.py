"""NLLB vs OPUS-MT comparison (text in, text out; STT not involved).
Run inside the separate conversion venv (needs sentencepiece, psutil):
  models/convert-venv/Scripts/python.exe benchmarks/translation_compare.py run --model nllb --out nllb.json --old-glossary OLD.py
  models/convert-venv/Scripts/python.exe benchmarks/translation_compare.py run --model opus --out opus.json --old-glossary OLD.py
  models/convert-venv/Scripts/python.exe benchmarks/translation_compare.py report nllb.json opus.json docs/TRANSLATION_COMPARE.md
Modes per model: none (no glossary), old (glossary before PR #13), new (context-aware glossary + post-processing).
One process per model, so RSS and CPU time belong to that model only."""
import argparse, importlib.util, json, re, statistics, sys, time
from collections import Counter
from pathlib import Path
import psutil
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "benchmarks"))
import ctranslate2, sentencepiece as spm
from tokenizers import Tokenizer
from gamelingua.translation.glossary import preprocess
from gamelingua.translation.postprocess import postprocess
from translation_experiment import judge, load_sets

NLLB = ROOT / "models" / "nllb-200-distilled-600M-ct2-int8"
OPUS = ROOT / "models" / "opus-mt-tc-big-en-ko-ct2-int8"
OPUS_HF = ROOT / "models" / "opus-mt-tc-big-en-ko-hf"
THREADS = 4

def make_nllb():
    tok = Tokenizer.from_file(str(NLLB / "tokenizer.json"))
    tr = ctranslate2.Translator(str(NLLB), device="cpu", compute_type="int8", inter_threads=1, intra_threads=THREADS)
    def run(text):
        toks = tok.encode(text, add_special_tokens=False).tokens
        r = tr.translate_batch([["eng_Latn", *toks, "</s>"]], target_prefix=[["kor_Hang"]], beam_size=4, max_decoding_length=256)
        out = [x for x in r[0].hypotheses[0] if x != "kor_Hang"]
        return tok.decode([tok.token_to_id(x) for x in out]).strip()
    return run

def make_opus():
    # The repo's vocab.json only matches target.spm, so the HF tokenizer gives <unk> for source words.
    # Source ids come from source.spm; CT2 token strings are looked up by id in shared_vocabulary.json.
    vocab = json.loads((OPUS / "shared_vocabulary.json").read_text(encoding="utf-8"))
    index = {t: i for i, t in enumerate(vocab)}
    sp = spm.SentencePieceProcessor(); sp.load(str(OPUS / "source.spm"))
    tp = spm.SentencePieceProcessor(); tp.load(str(OPUS / "target.spm"))
    tr = ctranslate2.Translator(str(OPUS), device="cpu", compute_type="int8", inter_threads=1, intra_threads=THREADS)
    def run(text):
        src = [vocab[i] for i in sp.encode(text)] + [vocab[2]]  # id 2 = </s>
        hyp = tr.translate_batch([src], beam_size=4, max_decoding_length=256)[0].hypotheses[0]
        return tp.decode([index[t] for t in hyp if t in index and index[t] not in (0, 2)])
    return run

def lost_info(raw, final):
    """Information lost by post-processing: digits/letters that vanished, or a large shrink."""
    key = lambda t: Counter(re.findall(r"\d+|(?<![A-Za-z])[A-C](?![A-Za-z])", t))
    gone = key(raw) - key(final)
    shrink = len(raw) >= 10 and len(final) < 0.6 * len(raw)
    return bool(gone) or shrink

def run(a):
    spec = importlib.util.spec_from_file_location("old_glossary", a.old_glossary)
    old = importlib.util.module_from_spec(spec); spec.loader.exec_module(old)
    proc = psutil.Process()
    translate = {"nllb": make_nllb, "opus": make_opus}[a.model]()
    translate("Warm up.")
    rss_loaded = proc.memory_info().rss
    sets = load_sets()
    sets["holdout"] = json.loads((ROOT / "benchmarks" / "translation_holdout.json").read_text(encoding="utf-8"))
    res = {"model": a.model, "rss_loaded_mb": rss_loaded / 2**20, "rows": [], "modes": {}}
    for mode in ("none", "old", "new"):
        cpu0, wall0, lat = sum(proc.cpu_times()[:2]), time.perf_counter(), []
        for sname, data in sets.items():
            for d in data:
                en = d["en"]
                if mode == "none": sent, tags = en, set()
                elif mode == "old": sent, tags = old.apply_glossary(en), set()
                else:
                    p = preprocess(en, protect_names=(a.model == 'nllb')); sent, tags = p.text, p.tags
                t0 = time.perf_counter(); raw = translate(sent); lat.append(time.perf_counter() - t0)
                final = postprocess(raw, en, tags) if mode == "new" else raw
                j = judge(d, final); j["lost"] = mode == "new" and lost_info(raw, final)
                res["rows"].append(dict(mode=mode, set=sname, id=d["id"], cat=d["cat"], en=en, sent=sent if sent != en else "",
                                        raw=raw, out=final, lat=lat[-1], j=j))
        wall, cpu = time.perf_counter() - wall0, sum(proc.cpu_times()[:2]) - cpu0
        lat.sort()
        res["modes"][mode] = dict(n=len(lat), mean=statistics.mean(lat), p95=lat[int(len(lat) * .95) - 1], max=lat[-1],
                                  cpu_pct=100 * cpu / wall, cpu_s=cpu)
    mi = proc.memory_info()
    res["rss_end_mb"] = mi.rss / 2**20
    res["peak_mb"] = getattr(mi, "peak_wset", mi.rss) / 2**20
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for m, s in res["modes"].items():
        print(a.model, m, {k: round(v, 2) for k, v in s.items()})
    print("RSS loaded %.0fMB end %.0fMB peak %.0fMB" % (res["rss_loaded_mb"], res["rss_end_mb"], res["peak_mb"]))

def agg(rows, mode, sets=None):
    sel = [r for r in rows if r["mode"] == mode and (sets is None or r["set"] in sets)]
    return dict(n=len(sel), miss=sum(r["j"]["miss"] > 0 for r in sel), wrong=sum(r["j"]["wrong"] > 0 for r in sel),
                neg=sum(r["j"]["neg"] for r in sel), rep=sum(r["j"]["rep"] for r in sel), lost=sum(r["j"]["lost"] for r in sel))

def report(a):
    R = {m: json.loads(Path(p).read_text(encoding="utf-8")) for m, p in (("nllb", a.nllb), ("opus", a.opus))}
    c = lambda t: t.replace("|", "\\|").replace("\n", " ")
    L = ["# NLLB vs OPUS-MT 비교 (PR #13 추가 실험)", "",
         "실측: 같은 문장, beam 4, int8, CPU 4스레드, 모델마다 별도 프로세스 1회 실행. 추정·미검증은 따로 표시했습니다.",
         "`none`=용어 처리 없음, `old`=PR #13 이전 glossary, `new`=문맥 기반 glossary+후처리. `lost`=후처리로 숫자·사이트 글자가 사라졌거나 출력이 40% 넘게 줄어든 문장(`new`만).",
         "자동 지표는 `must`/`forbid`/부정어/반복만 봅니다. 의미와 자연스러움은 아래 표의 **사람 평가** 열로 판단하세요.", "",
         "## 자원 (실측)", "", "| 모델 | 로드 후 RSS | 종료 시 RSS | 최대 RSS | 모델 디스크 |", "|---|---|---|---|---|"]
    disk = {"nllb": "약 600MB(기존)", "opus": "212MB(변환 결과, int8)"}
    for m in ("nllb", "opus"):
        r = R[m]; L.append(f"| {m} | {r['rss_loaded_mb']:.0f}MB | {r['rss_end_mb']:.0f}MB | {r['peak_mb']:.0f}MB | {disk[m]} |")
    L += ["", "## 지연·CPU (실측, 전체 문장 합산)", "", "| 모델 | 방식 | 문장 수 | 평균 | P95 | 최대 | CPU 사용률(코어 합, %) | CPU 시간 |", "|---|---|---|---|---|---|---|---|"]
    for m in ("nllb", "opus"):
        for mode, s in R[m]["modes"].items():
            L.append(f"| {m} | {mode} | {s['n']} | {s['mean']:.2f}초 | {s['p95']:.2f}초 | {s['max']:.2f}초 | {s['cpu_pct']:.0f} | {s['cpu_s']:.1f}초 |")
    names = [("dev", ["dev"]), ("validation", ["validation"]), ("holdout(미사용)", ["holdout"])]
    L += ["", "## 자동 지표 (문장 수 기준)", "", "| 세트 | 모델 | 방식 | 문장 | 누락 | 오역 | 부정 손실 | 반복 | lost |", "|---|---|---|---|---|---|---|---|---|"]
    for label, sets in names:
        for m in ("nllb", "opus"):
            for mode in ("none", "old", "new"):
                g = agg(R[m]["rows"], mode, sets)
                L.append(f"| {label} | {m} | {mode} | {g['n']} | {g['miss']} | {g['wrong']} | {g['neg']} | {g['rep']} | {g['lost'] if mode == 'new' else '-'} |")
    by = lambda m: {(r["mode"], r["set"], r["id"]): r for r in R[m]["rows"]}
    N, O = by("nllb"), by("opus")
    for label, sets in names:
        L += ["", f"## 문장별 비교: {label}", "",
              "| id | 원문 | NLLB none | NLLB old | NLLB new | OPUS none | OPUS old | OPUS new | 지연 N/O (new, 초) | 사람 평가 |", "|---|---|---|---|---|---|---|---|---|---|"]
        for (mode, s, i), r in N.items():
            if mode != "none" or s not in sets: continue
            cell = lambda D, md: c(D[(md, s, i)]["out"]) + (" ⚠" if D[(md, s, i)]["j"]["lost"] else "")
            L.append(f"| {i} | {c(r['en'])} | {cell(N,'none')} | {cell(N,'old')} | {cell(N,'new')} | {cell(O,'none')} | {cell(O,'old')} | {cell(O,'new')} | "
                     f"{N[('new',s,i)]['lat']:.2f}/{O[('new',s,i)]['lat']:.2f} | |")
    hp = ROOT / "benchmarks" / "translation_human_eval.json"
    if hp.exists():
        h = json.loads(hp.read_text(encoding="utf-8")); n = sum(len(h[k]) for k in ("nllb", "opus", "tie", "neither"))
        L += ["", "## 사용자 직접 평가", "", h["note"], "", "| 평가 | 문장 수 | 비율 | 문장 id |", "|---|---|---|---|"]
        for k, label in (("nllb", "NLLB 선택"), ("opus", "OPUS-MT 선택"), ("tie", "둘 다 사용 가능"), ("neither", "둘 다 부적합")):
            L.append(f"| {label} | {len(h[k])} | {100 * len(h[k]) / n:.0f}% | {', '.join(h[k])} |")
    Path(a.md).write_text("\n".join(L) + "\n", encoding="utf-8")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sp_ = ap.add_subparsers(dest="cmd", required=True)
    r = sp_.add_parser("run"); r.add_argument("--model", choices=["nllb", "opus"], required=True); r.add_argument("--out", required=True); r.add_argument("--old-glossary", required=True)
    p = sp_.add_parser("report"); p.add_argument("nllb"); p.add_argument("opus"); p.add_argument("md")
    a = ap.parse_args(); {"run": run, "report": report}[a.cmd](a)
