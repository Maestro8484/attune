# Where the hand-placed licence texts came from

Most of the texts under `licenses/` are copied straight out of the package that ships them, by `tools/gen_third_party_notices.py`, every time it runs. The ones below are not: those components ship no licence text at all, inside the bundle or inside their wheel, so the text was fetched once by hand and committed. This file records the source and the date for each, because a licence text nobody can trace back is not much better than no licence text.

The generator itself never touches the network. It checks these files exist and fails if one has gone missing.

| Component folder | File | Taken from | When | Why by hand |
|---|---|---|---|---|
| `ffmpeg` | `COPYING.GPLv3` | https://www.gnu.org/licenses/gpl-3.0.txt | 2026-09-20 | The GPL version 3 text, for the bundled FFmpeg build. |
| `openssl` | `LICENSE.txt` | https://raw.githubusercontent.com/openssl/openssl/master/LICENSE.txt | 2026-09-20 | OpenSSL 3 is Apache-2.0; CPython's LICENSE.txt does not include it. |
| `flatbuffers` | `LICENSE` | https://raw.githubusercontent.com/google/flatbuffers/master/LICENSE | 2026-09-20 | The flatbuffers wheel declares Apache-2.0 but ships no text. |
| `proxy-tools` | `LICENSE.txt` | https://raw.githubusercontent.com/jtushman/proxy_tools/master/LICENSE.txt | 2026-09-20 | The proxy_tools wheel ships no text. Its metadata declares MIT while the file the project publishes is a 3-clause BSD text; both are permissive and what upstream publishes is what is shipped here. |
| `hugging-face-transformers-log-mel-front-end` | `LICENSE` | https://www.apache.org/licenses/LICENSE-2.0.txt | 2026-09-20 | Apache-2.0, for the port of Transformers code in src/embed_onnx.py. |
| `hugging-face-transformers-checkpoint-key-renaming` | `LICENSE` | https://www.apache.org/licenses/LICENSE-2.0.txt | 2026-09-20 | Apache-2.0, for the port of Transformers code in src/embed.py. The same text as the row above, retrieved with it and placed in this folder on 2026-10-02. |
| `music-assistant-sonic-analysis-prompt-pairs` | `LICENSE` | https://raw.githubusercontent.com/music-assistant/server/dev/LICENSE | 2026-12-19 | Apache-2.0, Music Assistant's own copy, for the prompt pairs behind src/models/earfeel.json. |
| `tokenizers` | `LICENSE` | https://raw.githubusercontent.com/huggingface/tokenizers/main/LICENSE | 2026-12-22 | The tokenizers wheel declares Apache-2.0 but ships no text. |
| `roberta-tokenizer-vocabulary` | `LICENSE` | https://raw.githubusercontent.com/facebookresearch/fairseq/main/LICENSE | 2026-12-22 | MIT, fairseq's own copy, for the roberta-base vocabulary in src/models/clap_text_tokenizer.json. roberta-base is MIT per its model card, checked the same day, and fairseq is the project that published it. |
| `roberta-tokenizer-vocabulary` | `LICENSE-gpt-2` | https://raw.githubusercontent.com/openai/gpt-2/master/LICENSE | 2026-12-23 | Modified MIT License, OpenAI's own copy. The roberta-base vocabulary is the GPT-2 word-piece vocabulary (fairseq's examples/roberta/README.pretraining.md calls it the GPT-2 BPE), so its notice is kept with the file that carries it. |
| `sqlite` | `PUBLIC-DOMAIN-NOTE.txt` | written by this project, recording https://www.sqlite.org/copyright.html | 2026-09-20 | SQLite has no licence to reproduce. This is a note saying so, not a licence. |

Everything else under `licenses/` is generated. Do not edit it by hand; re-run the generator instead.
