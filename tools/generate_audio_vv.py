#!/usr/bin/env python3
"""用 VOICEVOX（波音リツ）为 data/cards.json 生成缺失的发音音频。

2026-12-08 起新卡音频改用 VOICEVOX:波音リツ（style 9 ノーマル）；
已存在的音频（Edge TTS / Nanami）一律跳过、不重生成，所以老卡不变、
只有新卡是新音色。文件命名与 generate_audio.py 完全一致：
- media/<id>_front.mp3：读 reading（假名读音）
- media/<id>_ex.mp3 / <id>_ex<i+1>.mp3：逐义项读 senses[i].example
VOICEVOX 输出 wav，用 ffmpeg 转成 24kHz 单声道 mp3（与旧音频同规格）。

依赖（由 .github/workflows/audio.yml 下载到 .vv-deps/，本地可用环境变量覆盖）：
- VV_ORT  libvoicevox_onnxruntime.so.1.17.3 的路径
- VV_DICT OpenJTalk 辞書目录
- VV_VVM  波音リツ 的 3.vvm 路径
"""
import json, os, subprocess, sys, tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEDIA = os.path.join(BASE, "media")
DEPS = os.environ.get("VV_DEPS", os.path.join(BASE, ".vv-deps"))
ORT = os.environ.get("VV_ORT", os.path.join(DEPS, "voicevox_onnxruntime-linux-x64-1.17.3", "lib", "libvoicevox_onnxruntime.so.1.17.3"))
DICT = os.environ.get("VV_DICT", os.path.join(DEPS, "open_jtalk_dic_utf_8-1.11"))
VVM = os.environ.get("VV_VVM", os.path.join(DEPS, "3.vvm"))
STYLE_ID = 9  # 波音リツ ノーマル


def load_items():
    cards = json.load(open(os.path.join(BASE, "data", "cards.json"), encoding="utf-8"))
    items = []
    for c in cards:
        front_text = (c.get("reading") or c["front"]).strip()
        items.append((c["id"], front_text, f"{c['id']}_front.mp3"))
        for i, s in enumerate(c["senses"]):
            fname = f"{c['id']}_ex.mp3" if i == 0 else f"{c['id']}_ex{i + 1}.mp3"
            items.append((c["id"], s["example"], fname))
    return items


def main():
    from voicevox_core.blocking import Onnxruntime, OpenJtalk, Synthesizer, VoiceModelFile

    os.makedirs(MEDIA, exist_ok=True)
    items = load_items()
    missing = [(cid, text, fn) for cid, text, fn in items
               if not (os.path.exists(os.path.join(MEDIA, fn)) and os.path.getsize(os.path.join(MEDIA, fn)) > 0)]
    print(f"total={len(items)} missing={len(missing)}", flush=True)
    if not missing:
        print("DONE ok=0 skip=all fail=0", flush=True)
        return

    syn = Synthesizer(Onnxruntime.load_once(filename=ORT), OpenJtalk(DICT))
    with VoiceModelFile.open(VVM) as model:
        syn.load_voice_model(model)

    ok, fails = 0, []
    for cid, text, fname in missing:
        path = os.path.join(MEDIA, fname)
        try:
            query = syn.create_audio_query(text, STYLE_ID)
            wav = syn.synthesis(query, STYLE_ID)
            wav = wav if isinstance(wav, (bytes, bytearray)) else wav.to_bytes()
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                tf.write(wav)
                tmp = tf.name
            try:
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", tmp,
                                "-ar", "24000", "-ac", "1", path], check=True)
            finally:
                os.unlink(tmp)
            if os.path.getsize(path) > 0:
                ok += 1
            else:
                fails.append({"id": cid, "file": fname, "error": "empty file"})
        except Exception as e:  # noqa: BLE001
            fails.append({"id": cid, "file": fname, "error": f"{type(e).__name__}: {e}"})
        if (ok + len(fails)) % 100 == 0:
            print(f"progress ok={ok} fail={len(fails)}", flush=True)
    print(f"DONE ok={ok} skip={len(items) - len(missing)} fail={len(fails)}", flush=True)
    for f in fails[:20]:
        print("FAIL", f, flush=True)
    if ok == 0 and fails:
        sys.exit(1)


if __name__ == "__main__":
    main()
