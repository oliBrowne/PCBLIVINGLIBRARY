# What it costs to run

ecadlib is free and open source. The AI features use **your own API key** (or a model on your own computer),
so you pay your model provider for what you use, and nothing to this project.

Most parts are found or built for free: KiCad library parts, EasyEDA parts and standard packages (resistors, capacitors,
SOIC, QFN and the like), and so are lifecycle, stock and KiCad upstream checks. A model is used for three things: to
**read a datasheet** for a part nothing else covers, for one **look at the maker's pad drawing** when a part was built
from a read or uses a footprint from KiCad's library or the standard packages, and for the optional **visual check** that compares our footprint
and symbol with the datasheet drawing. Without a key those parts stay free, and are not compared.

## Estimated cost per job

| Model | $ in / MTok | $ out / MTok | Datasheet read | Read as batch | Visual check | 50-line BOM | 50-line BOM + checks | 500-part library | 500-part library, batch | Visual check on all 500 |
|---|---|---|---|---|---|---|---|---|---|---|
| Claude Fable 5.2 | $8 | $40 | $0.518 | $0.231 | $0.438 | $5.18 | $9.56 | $51.77 | $23.11 | $218.91 |
| Claude Opus 5.6 | $4 | $20 | $0.259 | $0.116 | $0.219 | $2.59 | $4.78 | $25.89 | $11.55 | $109.46 |
| Claude Opus 5.5 | $4 | $20 | $0.259 | $0.116 | $0.219 | $2.59 | $4.78 | $25.89 | $11.55 | $109.46 |
| Claude Sonnet 5.6 (default) | $2 | $10 | $0.129 | $0.058 | $0.109 | $1.29 | $2.39 | $12.94 | $5.78 | $54.73 |
| Claude Haiku 5.5 | $0.1 | $0.5 | $0.0065 | $0.0029 | $0.0055 | $0.065 | $0.119 | $0.647 | $0.289 | $2.74 |
| OpenAI GPT-6.3 Astra | $8 | $40 | $0.462 | n/a | $0.438 | $4.62 | $9.00 | $46.22 | n/a | $218.91 |
| OpenAI GPT-6.2 Sol | $2 | $10 | $0.116 | n/a | $0.109 | $1.16 | $2.25 | $11.55 | n/a | $54.73 |
| OpenAI GPT-6.1 Terra | $1 | $5 | $0.058 | n/a | $0.055 | $0.578 | $1.12 | $5.78 | n/a | $27.36 |
| OpenAI GPT-6 Luna | $0.1 | $0.5 | $0.0058 | n/a | $0.0055 | $0.058 | $0.112 | $0.578 | n/a | $2.74 |
| Google Gemini 4 Carbon | $4 | $20 | $0.231 | n/a | $0.219 | $2.31 | $4.50 | $23.11 | n/a | $109.46 |
| Google Gemini 3.1 Pro | $2 | $12 | $0.128 | n/a | $0.115 | $1.28 | $2.43 | $12.75 | n/a | $57.73 |
| Google Gemini 3.8 Flash | $1.5 | $7.5 | $0.087 | n/a | $0.082 | $0.867 | $1.69 | $8.67 | n/a | $41.05 |
| Google Gemini 3.1 Flash-Lite | $0.25 | $1.5 | $0.016 | n/a | $0.014 | $0.159 | $0.304 | $1.59 | n/a | $7.22 |
| DeepSeek V4 Pro | $1.32 | $3.96 | $0.060 | n/a | n/a | $0.604 | n/a | $6.04 | n/a | n/a |
| DeepSeek V4.1 Flash | $0.3 | $1.2 | $0.016 | n/a | $0.016 | $0.155 | $0.310 | $1.55 | n/a | $7.76 |
| Local model (Ollama, LM Studio, vLLM) | $0 | $0 | $0 | n/a | $0 | $0 | $0 | $0 | n/a | $0 |

These are **estimates**, made from the request sizes the code builds and list prices checked on 2026-12-21 (DeepSeek: 2026-10-16). They
are not measured bills.

- **Datasheet read:** about 27,770 tokens in (6 picked datasheet pages, the prompt and the output format)
  and about 6,000 tokens out. On Claude a synchronous read bills its input as a prompt-cache write (1.25x).
- **Look at the pad drawing:** about $0.043 with Claude Sonnet 5.6, **not in the BOM and library columns**. One for each part
  read, and one for each part with a footprint from KiCad's library or the standard packages, except chip sizes such as
  0402. In our test list of 998 parts, 382 parts with such a footprint would get one. `ecadlib datasheet estimate BOM` prices them for your
  BOM; `pad_drawing_check = "off"` under `[datasheet]` turns them off.
- **Look at the pinout drawing:** about $0.035 with Claude Sonnet 5.6, **not in the table**. For a part that is read and whose
  PDF draws its pins but has no pin table: about one read in four. `pin_drawing_check = "off"` under `[datasheet]` turns it off.
- **Web search:** when Claude through Anthropic is the picked model and a part has no datasheet ecadlib could download, Claude
  searches the web for it: about 2 to 4 cents a part, and then the read of what it finds. **Not in the table**;
  `web_search = false` under `[datasheet]` turns it off.
- **The price shown before a read** has the reads, the second reads, the looks and the searches in it. A datasheet that a search
  has yet to find is counted as a PDF of 30 pages.
- **Read as batch:** Claude's Message Batches API is half price. ecadlib sends a whole BOM as one batch
  (`ecadlib datasheet batch BOM`). Other providers are called one request at a time.
- **Visual check:** about 39,728 tokens in (8 images) and 3,000 out. It needs a model that reads images
  (n/a otherwise). Answers are cached, so re-running it costs nothing.
- **50-line BOM:** 10 of the 50 lines need a datasheet (20%), the rest cost $0.
  **500-part library:** 100 datasheet reads. "Visual check on all 500" is the extra cost of checking every part.
- **Retries cost more.** An incomplete answer is re-sent with more pages, and with `route = "ladder"` it moves
  to the next model. Budget up to about 2x for hard parts.
- **Real runs cost more than one read.** With the second read and the follow-up questions, a part read in the paid runs
  of December 2026 cost 44 cents on average with Claude Opus 5.5 (76 parts) and 23 cents with Claude Sonnet 5.6
  (87 parts): see [the benchmark](benchmark.md).
- **Smaller models are cheaper but weaker.** ecadlib adds guide rails for them (see `ecadlib ai rails`), and
  their answers are held for review more often.
- **Local models** (Ollama, LM Studio, vLLM, llama.cpp) cost nothing in API fees.

## Your model, your BOM

    ecadlib costs                         # these jobs for the model in your ecadlib.toml
    ecadlib costs --model gemini-3.8-flash
    ecadlib datasheet estimate BOM.csv    # this BOM: rough tokens, cost and worst case, nothing sent

Set `max_cost_usd` under `[datasheet]` and `[agent.proof]` for a hard cap on spending. If a price here is out of
date, set your own in `ecadlib.toml`:

    [ai.profiles."gpt-6-luna"]
    price_in = 0.10      # $ per million input tokens
    price_out = 0.50

Prices come from Anthropic's model table for Claude, OpenAI's and Google's own price pages for theirs, and public
price trackers for the rest (benchlm.ai, promptunit.ai). Gemini 3.8 Flash costs half of this until 2026-12-31.
DeepSeek bills half these rates off-peak. The figures in this page come from `ecadlib costs --all --md
docs/costs.md`.
