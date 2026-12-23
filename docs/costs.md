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
| Claude Fable 5.1 | $10 | $50 | $0.647 | $0.289 | $0.547 | $6.47 | $11.94 | $64.71 | $28.88 | $273.64 |
| Claude Opus 5.5 (default) | $4 | $20 | $0.259 | $0.116 | $0.219 | $2.59 | $4.78 | $25.89 | $11.55 | $109.46 |
| Claude Sonnet 5.5 | $2 | $10 | $0.129 | $0.058 | $0.109 | $1.29 | $2.39 | $12.94 | $5.78 | $54.73 |
| Claude Haiku 5.5 | $0.1 | $0.5 | $0.0065 | $0.0029 | $0.0055 | $0.065 | $0.119 | $0.647 | $0.289 | $2.74 |
| OpenAI GPT-6 Astra | $10 | $50 | $0.578 | n/a | $0.547 | $5.78 | $11.25 | $57.77 | n/a | $273.64 |
| OpenAI GPT-6.1 Sol | $2 | $10 | $0.116 | n/a | $0.109 | $1.16 | $2.25 | $11.55 | n/a | $54.73 |
| OpenAI GPT-5.6 Terra | $2 | $12 | $0.128 | n/a | $0.115 | $1.28 | $2.43 | $12.75 | n/a | $57.73 |
| OpenAI GPT-5.4 mini | $0.75 | $4.5 | $0.048 | n/a | $0.043 | $0.478 | $0.911 | $4.78 | n/a | $21.65 |
| OpenAI GPT-6 Luna | $0.1 | $0.5 | $0.0058 | n/a | $0.0055 | $0.058 | $0.112 | $0.578 | n/a | $2.74 |
| OpenAI GPT-5 nano | $0.05 | $0.4 | $0.0038 | n/a | $0.0032 | $0.038 | $0.070 | $0.379 | n/a | $1.59 |
| Google Gemini 4 Argon | $2 | $10 | $0.116 | n/a | $0.109 | $1.16 | $2.25 | $11.55 | n/a | $54.73 |
| Google Gemini 3.1 Pro | $2 | $12 | $0.128 | n/a | $0.115 | $1.28 | $2.43 | $12.75 | n/a | $57.73 |
| Google Gemini 3.8 Flash | $0.75 | $3.75 | $0.043 | n/a | $0.041 | $0.433 | $0.844 | $4.33 | n/a | $20.52 |
| Google Gemini 3.1 Flash-Lite | $0.25 | $1.5 | $0.016 | n/a | $0.014 | $0.159 | $0.304 | $1.59 | n/a | $7.22 |
| DeepSeek V4 Pro | $1.32 | $3.96 | $0.060 | n/a | n/a | $0.604 | n/a | $6.04 | n/a | n/a |
| DeepSeek V4.1 Flash | $0.3 | $1.2 | $0.016 | n/a | $0.016 | $0.155 | $0.310 | $1.55 | n/a | $7.76 |
| Local model (Ollama, LM Studio, vLLM) | $0 | $0 | $0 | n/a | $0 | $0 | $0 | $0 | n/a | $0 |

These are **estimates**, made from the request sizes the code builds and list prices checked on 2026-10-16. They
are not measured bills.

- **Datasheet read:** about 27,770 tokens in (6 picked datasheet pages, the prompt and the output format)
  and about 6,000 tokens out. On Claude a synchronous read bills its input as a prompt-cache write (1.25x).
- **Look at the pad drawing:** about $0.086 with Claude Opus 5.5, **not in the BOM and library columns**. One for each part
  read, and one for each part with a footprint from KiCad's library or the standard packages, except chip sizes such as
  0402. In our test list of 998 parts, 382 parts with such a footprint would get one. `ecadlib datasheet estimate BOM` prices them for your
  BOM; `pad_drawing_check = "off"` under `[datasheet]` turns them off.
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

Prices come from Anthropic's model table for Claude and from public price trackers for the others (benchlm.ai,
promptunit.ai). Gemini 4 Argon goes to $4/$20 on 2026-12-01 and Gemini 3.8 Flash to $1.50/$7.50 on
2027-01-01. DeepSeek bills half these rates off-peak. The figures in this page come from `ecadlib costs --all --md
docs/costs.md`.
