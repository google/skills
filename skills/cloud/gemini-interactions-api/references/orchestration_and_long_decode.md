# Multi-Model Orchestration, Caching & Long Decode

## Contents

- [Thinking Levels and Model Selection](#thinking-levels-and-model-selection) (L11-L32)
- [Multi-Model Planner and Executor Handoffs](#multi-model-planner-and-executor-handoffs) (L34-L92)
- [Per-Model KV Caching and Chunk Resets](#per-model-kv-caching-and-chunk-resets) (L94-L130)
- [Long Decode and ContinuationInterruptedError](#long-decode-and-continuationinterruptederror) (L132-L201)
- [Reverse-Order Chain Deletion](#reverse-order-chain-deletion) (L203-L214)

## Thinking Levels and Model Selection

Pass **lowercase** `thinking_level` strings inside `generation_config` on the
Interactions API (`"low"`, `"medium"`, `"high"`, `"xhigh"`). Uppercase values
(`"HIGH"`) return `HTTP 400`.

| Model | Supported `thinking_level` | Default | Best For |
| :--- | :--- | :--- | :--- |
| `gemini-4-hydrogen` | `"low"`, `"medium"`, `"high"`, `"xhigh"` | `"high"` | Fast routine coding, tool loops, subagents (lowest Gemini 4 cost tier) |
| `gemini-4-neon` | `"low"`, `"medium"`, `"high"`, `"xhigh"` | `"high"` | Everyday coding (`"medium"`), complex tasks (`"high"`), focused reviews (`"xhigh"`; mid cost tier) |
| `gemini-4-carbon` | `"low"`, `"medium"`, `"high"` (`"xhigh"` -> 400) | `"medium"` | Broad multi-file architecture, deep research, threat modeling (frontier tier) |
| `gemini-4-argon` | `"low"`, `"medium"`, `"high"` (`"xhigh"` -> 400) | `"medium"` | 12-mo+ lifecycle stability (use `global`/`us`/`eu`; single-region is `generateContent`-only) |

- **`"low"`** = routing/extraction; **`"medium"`** = fast everyday coding and
  tool turns (especially strong on Neon); **`"high"`** = default complex
  coding/planning; **`"xhigh"`** = substantially higher thinking tokens and
  latency vs. `"high"` — reserve for deep debugging and security reviews, never
  leave on routine turns.
- **`Neon xhigh` vs. `Carbon medium`/`high`**: Prefer `gemini-4-neon`
  (`"xhigh"`) for focused diff/security reviews (lower cost tier than Carbon,
  strong focused patching); use `gemini-4-carbon` (`"medium"`/`"high"`) for
  wide architecture (see [Cloud pricing](https://cloud.google.com/pricing)).

## Multi-Model Planner and Executor Handoffs

Carbon, Neon, and Hydrogen share the same 1M context window schema, so you can
switch `model` across turns via `previous_interaction_id`:

- **Visible trail vs. hidden thoughts:** The next model sees the full visible
  thread (prior responses, code, tool calls, and tool outputs) via
  `previous_interaction_id`, **not** the previous model's internal thought
  traces. Always externalize key plans, constraints, and non-obvious
  assumptions into visible outputs before switching models, and switch only at
  clean turn boundaries (never mid-tool-call).
- **3-gate escalation (don't rely on test failures alone):**
  1. *Mid-loop friction:* 2x failing tests, repeated identical tool/stderr
     errors, or scope drift. Verify it is not a missing-context gap first, then
     step up `Hydrogen "high"` -> `Neon "high"` before burning `Neon "xhigh"`.
  2. *Risk-based review gate:* Always run an independent `Neon "xhigh"` (or
     `Carbon`) pass on diffs touching auth, crypto, parsers, permissions, or
     unbounded state even when executor-written tests pass.
  3. *Prevent clean-diff over-thinking & shift left:* Give `"xhigh"` reviewers
     an explicit clean-exit ("return no issues if none are blocking") and
     require a failing repro test for every finding; convert confirmed bugs
     into regression tests before landing the fix.

```python
from google import genai

client = genai.Client()
SYS = "You are a senior engineer. Keep outputs concise and explicit."

# 1. Planner (Neon, high) writes an explicit spec
plan = client.interactions.create(
    model="gemini-4-neon",
    store=True,
    system_instruction=SYS,
    input="Write a concise spec for a signed webhook verifier with replay protection.",
    generation_config={"thinking_level": "high"},
)

# 2. Executor (Hydrogen) implements and writes tests on the shared state chain
impl = client.interactions.create(
    model="gemini-4-hydrogen",
    store=True,
    previous_interaction_id=plan.id,
    system_instruction=SYS,
    input="Implement the verifier and 4 pytest cases.",
    generation_config={"thinking_level": "high"},
)

# 3. Independent review (Neon, xhigh) audits the full visible trail
review = client.interactions.create(
    model="gemini-4-neon",
    store=True,
    previous_interaction_id=impl.id,
    system_instruction=SYS,
    input="Audit for security or edge-case bugs. Return 'No blocking issues' if clean; include a failing repro for any bug.",
    generation_config={"thinking_level": "xhigh"},
)
print(review.output_text)
```

## Per-Model KV Caching and Chunk Resets

`previous_interaction_id` shares **conversation state**, **NOT KV caches** (KV
caches are strictly isolated per model):

- **Avoid ping-ponging models:** Either (a) scope the Executor subagent to a
  compact spec + target files + fixed tools (so Hydrogen never duplicates the
  full repo cache), or (b) batch consecutive execution turns on Hydrogen (Turn
  1 warms Hydrogen's cache once at standard input rates, and Turns 2+ hit 95%
  discounted cached reads while the planner's cache stays warm separately).
- **Resend identical `system_instruction` on every turn:** `system_instruction`
  and `tools` are strictly turn-scoped (not inherited across
  `previous_interaction_id`). Pass the exact same string and tool list on every
  turn to keep the prefix aligned from token 0.
- **Freeze config inside a block:** Changing `thinking_level` or
  `response_format` changes the implicit cache key even on the same model. Keep
  them fixed across consecutive turns (including in-place compaction calls;
  validate JSON client-side instead of adding a one-off `response_format`).
- **Cache-preserving chunk (epoch) resets:** Naive sliding windows invalidate
  prefix caching and multiply multi-turn input costs. Instead, compact in
  chunks at a high-water mark (e.g., `600K` tokens with a `6`-turn cooldown),
  start a fresh chain (`previous_interaction_id=None`) with the **exact same
  `system_instruction`**, pass the compact handoff state, and delete the old
  chain in reverse order so Block 2 Turn 1 hits the warm prefix cache
  immediately on both Neon and Hydrogen.

```python
# Block 2 reset: preserve pinned prefix cache without carrying stale turn history
block2_turn1 = client.interactions.create(
    model="gemini-4-neon",
    store=True,
    # Omit previous_interaction_id to reset the chain cleanly
    system_instruction=STATIC_SYS_PROMPT,  # Must be byte-identical to Block 1
    input=f"[BLOCK 1 CHECKPOINT]\n{handoff_json}\n\nNext task: patch signature_parser.",
    generation_config={"thinking_level": "medium"},
)
```

## Long Decode and ContinuationInterruptedError

Gemini 4 supports up to `1M` unified context (`input + output`). Per-segment
caps are `64K` on Hydrogen/Neon (`64K` streaming / `32K` non-streaming on
Carbon); `max_output_tokens > 1_048_576` returns `HTTP 400`.

- **Automatic SDK continuation (`automatic_continuation=True`, default in
  `google-genai >= 2.34.0`):** Merges all segments into one `Interaction`,
  records every segment ID in `interaction.continuation_ids`, and preserves
  Segment 1's prompt size in `interaction.usage.initial_input_tokens` (use
  `initial_input_tokens` for compaction checks, never cumulative
  `total_input_tokens`).
- **Background checkpoints:** Set `background=True` and `store=True` for
  multi-minute Long Decode jobs; checkpoints save every 5K tokens past 64K
  (32K on Carbon/Argon) so cancelled jobs (`client.interactions.cancel(id=...)`)
  can resume from `continuation_token`.
- **Error recovery:** If a segment disconnects after a resumable segment or
  checkpoint, catch `errors.ContinuationInterruptedError`, preserve completed
  output from `err.partial_interaction` (and segment IDs from
  `err.continuation_ids`), then resume using `err.continuation_token` and
  `err.interaction_id` and merge the resumed output and segment IDs.
- **Custom loop (`automatic_continuation=False`):**
  - When `status == "requires_continuation"` and `continuation_token` is set,
    resume with the **same config** (`model`, `system_instruction`, `tools`,
    `generation_config`), passing `previous_interaction_id` and
    `continuation_token` (omitting `input`). For ZDR (`store=False`), omit
    `previous_interaction_id` and resend the original `input` with
    `continuation_token`.
  - When `status == "incomplete"`, your `max_output_tokens` budget is
    exhausted — raise `max_output_tokens` before continuing with
    `continuation_token` (reusing the same `max_output_tokens` returns
    `HTTP 400`).

```python
from google import genai
from google.genai import errors

client = genai.Client()
prompt = "Generate a full architecture spec and reference implementation."
gen_cfg = {"max_output_tokens": 131_072, "thinking_level": "high"}
chunks, segment_ids = [], []
prev_id, token = None, None

for _ in range(3):
    kwargs = {"model": "gemini-4-neon", "store": True, "generation_config": gen_cfg}
    if token:
        # For ZDR (store=False), omit previous_interaction_id and resend input=prompt
        if prev_id:
            kwargs["previous_interaction_id"] = prev_id
        kwargs["continuation_token"] = token
    else:
        kwargs["input"] = prompt
    try:
        turn = client.interactions.create(**kwargs)
        chunks.append(turn.output_text or "")
        segment_ids.extend(turn.continuation_ids or [turn.id])
        break
    except errors.ContinuationInterruptedError as err:
        # Preserve completed output and segment IDs before retrying
        if err.partial_interaction and err.partial_interaction.output_text:
            chunks.append(err.partial_interaction.output_text)
        segment_ids.extend(err.continuation_ids or [])
        prev_id, token = err.interaction_id, err.continuation_token
else:
    raise RuntimeError("Long Decode exceeded retry budget")

full_text = "".join(chunks)
all_segment_ids = list(dict.fromkeys(segment_ids))
print("Segments merged:", len(all_segment_ids))
```

## Reverse-Order Chain Deletion

When cleaning up stored `previous_interaction_id` chains (especially Long
Decode `continuation_ids`), delete in **reverse chronological order** (newest
child ID first) as a clean convention so an interrupted cleanup does not leave
an active continuation head referencing deleted history:

```python
chain_ids = [plan.id, impl.id, review.id]
for interaction_id in reversed(chain_ids):
    client.interactions.delete(id=interaction_id)
```
