# Play with your own AI (free)

The game runs on your computer with no API key and no cost. Your own chat AI (Claude or ChatGPT) writes the prose. The game's code still decides everything that happens, so the world stays consistent; the AI only puts it into words.

You need Python 3.12+ ([python.org](https://www.python.org/downloads/)). In this folder, run once:

```bash
pip install -e .
```

This installs the game and three commands: `isekai` (play in the terminal), `isekai-mcp` (the server for chat apps) and `isekai-storage` (online saves).

## Option 1: Claude Desktop (free plan), best experience

1. Install [Claude Desktop](https://claude.ai/download).
2. Run `isekai-mcp --install-claude`. It adds the game to Claude Desktop's settings (keeping everything else, with a backup of the old file).
3. Restart Claude Desktop and say: **"Let's play AI-Isekai."** Claude shows the terms, asks what kind of story you want and who you are, and starts. After that just type what you do.

To set it up by hand instead, open **Settings → Developer → Edit Config** and add:

```json
{
  "mcpServers": {
    "ai-isekai": {
      "command": "python3",
      "args": ["/full/path/to/AI-Isekai-Development/isekai_mcp.py"]
    }
  }
}
```

(on Windows use `python` and a path like `C:\\Users\\you\\AI-Isekai-Development\\isekai_mcp.py`).

Saves live in `~/.ai-isekai/` (set `AI_ISEKAI_HOME` to move them). Say "resume my story <name>" to continue one.

The same server works in any app that runs local MCP servers (Claude Code: `claude mcp add ai-isekai -- python3 /full/path/to/isekai_mcp.py`; ChatGPT desktop and others where custom MCP connectors are offered, which on ChatGPT currently needs a paid plan).

## Option 2: any chat, including ChatGPT free (copy and paste)

```bash
isekai --new cozy --db my_story.db --relay
```

1. At the start the game prints a block marked **Paste everything up to the END line**. Paste it into a new ChatGPT or Claude chat once.
2. Type your action in the terminal. The game prints its plain scene and a **Paste into your chat AI** block.
3. Paste that block into the chat; the AI narrates the scene. Repeat.

Resume later with `isekai --db my_story.db --relay`.

## Choosing your world

`--new` takes a kind of story, or a brief file of your own (see `runtime/tests/fixtures/brief_example.yaml`):

| World | What it is |
|---|---|
| `mystery` | a quiet town with a secret worth uncovering (the example story) |
| `adventure` | bold deeds, rough roads and people who need a hand |
| `cozy` | slow, gentle life: a trade, neighbours, small kindnesses |
| `intrigue` | guilds, debts and favours; every friendship has a price |
| `survival` | hunger, cold and coin matter; realism difficulty |

In Claude Desktop just describe what you want ("a cozy story, but in a culture called Elmere, and no spiders"). Claude passes your tone, setting rules and limits to the game. The town, its people and its map are always generated fresh from the world seed.

In the game, `/help` lists example actions and every command.

**No second-guessing.** What you type is done: "attack the guard" attacks the guard, with no "are you sure?" and no "do you mean to do that, or say it?" (put words in quotes to say them). The game still asks how much when an amount is unclear and money would leave your purse. By default your character cannot be killed by a fight they started; `/confirm off` (or `--no-confirm`) accepts your own deeds' full risk, death included. `/confirm on` brings back every question for players who want them. Safety rules never change with these settings.

## Without any AI

`--offline` plays with the built-in plain narrator: everything works, the prose is just simpler.

## Pay-per-use narration through an API

Use your own API key (or a free local model) instead of a chat app:

| Provider | Command |
|---|---|
| Claude | `export ANTHROPIC_API_KEY=...` then `isekai --new adventure --db my_story.db` |
| ChatGPT / OpenAI | `export OPENAI_API_KEY=...` then `... --provider openai` (default model `gpt-5-mini`; `--model` to change) |
| Ollama (free, local) | `... --provider ollama` (default `http://127.0.0.1:11434`, model `gemma4:12b`; `--model` to change, `--num-ctx` for the context size) |
| LM Studio, llama.cpp, vLLM (free, local) | `... --provider local --model <loaded model>` (default `http://127.0.0.1:1234`; `--base-url` to change) |
| OpenRouter, Groq, others | `... --provider compatible --base-url <their /v1 URL> --model <name>` with `OPENAI_API_KEY` set to their key |

Whenever an AI narrates, it also reads what you type and tells the game what you mean (who, what, where, how), so you can write naturally ("smack the drover", "I'd like a drink pls") instead of in the game's own words. Plain lines the game reads well by itself ("look around", "go to the market", "wait an hour") cost no extra call. `--no-ai-reader` turns it off. With a paid API it adds one small call on the turns that need it. In Claude Desktop your own chat AI does this reading, at no cost.

`--provider ollama` and `--provider local` only talk to a server on this computer, so your story never leaves it by a typo in the address. They keep the model's private reasoning out of the story, and when a server cannot follow the game's answer format they step down to a simpler one and check every answer, asking once more if it is wrong. `benchmarks/local_models/README.md` compares five small open models on an ordinary CPU.

`--model-reader` adds a second, narrower helper: the model is asked only about the few lines the game's own rules cannot settle, and code checks its answer before using it. It is off by default because the reader above already covers those lines, and both together would pay twice.

`--model` also works with Claude. Where `ANTHROPIC_API_KEY` is already used by another tool, set `ISEKAI_ANTHROPIC_API_KEY` instead; the game then always calls `https://api.anthropic.com` (or `ISEKAI_ANTHROPIC_BASE_URL`). For a paid model missing from `rules/pricing.json`, give `--price-in` and `--price-out` (USD per million tokens) so the cost shown is right.

## Where stories are saved

By default each story is a file on your computer. To keep stories online and continue on any device, add `--storage` (or set `AI_ISEKAI_STORAGE`, which the MCP server reads too); `--db` is then the story's name:

| Store | `--storage` | Setup |
|---|---|---|
| PostgreSQL (Supabase, Neon, your own server) | `postgres://user:pass@host:5432/db` | `pip install "psycopg[binary]"` |
| Turso / libSQL | `libsql://your-db.turso.io` (or `http://localhost:8080` for a local `sqld`) | set `TURSO_AUTH_TOKEN` |
| S3-compatible (AWS, Supabase Storage, Cloudflare R2, MinIO) | `s3://bucket/folder` | `pip install boto3`; AWS credentials, and `AWS_ENDPOINT_URL` for non-AWS |

```bash
isekai-storage init  postgres://...    # optional: create the table now (it is made on first use anyway)
isekai-storage check postgres://...    # test the connection
isekai --new mystery --db my_story --storage postgres://...
isekai --db my_story --storage postgres://...      # on any computer
```

All stores behave the same: play runs on a local copy, the story is saved online after every turn, and if the internet drops your turns are kept and upload at the next save. If the same story was played on another device in the meantime, the game stops rather than overwrite it; reopen it to continue from the newest save.

## Notes

- Game commands work the same way in every mode: `/codex`, `/who <name>`, `/place <name>`, `/terms`, `/privacy`, `/rules`.
- The game's safety rules run in code before the AI ever sees a turn; the AI is also told the campaign's limits.
- Paid live narration (`ANTHROPIC_API_KEY`, no `--offline`) is still available and unchanged.
